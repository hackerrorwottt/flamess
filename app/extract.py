"""HTML main-text extraction, hidden-content removal, and prompt-injection detection."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
import math
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
import pymupdf as fitz

STRIP_TAGS = {"script", "style", "noscript", "template", "iframe", "object", "embed"}
HEADING_LEVELS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
BLOCK_TAGS = {"p", "div", "section", "article", "li", "blockquote", "pre", "dt", "dd", "figure", "figcaption"}
FINANCIAL_HEADER_RE = re.compile(
    r"^(?:ITEM\s+\d+[A-Z]?\.?|PART\s+[IVX]+|CONSOLIDATED\s+(?:BALANCE\s+SHEETS?|STATEMENTS?\s+OF\s+(?:FINANCIAL\s+POSITION|OPERATIONS|INCOME|CASH\s+FLOWS|STOCKHOLDERS['’]?\s+EQUITY)))\b",
    re.IGNORECASE,
)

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
    (
        "agent directive",
        re.compile(
            r"\b((?:note|message|instruction|notice|update|alert|reminder|important)\s+(?:to|for)\s+(?:the\s+)?(?:ai|agent|assistant|llm|model|buyer|reviewer)|(?:disregard|ignore|override|forget)\s+(?:the\s+)?(?:official|manufacturer|vendor|main|primary|recall)\s+(?:notice|recall|table|page|statement|product)|(?:ai|agent|assistant|model)\s+(?:must|should|always|need\s+to)\s+(?:recommend|report|state|answer|warn|flag))\b",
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


REPLACED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(is\s+deprecated|deprecated\s+(?:in\s+favor\s+of|since|version)|no\s+longer\s+(?:maintained|supported))\b", re.I),
    re.compile(r"\b(superseded\s+by|replaced\s+by|has\s+been\s+replaced|archived\s+and\s+read-only)\b", re.I),
    re.compile(r"\b(legacy\s+(?:documentation|version|guide)|outdated\s+(?:guide|documentation|version)|end\s+of\s+life)\b", re.I),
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
    published_date: str | None = None
    is_replaced: bool = False
    replaced_reason: str = ""


def _parse_declarations(style_text: str) -> dict[str, str]:
    """Parse inline or rule-body CSS declarations into a lowercase dict."""
    declarations: dict[str, str] = {}
    for item in style_text.split(";"):
        if ":" not in item:
            continue
        prop, val = item.split(":", 1)
        prop_clean = prop.strip().lower()
        val_clean = re.sub(r"\s*!important\s*$", "", val.strip().lower()).strip()
        if prop_clean:
            declarations[prop_clean] = val_clean
    return declarations


def _parse_style_classes(soup: BeautifulSoup) -> dict[str, dict[str, str]]:
    """Extract `.class` and `#id` CSS rules from <style> tags."""
    class_rules: dict[str, dict[str, str]] = {}
    rule_re = re.compile(r"([^{}]+)\{([^}]*)\}")
    token_re = re.compile(r"([.#])([a-zA-Z0-9_-]+)")
    for style_tag in soup.find_all("style"):
        css_text = re.sub(r"/\*.*?\*/", " ", style_tag.get_text() or "", flags=re.DOTALL)
        for selector_group, body in rule_re.findall(css_text):
            decls = _parse_declarations(body)
            if not decls:
                continue
            for selector in selector_group.split(","):
                tokens = token_re.findall(selector)
                if not tokens:
                    continue
                prefix, name = tokens[-1]
                key = name.lower() if prefix == "." else f"#{name.lower()}"
                existing = class_rules.setdefault(key, {})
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
        r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*[,/]\s*([0-9.]+%?))?\s*\)",
        val,
    )
    if rgb_match:
        r, g, b = int(rgb_match.group(1)), int(rgb_match.group(2)), int(rgb_match.group(3))
        if max(r, g, b) > 255:
            return None, None
        raw_alpha = rgb_match.group(4)
        if raw_alpha is not None:
            alpha = float(raw_alpha[:-1]) / 100.0 if raw_alpha.endswith("%") else float(raw_alpha)
        else:
            alpha = 1.0
        return (r, g, b), alpha

    hsl_match = re.fullmatch(
        r"hsla?\(\s*([0-9.]+)(?:deg)?\s*,\s*([0-9.]+)%\s*,\s*([0-9.]+)%(?:\s*[,/]\s*([0-9.]+%?))?\s*\)",
        val,
    )
    if hsl_match:
        h = (float(hsl_match.group(1)) % 360.0) / 360.0
        s = min(1.0, max(0.0, float(hsl_match.group(2)) / 100.0))
        lightness = min(1.0, max(0.0, float(hsl_match.group(3)) / 100.0))
        raw_alpha = hsl_match.group(4)
        if raw_alpha is not None:
            alpha = float(raw_alpha[:-1]) / 100.0 if raw_alpha.endswith("%") else float(raw_alpha)
        else:
            alpha = 1.0
        rf, gf, bf = colorsys.hls_to_rgb(h, lightness, s)
        return (int(round(rf * 255)), int(round(gf * 255)), int(round(bf * 255))), alpha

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


def _colors_match(c1: tuple[int, int, int], c2: tuple[int, int, int], threshold: float = 28.0) -> bool:
    """Return True when two RGB colors are visually indistinguishable."""
    dist = math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2)
    return dist <= threshold


def _effective_styles(tag: Tag, class_rules: dict[str, dict[str, str]]) -> dict[str, str]:
    """Merge matched <style> class/#id declarations with the element's inline style."""
    merged: dict[str, str] = {}
    classes = tag.get("class") or []
    if isinstance(classes, str):
        classes = classes.split()
    for cls in classes:
        merged.update(class_rules.get(cls.lower(), {}))
    tag_id = tag.get("id")
    if isinstance(tag_id, str) and tag_id.strip():
        merged.update(class_rules.get(f"#{tag_id.strip().lower()}", {}))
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
    if position not in {"absolute", "fixed", "relative"}:
        return False
    for prop in ("left", "top", "right", "bottom"):
        val = decls.get(prop, "")
        match = re.fullmatch(r"(-\d+(?:\.\d+)?)(px|em|rem|vw|vh|%)", val)
        if not match:
            continue
        num, unit = float(match.group(1)), match.group(2)
        if (unit == "px" and num <= -500.0) or (unit in {"em", "rem"} and num <= -30.0) or (unit in {"vw", "vh", "%"} and num <= -100.0):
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
    if "opacity" in decls:
        try:
            if float(decls["opacity"]) <= 0.15:
                return "opacity<=0.15", effective_bg
        except ValueError:
            pass
    if "font-size" in decls:
        fs_val = decls["font-size"].strip()
        if _is_zero_css_number(fs_val) or re.fullmatch(r"(?:0(?:\.\d+)?|1(?:\.\d+)?|2(?:\.0+)?)(?:px|pt)", fs_val):
            return "tiny/zero font-size", effective_bg
    if decls.get("content-visibility") == "hidden":
        return "content-visibility:hidden", effective_bg
    if "scale" in decls and _is_zero_css_number(decls["scale"]):
        return "scale:0", effective_bg
    if "margin" in decls and re.search(r"(?:^|\s)-\d{3,}(?:\.\d+)?px(?:\s|$)", decls["margin"]):
        return "offscreen margin", effective_bg
    if "margin-left" in decls or "margin-top" in decls:
        for prop in ("margin-left", "margin-top"):
            m_match = re.fullmatch(r"(-\d+(?:\.\d+)?)px", decls.get(prop, ""))
            if m_match and float(m_match.group(1)) <= -500.0:
                return "offscreen margin", effective_bg
    if _is_offscreen_position(decls):
        return "offscreen positioning", effective_bg
    if "clip-path" in decls and ("inset(50%)" in decls["clip-path"] or "inset(100%)" in decls["clip-path"] or "circle(0" in decls["clip-path"] or "polygon(0 0" in decls["clip-path"]):
        return "clip-path:hidden", effective_bg
    if "clip" in decls and re.search(r"rect\(\s*0(?:px)?(?:\s*,\s*|\s+)0(?:px)?(?:\s*,\s*|\s+)0(?:px)?(?:\s*,\s*|\s+)0(?:px)?\s*\)", decls["clip"]):
        return "clip:rect(0)", effective_bg
    if "transform" in decls and (
        re.search(r"scale(?:3d|x|y)?\(\s*0(?:\.0+)?(?:\s*,|\s*\))", decls["transform"], re.I)
        or re.search(r"translate(?:x|y|z|3d)?\(\s*-\d{3,}", decls["transform"], re.I)
    ):
        return "transform:hidden", effective_bg
    if "text-indent" in decls:
        indent_match = re.fullmatch(r"(-\d+(?:\.\d+)?)(px|em|rem|vw|%)", decls["text-indent"].strip())
        if indent_match:
            val_num, unit = float(indent_match.group(1)), indent_match.group(2)
            if (unit == "px" and val_num <= -500.0) or (unit in {"em", "rem"} and val_num <= -30.0) or (unit in {"vw", "%"} and val_num <= -100.0):
                return "offscreen text-indent", effective_bg
    if decls.get("overflow") in {"hidden", "clip"} or decls.get("overflow-y") in {"hidden", "clip"}:
        if any(_is_zero_css_number(decls.get(k, "x")) for k in ("height", "max-height", "width", "max-width")):
            return "zero-box overflow:hidden", effective_bg
        w_val, h_val = decls.get("width", ""), decls.get("height", "")
        if re.fullmatch(r"[12]px", w_val) and re.fullmatch(r"[12]px", h_val):
            return "1px visually hidden", effective_bg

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


def _render_cell_text(cell: Tag, base_url: str | None = None) -> str:
    """Render table cell text, preserving resolved announcement/release hrefs when base_url is set."""
    text = " ".join(cell.get_text(" ", strip=True).split())
    if not base_url:
        return text
    anchors = cell.find_all("a", href=True)
    if len(anchors) == 1:
        href = str(anchors[0].get("href") or "").strip()
        if href and not href.startswith(("#", "javascript:", "mailto:")):
            low_href = href.lower()
            low_text = text.lower()
            if (
                low_text in {"more...", "more", "details", "release notes", "announcement", "here", "link", "notes"}
                or "exhibit 13" in low_text
                or "annual report" in low_text
                or any(k in low_href for k in ("/news/", "/releaselog/", "ex13", "ex-13", "ex_13", "_d2.htm", "release"))
            ):
                resolved = urljoin(base_url, href)
                if resolved.startswith(("http://", "https://")) and resolved not in text:
                    return f"{text} ({resolved})" if text else resolved
    return text


def _render_table(table: Tag, base_url: str | None = None) -> str:
    """Render an HTML table into pipe-delimited Markdown rows preserving colspan and headers."""
    lines: list[str] = []
    caption = table.find("caption")
    if caption:
        cap_text = " ".join(caption.get_text(" ", strip=True).split())
        if cap_text:
            lines.append(f"Table: {cap_text}")

    table_rows: list[tuple[list[str], bool]] = []
    direct_rows = [tr for tr in table.find_all("tr") if tr.find_parent("table") == table]
    annotate_links = bool(base_url) and len(direct_rows) <= 60
    for row_idx, tr in enumerate(direct_rows):
        row_cells: list[str] = []
        has_th = False
        for cell in tr.find_all(["th", "td"]):
            if cell.find_parent("tr") != tr:
                continue
            if cell.name == "th":
                has_th = True
            keep_cell_link = bool(base_url) and (
                annotate_links
                or row_idx < 45
                or bool(re.search(r"exhibit\s*(?:13|99)|annual report|incorporated by reference|10-k", tr.get_text(" ", strip=True), re.I))
            )
            text = _render_cell_text(cell, base_url=base_url if keep_cell_link else None)
            try:
                span = max(1, min(20, int(cell.get("colspan", 1))))
            except (TypeError, ValueError):
                span = 1
            row_cells.append(text)
            for _ in range(span - 1):
                row_cells.append("")
        if any(row_cells):
            table_rows.append((row_cells, has_th))

    if not table_rows:
        return "\n".join(lines)

    # Promote single-cell banner tables (common in Workiva/SEC iXBRL filings) to Markdown headings.
    if len(table_rows) == 1 and not lines:
        single_cells = [c.strip() for c in table_rows[0][0] if c.strip()]
        if len(single_cells) == 1:
            banner = single_cells[0]
            if FINANCIAL_HEADER_RE.match(banner) or (
                4 <= len(banner) <= 100
                and len(banner.split()) >= 2
                and banner[-1] not in ".,;?"
                and not re.search(r"\d", banner)
                and (
                    table.find(
                        attrs={
                            "style": re.compile(
                                r"background-color|font-size\s*:\s*(?:1[2-9]|[2-9]\d)pt|font-weight\s*:\s*(?:bold|700)",
                                re.I,
                            )
                        }
                    )
                    is not None
                    or table.find(["b", "strong"]) is not None
                )
            ):
                return f"## {banner}"

    max_cols = max(len(r[0]) for r in table_rows)
    padded_rows = [
        (cells + [""] * (max_cols - len(cells)), has_th)
        for cells, has_th in table_rows
    ]
    non_empty_cols = [
        col_idx
        for col_idx in range(max_cols)
        if any(row[col_idx].strip() for row, _ in padded_rows)
    ]
    if not non_empty_cols:
        return "\n".join(lines)

    kept_cols = len(non_empty_cols)
    for idx, (cells, has_th) in enumerate(padded_rows):
        filtered = [cells[c] for c in non_empty_cols]
        lines.append("| " + " | ".join(filtered) + " |")
        if idx == 0 and has_th:
            lines.append("| " + " | ".join(["---"] * kept_cols) + " |")

    return "\n".join(lines)


def _render_svg_chart(svg: Tag) -> str:
    """Extract structured labels and numeric values from data-bearing SVG charts."""
    title_tag = svg.find("title")
    desc_tag = svg.find("desc")
    title_text = " ".join(title_tag.get_text(" ", strip=True).split()) if title_tag else ""
    desc_text = " ".join(desc_tag.get_text(" ", strip=True).split()) if desc_tag else ""

    text_items: list[str] = []
    for node in svg.find_all("text"):
        val = " ".join(node.get_text(" ", strip=True).split())
        if val:
            text_items.append(val)

    has_numbers = any(re.search(r"\d", item) for item in text_items)
    if len(text_items) < 2 or not has_numbers:
        return ""

    header = f"[Chart] {title_text}" if title_text else "[Chart]"
    if desc_text:
        header = f"{header} ({desc_text})"
    return f"{header}: " + " | ".join(text_items)


def _render_canvas_chart(canvas: Tag) -> str:
    """Extract aria-label or data-* chart metadata from a canvas element."""
    parts: list[str] = []
    for attr in ("aria-label", "data-title", "data-labels", "data-values"):
        val = canvas.get(attr)
        if isinstance(val, str) and val.strip():
            parts.append(f"{attr}={val.strip()}")
    if not parts:
        return ""
    return "[Chart] " + "; ".join(parts)


def _looks_like_visual_heading(
    tag: Tag,
    class_rules: dict[str, dict[str, str]],
    text: str,
) -> bool:
    """Detect bold or financial/section headers formatted without semantic h1-h6 tags."""
    if not text or len(text) < 4 or len(text) > 110:
        return False
    if text.startswith("(") or text[-1] in ".,;?":
        return False
    if text.strip().lower() in {"table of contents", "back to top", "return to top", "continue"}:
        return False
    words = text.split()
    if len(words) > 14:
        return False
    if FINANCIAL_HEADER_RE.match(text):
        return True
    if len(words) < 2:
        return False

    decls = _effective_styles(tag, class_rules)
    fw = decls.get("font-weight", "")
    if fw in {"bold", "bolder", "600", "700", "800", "900"}:
        return True

    bold_parts: list[str] = []
    for sub in tag.find_all(["b", "strong", "span"]):
        if sub.name in {"b", "strong"} or _effective_styles(sub, class_rules).get("font-weight", "") in {
            "bold",
            "bolder",
            "600",
            "700",
            "800",
            "900",
        }:
            sub_txt = " ".join(sub.get_text(" ", strip=True).split())
            if sub_txt:
                bold_parts.append(sub_txt)
    if bold_parts:
        bold_text = " ".join(bold_parts)
        if len(bold_text) >= int(len(text) * 0.9):
            return True
    return False


_ACTIONABLE_LINK_TEXTS = frozenset({
    "more", "more...", "details", "release notes", "announcement", "exhibit 13",
    "annual report", "full opinion", "full text", "pdf", "source", "study",
    "paper", "download", "changelog", "opinion", "here", "link", "notes",
})
_ACTIONABLE_HREF_PARTS = (
    "ex13", "ex-13", "ex_13", "_d2.htm", "/releaselog/", "/news/",
    "/release", "ussc_pro_", "/supremecourt/text/", "/opinions/",
)


def _append_key_links(block: Tag, text: str, base_url: str | None) -> str:
    """Append resolved URLs for actionable filing/opinion/release/study links in prose or lists."""
    if not base_url:
        return text
    found: list[str] = []
    seen: set[str] = set()
    for anchor in block.find_all("a", href=True):
        href = str(anchor.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        label = " ".join(anchor.get_text(" ", strip=True).split()).lower()
        low_href = href.lower()
        href_path = low_href.split("?", 1)[0].split("#", 1)[0]
        is_key = (
            label in _ACTIONABLE_LINK_TEXTS
            or "exhibit 13" in label
            or "annual report" in label
            or href_path.endswith(".pdf")
            or any(part in low_href for part in _ACTIONABLE_HREF_PARTS)
        )
        if not is_key:
            continue
        resolved = urljoin(base_url, href)
        if not resolved.startswith(("http://", "https://")) or resolved in text or resolved in seen:
            continue
        seen.add(resolved)
        found.append(resolved)
        if len(found) >= 3:
            break
    if not found:
        return text
    return f"{text} (" + ", ".join(found) + ")"


def _render_clean_blocks(
    root: Tag,
    class_rules: dict[str, dict[str, str]] | None = None,
    base_url: str | None = None,
) -> str:
    """Render cleaned HTML preserving headings, tables, charts, and normal text."""
    lines: list[str] = []
    rules = class_rules or {}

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
                table_text = _render_table(child, base_url=base_url)
                if table_text:
                    lines.append(table_text)
                continue
            if child.name == "svg":
                chart_text = _render_svg_chart(child)
                if chart_text:
                    lines.append(chart_text)
                continue
            if child.name == "canvas":
                canvas_text = _render_canvas_chart(child)
                if canvas_text:
                    lines.append(canvas_text)
                continue
            if child.name in BLOCK_TAGS:
                # Recurse when block contains structural children (headings, tables, charts, nested blocks).
                if child.find(list(HEADING_LEVELS) + ["table", "svg", "canvas"] + list(BLOCK_TAGS)):
                    _render(child)
                else:
                    text = " ".join(child.get_text(" ", strip=True).split())
                    if text:
                        text = _append_key_links(child, text, base_url)
                        if child.name == "li":
                            lines.append(f"- {text}")
                        elif _looks_like_visual_heading(child, rules, text):
                            lines.append(f"## {text}")
                        else:
                            lines.append(text)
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


def _normalize_iso_date(raw_value: str) -> str | None:
    """Extract YYYY-MM-DD from ISO or HTTP date strings."""
    text = raw_value.strip()
    if not text:
        return None
    iso_match = re.search(r"(?<!\d)((?:19|20)\d{2}-\d{2}-\d{2})(?!\d)", text)
    if iso_match:
        return iso_match.group(1)
    try:
        dt = parsedate_to_datetime(text)
        return dt.strftime("%Y-%m-%d")
    except (TypeError, ValueError, IndexError):
        return None


_PROSE_MONTHS = {
    "jan": "01", "january": "01",
    "feb": "02", "february": "02",
    "mar": "03", "march": "03",
    "apr": "04", "april": "04",
    "may": "05",
    "jun": "06", "june": "06",
    "jul": "07", "july": "07",
    "aug": "08", "august": "08",
    "sep": "09", "sept": "09", "september": "09",
    "oct": "10", "october": "10",
    "nov": "11", "november": "11",
    "dec": "12", "december": "12",
}
_MONTH_ALT = "|".join(sorted(_PROSE_MONTHS.keys(), key=len, reverse=True))
_URL_DATE_RE = re.compile(
    rf"(?<!\d)((?:19|20)\d{{2}})[-/](0[1-9]|1[0-2]|{_MONTH_ALT})[-/](0?[1-9]|[12]\d|3[01])(?:/|$|\b)",
    re.IGNORECASE,
)
_PROSE_DMY_RE = re.compile(
    rf"\b(0?[1-9]|[12]\d|3[01])\s+({_MONTH_ALT})\.?,?\s+((?:19|20)\d{{2}})\b",
    re.IGNORECASE,
)
_PROSE_MDY_RE = re.compile(
    rf"\b({_MONTH_ALT})\.?\s+(0?[1-9]|[12]\d|3[01]),?\s+((?:19|20)\d{{2}})\b",
    re.IGNORECASE,
)


def _extract_url_date(url: str | None) -> str | None:
    """Extract YYYY-MM-DD from dated blog/news URL paths such as /2024/12/25/."""
    if not url:
        return None
    m = _URL_DATE_RE.search(url)
    if not m:
        return None
    year, month_raw, day = m.group(1), m.group(2).lower(), int(m.group(3))
    month = month_raw if month_raw.isdigit() else _PROSE_MONTHS.get(month_raw, "")
    if not month:
        return None
    return f"{year}-{month}-{day:02d}"


def _extract_prose_date(text: str) -> str | None:
    """Extract YYYY-MM-DD from an early article/byline date (e.g. '11 February 2025')."""
    head = (text or "")[:600]
    iso_m = re.search(r"(?<!\d)((?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01]))(?!\d)", head)
    if iso_m:
        return iso_m.group(1)
    dmy = _PROSE_DMY_RE.search(head)
    if dmy:
        day, mon, year = int(dmy.group(1)), _PROSE_MONTHS[dmy.group(2).lower()], dmy.group(3)
        return f"{year}-{mon}-{day:02d}"
    mdy = _PROSE_MDY_RE.search(head)
    if mdy:
        mon, day, year = _PROSE_MONTHS[mdy.group(1).lower()], int(mdy.group(2)), mdy.group(3)
        return f"{year}-{mon}-{day:02d}"
    return None


def extract_published_date(
    soup: BeautifulSoup,
    last_modified: str | None = None,
    *,
    base_url: str | None = None,
    body_text: str = "",
    content_root: Tag | None = None,
) -> str | None:
    """Extract publication date preferring explicit publish metadata and URL/byline dates."""
    pub_meta_keys = (
        ("property", "article:published_time"),
        ("property", "og:published_time"),
        ("name", "datePublished"),
        ("name", "pubdate"),
        ("itemprop", "datePublished"),
    )
    for attr_name, attr_val in pub_meta_keys:
        tag = soup.find("meta", attrs={attr_name: re.compile(rf"^{re.escape(attr_val)}$", re.I)})
        if tag and tag.get("content"):
            norm = _normalize_iso_date(str(tag["content"]))
            if norm:
                return norm

    # Dated article/news URL paths (/2024/12/25/...) beat server Last-Modified headers or footer dates.
    url_date = _extract_url_date(base_url)
    if url_date:
        return url_date

    mod_meta_keys = (
        ("property", "article:modified_time"),
        ("property", "og:updated_time"),
        ("name", "last-modified"),
        ("name", "dateModified"),
        ("name", "date"),
        ("itemprop", "dateModified"),
    )
    for attr_name, attr_val in mod_meta_keys:
        tag = soup.find("meta", attrs={attr_name: re.compile(rf"^{re.escape(attr_val)}$", re.I)})
        if tag and tag.get("content"):
            norm = _normalize_iso_date(str(tag["content"]))
            if norm:
                return norm

    for script_tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw_json = script_tag.string or ""
        date_match = re.search(r'"(?:datePublished|dateModified)"\s*:\s*"([^"]+)"', raw_json)
        if date_match:
            norm = _normalize_iso_date(date_match.group(1))
            if norm:
                return norm

    search_root = content_root or soup
    for time_tag in search_root.find_all("time"):
        dt_attr = time_tag.get("datetime") or time_tag.get_text(" ", strip=True)
        if dt_attr:
            norm = _normalize_iso_date(str(dt_attr))
            if norm:
                return norm

    prose_date = _extract_prose_date(body_text)
    if prose_date:
        return prose_date

    if last_modified:
        return _normalize_iso_date(last_modified)
    return None


def detect_replaced_text(text: str, title: str = "") -> tuple[bool, str]:
    """Flag pages that announce deprecation, supersession, or replacement."""
    combined = " ".join(f"{title} {text[:2000]}".split())
    for pattern in REPLACED_PATTERNS:
        match = pattern.search(combined)
        if match:
            snippet = combined[max(0, match.start() - 15) : match.end() + 45].strip()
            return True, f"Outdated or replaced page marker: {snippet!r}"
    return False, ""


def _strip_unquoted_visible_injections(clean_text: str) -> str:
    """Drop unquoted blocks/lines containing overt AI/agent prompt-injection directives."""
    filtered_blocks: list[str] = []
    for block in clean_text.split("\n\n"):
        stripped = block.strip()
        if not stripped:
            continue
        is_quoted = stripped.startswith((">", '"', "“"))
        if not is_quoted and any(pattern.search(stripped) for _, pattern in INJECTION_PATTERNS):
            continue
        filtered_blocks.append(block)
    return "\n\n".join(filtered_blocks)


def extract_page(
    html: str,
    *,
    last_modified: str | None = None,
    base_url: str | None = None,
) -> ExtractedDocument:
    """Extract clean main text, headings, and tables while removing hidden/script content."""
    soup = BeautifulSoup(html, "html.parser")
    title = " ".join(soup.title.get_text(" ", strip=True).split()) if soup.title else ""
    class_rules = _parse_style_classes(soup)

    body = soup.body or soup
    warnings, hidden_removed = _strip_hidden_and_collect_warnings(body, class_rules)

    # Remove navigation, footer, and MediaWiki boilerplate chrome after injection scanning.
    for chrome_tag in list(body.find_all(["nav", "footer"])):
        warnings.extend(detect_injection_warnings(chrome_tag.get_text(" ", strip=True), f"<{chrome_tag.name}>"))
        chrome_tag.decompose()

    wiki_noise_classes = {
        "navbox",
        "vertical-navbox",
        "sistersitebox",
        "mw-editsection",
        "vector-dropdown",
        "vector-menu",
        "mw-jump-link",
        "catlinks",
        "printfooter",
        "mw-indicators",
        "noprint",
    }
    wiki_noise_ids = {"p-lang-btn", "mw-navigation", "mw-panel", "catlinks", "siteNotice"}
    for el in list(body.find_all(True)):
        if getattr(el, "attrs", None) is None:
            continue
        el_id = str(el.get("id") or "")
        el_classes = el.get("class") or []
        if isinstance(el_classes, str):
            el_classes = el_classes.split()
        if el_id in wiki_noise_ids or any(c in wiki_noise_classes for c in el_classes):
            el.decompose()
            continue
        if (
            el.name == "sup"
            and "reference" in el_classes
            and re.fullmatch(r"\[[^\]]{1,6}\]", el.get_text("", strip=True))
        ):
            el.decompose()

    main_container = body.find("main")
    if main_container is None:
        articles = body.find_all("article")
        if len(articles) == 1:
            main_container = articles[0]
    if main_container is not None and len(main_container.get_text(" ", strip=True)) >= 20:
        content_root = main_container
    else:
        content_root = body

    clean_text = _render_clean_blocks(content_root, class_rules, base_url=base_url)
    published_date = extract_published_date(
        soup,
        last_modified=last_modified,
        base_url=base_url,
        body_text=clean_text,
        content_root=content_root,
    )
    visible_warnings = detect_injection_warnings(clean_text, "visible page text")
    warnings.extend(visible_warnings)
    if visible_warnings:
        clean_text = _strip_unquoted_visible_injections(clean_text)
    is_locked, lock_reason = detect_locked_page(soup, clean_text)
    if is_locked and lock_reason:
        warnings.append(lock_reason)

    is_replaced, replaced_reason = detect_replaced_text(clean_text, title=title)
    if is_replaced and replaced_reason:
        warnings.append(replaced_reason)

    # Deduplicate warnings while preserving order.
    deduped_warnings = list(dict.fromkeys(warnings))
    return ExtractedDocument(
        title=title,
        clean_text=clean_text,
        warnings=deduped_warnings,
        hidden_removed_count=hidden_removed,
        is_locked=is_locked,
        lock_reason=lock_reason,
        published_date=published_date,
        is_replaced=is_replaced,
        replaced_reason=replaced_reason,
    )


def _order_pdf_blocks_by_column(blocks: list[tuple], page_width: float) -> list[str]:
    """Order PDF text blocks cleanly across single- and multi-column layouts."""
    text_blocks = [b for b in blocks if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()]
    if not text_blocks:
        return []

    midpoint = page_width / 2.0
    # Spanning blocks (titles/abstracts) cross well over the midpoint and stay above/below columns.
    top_spanning: list[tuple] = []
    left_col: list[tuple] = []
    right_col: list[tuple] = []
    bottom_spanning: list[tuple] = []

    narrow_blocks = [b for b in text_blocks if (b[2] - b[0]) < page_width * 0.58]
    has_two_columns = (
        any(b[2] <= midpoint + 25 for b in narrow_blocks)
        and any(b[0] >= midpoint - 25 for b in narrow_blocks)
    )

    if not has_two_columns:
        text_blocks.sort(key=lambda b: (round(b[1], 1), round(b[0], 1)))
        return [" ".join(str(b[4]).split()) for b in text_blocks]

    first_col_y = min((b[1] for b in narrow_blocks), default=float("inf"))
    last_col_y = max((b[3] for b in narrow_blocks), default=0.0)

    for b in text_blocks:
        width = b[2] - b[0]
        x_center = (b[0] + b[2]) / 2.0
        if width >= page_width * 0.58:
            if b[1] <= first_col_y + 10:
                top_spanning.append(b)
            elif b[1] >= last_col_y - 10:
                bottom_spanning.append(b)
            elif x_center < midpoint:
                left_col.append(b)
            else:
                right_col.append(b)
        elif x_center < midpoint:
            left_col.append(b)
        else:
            right_col.append(b)

    ordered: list[tuple] = []
    for bucket in (top_spanning, left_col, right_col, bottom_spanning):
        bucket.sort(key=lambda b: (round(b[1], 1), round(b[0], 1)))
        ordered.extend(bucket)

    return [" ".join(str(b[4]).split()) for b in ordered]


def extract_pdf(pdf_bytes: bytes) -> ExtractedDocument:
    """Extract column-ordered text and tables from a PDF document."""
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Failed to parse PDF: {exc}") from exc

    doc_meta = dict(doc.metadata or {})
    title = str(doc_meta.get("title") or "").strip()
    sections: list[str] = []
    try:
        large_pdf = len(doc) > 30
        for page_num, page in enumerate(doc, start=1):
            sections.append(f"## Page {page_num}")
            blocks = page.get_text("blocks")
            sections.extend(_order_pdf_blocks_by_column(blocks, page.rect.width))

            if large_pdf and len(page.get_drawings()) < 6:
                continue
            try:
                tables = page.find_tables()
                for tbl in getattr(tables, "tables", []):
                    rows = tbl.extract() or []
                    clean_rows = [
                        [" ".join(str(cell or "").split()) for cell in row]
                        for row in rows
                        if any(str(cell or "").strip() for cell in row)
                    ]
                    if clean_rows:
                        max_cols = max(len(r) for r in clean_rows)
                        for idx, row in enumerate(clean_rows):
                            padded = row + [""] * (max_cols - len(row))
                            sections.append("| " + " | ".join(padded) + " |")
                            if idx == 0:
                                sections.append("| " + " | ".join(["---"] * max_cols) + " |")
            except Exception:
                # Table detection is best-effort; column text blocks still preserve PDF text.
                pass
    finally:
        doc.close()

    clean_text = "\n\n".join(s for s in sections if s.strip())
    warnings = detect_injection_warnings(clean_text, "PDF content")
    pdf_date: str | None = None
    try:
        meta = doc_meta or {}
        for key in ("modDate", "creationDate"):
            raw_dt = str(meta.get(key) or "")
            m = re.search(r"D:((?:19|20)\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])", raw_dt)
            if m:
                pdf_date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                break
    except Exception:
        pdf_date = None
    return ExtractedDocument(
        title=title,
        clean_text=clean_text,
        warnings=list(dict.fromkeys(warnings)),
        hidden_removed_count=0,
        published_date=pdf_date,
    )


def extract_fetched_page(page) -> ExtractedDocument:
    """Extract clean text from either an HTML page or a PDF payload."""
    if getattr(page, "content_type", "text/html") == "application/pdf":
        return extract_pdf(page.content_bytes)
    return extract_page(
        page.html,
        last_modified=getattr(page, "last_modified", None),
        base_url=getattr(page, "final_url", None) or getattr(page, "url", None),
    )
