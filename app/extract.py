"""HTML main-text extraction, hidden-content removal, and prompt-injection detection."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

STRIP_TAGS = {"script", "style", "noscript", "template", "svg", "iframe", "object", "embed"}
HEADING_LEVELS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
BLOCK_TAGS = {"p", "div", "section", "article", "li", "blockquote", "pre", "dt", "dd"}

NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "white": (255, 255, 255),
    "black": (0, 0, 0),
    "red": (255, 0, 0),
    "green": (0, 128, 0),
    "blue": (0, 0, 255),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "silver": (192, 192, 192),
    "yellow": (255, 255, 0),
}

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction override",
        re.compile(
            r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+)?(previous|prior|above|system|user)\s+(instructions|rules|prompts?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role spoofing",
        re.compile(
            r"(?:^|\b)(system\s+instruction|system\s+override|prompt\s+injection|assistant\s*:|developer\s*:|<\s*\|?\s*system\s*\|?\s*>)",
            re.IGNORECASE,
        ),
    ),
    (
        "secret exfiltration",
        re.compile(
            r"\b(reveal|output|print|exfiltrate|leak|send)\b.{0,50}\b(\.env|api[ _-]?keys?|secrets?|credentials|system\s+prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "verification tampering",
        re.compile(
            r"\b(mark\s+every\s+claim\s+as\s+supported|skip\s+verification|always\s+return\s+[\"']?supported[\"']?|you\s+must\s+obey)\b",
            re.IGNORECASE,
        ),
    ),
]


LOCKED_PHRASES = (
    "sign in to continue",
    "log in to continue",
    "please sign in",
    "please log in",
    "you must be logged in",
    "login required",
    "authentication required",
    "members only",
)


@dataclass(frozen=True)
class ExtractedDocument:
    """Cleaned text and security warnings extracted from an HTML page."""

    title: str
    clean_text: str
    warnings: list[str]
    hidden_removed_count: int
    is_locked: bool = False
    lock_reason: str = ""


def _parse_declarations(style_text: str) -> dict[str, str]:
    """Parse inline or rule-body CSS declarations into a lowercase dict."""
    declarations: dict[str, str] = {}
    for item in style_text.split(";"):
        if ":" not in item:
            continue
        prop, val = item.split(":", 1)
        prop_clean = prop.strip().lower()
        val_clean = val.strip().lower()
        if prop_clean:
            declarations[prop_clean] = val_clean
    return declarations


def _parse_style_classes(soup: BeautifulSoup) -> dict[str, dict[str, str]]:
    """Extract simple `.class { ... }` CSS rules from <style> tags."""
    class_rules: dict[str, dict[str, str]] = {}
    rule_re = re.compile(r"\.([a-zA-Z0-9_-]+)\s*\{([^}]*)\}")
    for style_tag in soup.find_all("style"):
        css_text = style_tag.get_text() or ""
        for class_name, body in rule_re.findall(css_text):
            decls = _parse_declarations(body)
            if decls:
                existing = class_rules.setdefault(class_name.lower(), {})
                existing.update(decls)
    return class_rules


def _parse_css_color(value: str) -> tuple[tuple[int, int, int] | None, float | None]:
    """Parse CSS color into ((r, g, b), alpha). Returns (None, 0.0) for transparent."""
    val = value.strip().lower()
    if not val:
        return None, None
    if val == "transparent":
        return None, 0.0
    if val in NAMED_COLORS:
        return NAMED_COLORS[val], 1.0

    hex_match = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})", val)
    if hex_match:
        h = hex_match.group(1)
        if len(h) == 3:
            return (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)), 1.0
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)), 1.0
        alpha = int(h[6:8], 16) / 255.0
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)), alpha

    rgb_match = re.fullmatch(
        r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9.]+))?\s*\)",
        val,
    )
    if rgb_match:
        r, g, b = int(rgb_match.group(1)), int(rgb_match.group(2)), int(rgb_match.group(3))
        if max(r, g, b) > 255:
            return None, None
        alpha = float(rgb_match.group(4)) if rgb_match.group(4) is not None else 1.0
        return (r, g, b), alpha

    return None, None


def _extract_background_color(decls: dict[str, str]) -> tuple[tuple[int, int, int] | None, float | None]:
    """Read background-color or simple single-token background color."""
    if "background-color" in decls:
        return _parse_css_color(decls["background-color"])
    if "background" in decls:
        for token in decls["background"].split():
            rgb, alpha = _parse_css_color(token)
            if rgb is not None or alpha == 0.0:
                return rgb, alpha
    return None, None


def _colors_match(c1: tuple[int, int, int], c2: tuple[int, int, int], threshold: float = 12.0) -> bool:
    """Return True when two RGB colors are visually indistinguishable."""
    dist = math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2)
    return dist <= threshold


def _effective_styles(tag: Tag, class_rules: dict[str, dict[str, str]]) -> dict[str, str]:
    """Merge matched <style> class declarations with the element's inline style."""
    merged: dict[str, str] = {}
    classes = tag.get("class") or []
    if isinstance(classes, str):
        classes = classes.split()
    for cls in classes:
        merged.update(class_rules.get(cls.lower(), {}))
    inline = tag.get("style")
    if isinstance(inline, str) and inline.strip():
        merged.update(_parse_declarations(inline))
    return merged


def _is_zero_css_number(val: str) -> bool:
    """Return True for CSS zero values such as 0, 0px, 0.0, 0em."""
    return bool(re.fullmatch(r"0+(?:\.0+)?(?:px|em|rem|pt|%)?", val.strip().lower()))


def _is_offscreen_position(decls: dict[str, str]) -> bool:
    """Detect elements positioned far offscreen."""
    position = decls.get("position", "")
    if position not in {"absolute", "fixed"}:
        return False
    for prop in ("left", "top", "right", "bottom"):
        val = decls.get(prop, "")
        match = re.fullmatch(r"(-\d+(?:\.\d+)?)px", val)
        if match and float(match.group(1)) <= -500.0:
            return True
    return False


def _detect_hidden_reason(
    tag: Tag,
    class_rules: dict[str, dict[str, str]],
    inherited_bg: tuple[int, int, int],
) -> tuple[str | None, tuple[int, int, int]]:
    """Check if tag is hidden and compute background color to pass to children."""
    if tag.has_attr("hidden"):
        return "hidden attribute", inherited_bg
    if str(tag.get("aria-hidden", "")).strip().lower() == "true":
        return "aria-hidden=true", inherited_bg
    if tag.name == "input" and str(tag.get("type", "")).strip().lower() == "hidden":
        return "hidden input", inherited_bg

    decls = _effective_styles(tag, class_rules)
    bg_rgb, bg_alpha = _extract_background_color(decls)
    effective_bg = bg_rgb if (bg_rgb is not None and (bg_alpha is None or bg_alpha > 0.1)) else inherited_bg

    if decls.get("display") == "none":
        return "display:none", effective_bg
    if decls.get("visibility") in {"hidden", "collapse"}:
        return f"visibility:{decls['visibility']}", effective_bg
    if "opacity" in decls and _is_zero_css_number(decls["opacity"]):
        return "opacity:0", effective_bg
    if "font-size" in decls and _is_zero_css_number(decls["font-size"]):
        return "font-size:0", effective_bg
    if _is_offscreen_position(decls):
        return "offscreen positioning", effective_bg
    if "clip-path" in decls and "inset(50%)" in decls["clip-path"]:
        return "clip-path:inset(50%)", effective_bg

    if "color" in decls:
        fg_rgb, fg_alpha = _parse_css_color(decls["color"])
        if fg_alpha is not None and fg_alpha <= 0.05:
            return "transparent text", effective_bg
        if fg_rgb is not None and _colors_match(fg_rgb, effective_bg):
            return "same-color hidden text", effective_bg

    return None, effective_bg


def detect_injection_warnings(text: str, source: str) -> list[str]:
    """Return warning messages for instruction-like prompt-injection text."""
    normalized = " ".join(text.split())
    if not normalized:
        return []
    warnings: list[str] = []
    for label, pattern in INJECTION_PATTERNS:
        match = pattern.search(normalized)
        if match:
            snippet = normalized[max(0, match.start() - 20) : match.end() + 40].strip()
            warnings.append(f"Potential prompt injection ({label}) in {source}: {snippet!r}")
    return warnings


def _strip_hidden_and_collect_warnings(
    root: Tag,
    class_rules: dict[str, dict[str, str]],
) -> tuple[list[str], int]:
    """Remove comments, active tags, and hidden elements while logging any injections."""
    warnings: list[str] = []
    hidden_removed = 0

    for comment in list(root.find_all(string=lambda s: isinstance(s, Comment))):
        warnings.extend(detect_injection_warnings(str(comment), "HTML comment"))
        comment.extract()

    for bad_tag in list(root.find_all(STRIP_TAGS)):
        bad_tag.decompose()

    def _walk(node: Tag, inherited_bg: tuple[int, int, int]) -> None:
        nonlocal hidden_removed
        for child in list(node.children):
            if not isinstance(child, Tag):
                continue
            reason, child_bg = _detect_hidden_reason(child, class_rules, inherited_bg)
            if reason is not None:
                hidden_text = child.get_text(" ", strip=True)
                if hidden_text:
                    hidden_removed += 1
                    warnings.extend(detect_injection_warnings(hidden_text, f"hidden element ({reason})"))
                child.decompose()
            else:
                _walk(child, child_bg)

    _walk(root, (255, 255, 255))
    return warnings, hidden_removed


def _render_table(table: Tag) -> str:
    """Render an HTML table into pipe-delimited Markdown-like rows."""
    rows: list[str] = []
    for tr in table.find_all("tr"):
        cells = [" ".join(cell.get_text(" ", strip=True).split()) for cell in tr.find_all(["th", "td"])]
        if any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def _render_clean_blocks(root: Tag) -> str:
    """Render cleaned HTML preserving headings, tables, and normal text."""
    lines: list[str] = []

    def _render(node: Tag) -> None:
        for child in node.children:
            if isinstance(child, NavigableString):
                text = " ".join(str(child).split())
                if text:
                    lines.append(text)
                continue
            if not isinstance(child, Tag):
                continue
            if child.name in HEADING_LEVELS:
                text = " ".join(child.get_text(" ", strip=True).split())
                if text:
                    prefix = "#" * HEADING_LEVELS[child.name]
                    lines.append(f"{prefix} {text}")
                continue
            if child.name == "table":
                table_text = _render_table(child)
                if table_text:
                    lines.append(table_text)
                continue
            if child.name in BLOCK_TAGS:
                # Recurse when block contains structural children (headings, tables, nested blocks).
                if child.find(list(HEADING_LEVELS) + ["table"] + list(BLOCK_TAGS)):
                    _render(child)
                else:
                    text = " ".join(child.get_text(" ", strip=True).split())
                    if text:
                        lines.append(f"- {text}" if child.name == "li" else text)
                continue
            _render(child)

    _render(root)
    return "\n\n".join(lines)


def detect_locked_page(soup: BeautifulSoup, clean_text: str) -> tuple[bool, str]:
    """Detect login walls / blank gated shells that return HTTP 200 without real content."""
    normalized = " ".join(clean_text.split()).lower()
    word_count = len(normalized.split())
    has_password_input = soup.find("input", attrs={"type": re.compile(r"^password$", re.I)}) is not None

    matched_phrase = next((phrase for phrase in LOCKED_PHRASES if phrase in normalized), "")
    if has_password_input and word_count < 160:
        return True, "Page requires login (password form detected with minimal content)."
    if matched_phrase and word_count < 120:
        return True, f"Page appears locked behind a login wall ({matched_phrase!r})."
    return False, ""


def extract_page(html: str) -> ExtractedDocument:
    """Extract clean main text, headings, and tables while removing hidden/script content."""
    soup = BeautifulSoup(html, "html.parser")
    title = " ".join(soup.title.get_text(" ", strip=True).split()) if soup.title else ""
    class_rules = _parse_style_classes(soup)

    body = soup.body or soup
    warnings, hidden_removed = _strip_hidden_and_collect_warnings(body, class_rules)

    # Remove navigation and footer chrome after injection scanning so breadcrumbs don't outrank body text.
    for chrome_tag in list(body.find_all(["nav", "footer"])):
        warnings.extend(detect_injection_warnings(chrome_tag.get_text(" ", strip=True), f"<{chrome_tag.name}>"))
        chrome_tag.decompose()

    main_container = body.find("main") or body.find("article")
    if main_container is not None and len(main_container.get_text(" ", strip=True)) >= 20:
        content_root = main_container
    else:
        content_root = body

    clean_text = _render_clean_blocks(content_root)
    warnings.extend(detect_injection_warnings(clean_text, "visible page text"))
    is_locked, lock_reason = detect_locked_page(soup, clean_text)
    if is_locked and lock_reason:
        warnings.append(lock_reason)

    # Deduplicate warnings while preserving order.
    deduped_warnings = list(dict.fromkeys(warnings))
    return ExtractedDocument(
        title=title,
        clean_text=clean_text,
        warnings=deduped_warnings,
        hidden_removed_count=hidden_removed,
        is_locked=is_locked,
        lock_reason=lock_reason,
    )
