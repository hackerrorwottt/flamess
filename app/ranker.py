"""Heading-based chunking, BM25 ranking, and token/sentence utilities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math
import re
from urllib.parse import urlparse

from rank_bm25 import BM25Okapi

TOKEN_SPLIT_RE = re.compile(r"[a-z0-9]+")
HEADING_LINE_RE = re.compile(r"^(#{1,6})\s+(.+)$")

OFFICIAL_HOST_PREFIXES = ("docs.", "developer.", "developers.", "api.", "man.", "spec.", "learn.")
OFFICIAL_DOMAINS = (
    "sec.gov",
    "supremecourt.gov",
    "uscourts.gov",
    "loc.gov",
    "census.gov",
    "python.org",
    "postgresql.org",
    "fastapi.tiangolo.com",
    "djangoproject.com",
    "ruby-lang.org",
    "go.dev",
    "pkg.go.dev",
    "sqlite.org",
    "aclanthology.org",
    "law.cornell.edu",
    "en.wikisource.org",
    "mozilla.org",
    "w3.org",
    "rfc-editor.org",
    "arxiv.org",
    "readthedocs.io",
    "cloudflare.com",
    "en.wikipedia.org",
    "github.com",
)
OFFICIAL_TLDS = (".gov", ".edu", ".mil")
OFFICIAL_PATH_PREFIXES = ("/docs/", "/documentation/", "/manual/", "/api/", "/spec/")
LOW_QUALITY_WRAPPER_HOSTS = (
    "brainly.com",
    "cliffsnotes.com",
    "collegesidekick.com",
    "chegg.com",
    "coursehero.com",
    "legalclarity.org",
    "courtdocket.org",
    "patentcourt.org",
    "floridacourtrules.com",
    "supreme.justia.com",
    "law.justia.com",
    "pressbooks.uiowa.edu",
    "app.midpage.ai",
    "case-law.vlex.com",
    "caselaw.findlaw.com",
    "openjurist.org",
    "oyez.org",
    "courtlistener.com",
    "www12.statcan.gc.ca",
    "www150.statcan.gc.ca",
    "olympiandatabase.com",
    "casemine.com",
    "studocu.vn",
    "in.investing.com",
    "npplan.com",
    "tribuna.com",
    "footballsee.com",
    "ptacts.uspto.gov",
    "dsc.duq.edu",
    "nobelpeacesummit.com",
    "globalonsite.no",
    "nobel-laurets.vercel.app",
    "baike.baidu.com",
    "prepp.in",
    "digital-classroom.nma.gov.au",
    "olympics.fandom.com",
    "www2.sqlite.org",
    "supremecourtcasebriefs.com",
    "legaldesire.com",
    "oxbridgenotes.com",
    "anylaw.com",
    "scribd.com",
    "docs.pythonlang.cn",
    "filings.tools",
    "dev.form10.querx.io",
    "form10k.levelfields.ai",
    "releaserun.com",
    "study.com",
    "biography.com",
    "publicnow.com",
    "thissportlife.com",
    "softotic.com",
    "britannica.com",
    "fifa.com",
    "gofaq.org",
    "handwiki.org",
    "grokipedia.com",
    "justapedia.org",
    "en.wikipedia-on-ipfs.org",
    "wiki-gateway.eudic.net",
    "encyclopedia.thefreedictionary.com",
    "sporcle.com",
    "facebook.com",
    "linkedin.com",
    "instagram.com",
    "tiktok.com",
    "pinterest.com",
    "slideshare.net",
    "x.com",
    "twitter.com",
    "youtube.com",
    "numerade.com",
    "medium.com",
    "thesoccerworldcups.com",
    "olympics.com",
    "olympic.org",
    "en-academic.com",
    "alamy.com",
    "gofaq.org",
)
PRERELEASE_RE = re.compile(
    r"(?:[-_/](?:preview|alpha|beta|rc)\d*\b|\b(?:prerelease|pre-release|release\s+candidate|preview\s+\d+|beta\s+\d+|alpha\s+\d+)\b)",
    re.IGNORECASE,
)
HTTPS_CANONICAL_HOSTS = frozenset({
    "en.wikipedia.org",
    "www.law.cornell.edu",
    "www.ruby-lang.org",
    "www.sqlite.org",
    "sqlite.org",
    "go.dev",
    "www.djangoproject.com",
    "docs.djangoproject.com",
})


def normalize_canonical_url(url: str) -> str:
    """Upgrade known HTTPS canonical hosts from http://, collapse double slashes, and strip fragments."""
    cleaned = (url or "").strip()
    if not cleaned:
        return cleaned
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower().rstrip(".")
    scheme = parsed.scheme.lower()
    path = re.sub(r"/{2,}", "/", parsed.path) if parsed.path else parsed.path
    if scheme == "http" and host in HTTPS_CANONICAL_HOSTS:
        scheme = "https"
    if scheme != parsed.scheme.lower() or path != parsed.path or parsed.fragment:
        return parsed._replace(scheme=scheme, path=path, fragment="").geturl()
    return cleaned


def is_prerelease_url_or_title(url: str, title: str = "") -> bool:
    """Detect preview/beta/alpha/rc prerelease announcements."""
    return bool(PRERELEASE_RE.search(url or "") or PRERELEASE_RE.search(title or ""))
NON_ENGLISH_PATH_RE = re.compile(
    r"^/(?:ja|zh|zh-cn|zh-tw|zh-hans|zh-hant|zh_cn|zh_tw|id|ko|de|fr|es|ru|pt|pt-br|it|nl|pl|vi|ar|uk|da|sv|fi|no|cs|tr|ro|hu|el|he)(?:/|$)",
    re.IGNORECASE,
)
BM25_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "did", "do", "does",
    "for", "from", "had", "has", "have", "how", "in", "is", "it", "its", "of",
    "on", "or", "s", "t", "that", "the", "their", "this", "to", "v", "vs",
    "was", "were", "what", "when", "where", "which", "who", "whom", "with",
})
TABULAR_QUERY_TERMS = frozenset({
    "table",
    "balance",
    "sheet",
    "sheets",
    "financial",
    "position",
    "assets",
    "current",
    "property",
    "equipment",
    "goodwill",
    "deferred",
    "inventories",
    "inventory",
    "cash",
    "investments",
    "millions",
    "population",
    "medal",
    "medals",
    "bronze",
    "silver",
    "standings",
    "goals",
    "seats",
    "pricing",
    "plan",
    "column",
    "row",
})


def is_official_docs_url(url: str) -> bool:
    """Heuristic check for official documentation, government filings, standards, and primary sources."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    bare_host = host[4:] if host.startswith("www.") else host
    path = (parsed.path or "").lower()
    if not host:
        return False
    if bare_host in LOW_QUALITY_WRAPPER_HOSTS or "/footnote/q/" in path:
        return False
    if host.endswith("wikipedia.org") and any(
        meta in path for meta in ("/wiki/talk:", "/wiki/user:", "/wiki/wikipedia:", "/wiki/category:", "/wiki/template:")
    ):
        return False
    if host == "github.com" and any(seg in path for seg in ("/issues/", "/pull/", "/discussions/")):
        return False
    if host.startswith("ml.") or "/archives/list/" in path:
        return False
    if parsed.path.lower() == "/ix" and "doc=" in (parsed.query or "").lower():
        return False
    if "/.github/" in path or "/api/rest_v1/" in path or "/app/details/" in path or "/wex/" in path:
        return False
    if path.endswith("_zs.html"):
        return False
    if host.startswith(OFFICIAL_HOST_PREFIXES) or host.endswith(OFFICIAL_TLDS) or ".gov." in host or host.endswith(".gc.ca"):
        return True
    if any(host == d or host.endswith(f".{d}") for d in OFFICIAL_DOMAINS):
        return True
    return any(path.startswith(prefix) for prefix in OFFICIAL_PATH_PREFIXES)


def is_wrapper_or_meta_url(url: str) -> bool:
    """Detect third-party summary/QA/mirror/eval-dump wrappers or meta/search URLs."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    bare_host = host[4:] if host.startswith("www.") else host
    path = (parsed.path or "").lower()
    if bare_host in LOW_QUALITY_WRAPPER_HOSTS or "/footnote/q/" in path or "financebench" in path:
        return True
    if host.startswith("ml.") or "/archives/list/" in path:
        return True
    if path == "/ix" and "doc=" in (parsed.query or "").lower():
        return True
    if "/.github/" in path or "/api/rest_v1/" in path or "/app/details/" in path or "/wex/" in path:
        return True
    if "product-release-end-of-life-" in path or "/eol/product/" in path:
        return True
    if path.endswith("_zs.html"):
        return True
    if host == "github.com" and any(seg in path for seg in ("/issues/", "/pull/", "/discussions/")):
        return True
    if path.rstrip("/") == "/search" and ("q=" in (parsed.query or "").lower()):
        return True
    if host.endswith("wikipedia.org") and any(
        meta in path for meta in ("/wiki/talk:", "/wiki/user:", "/wiki/wikipedia:", "/wiki/category:", "/wiki/template:")
    ):
        return True
    return False


def is_non_english_localized_url(url: str) -> bool:
    """Return True when URL path clearly points to a non-English locale subtree."""
    path = urlparse(url).path or ""
    return bool(NON_ENGLISH_PATH_RE.match(path))


@dataclass(frozen=True)
class PageInput:
    """Extracted clean text from a single fetched URL."""

    url: str
    title: str
    clean_text: str
    published_date: str = ""
    is_replaced: bool = False
    quality_multiplier: float = 1.0


@dataclass(frozen=True)
class TextChunk:
    """A heading-scoped passage extracted from a page."""

    url: str
    title: str
    heading: str
    text: str
    score: float = 0.0
    slice_id: str = ""
    published_date: str = ""
    is_replaced: bool = False
    quality_multiplier: float = 1.0


def estimate_tokens(text: str) -> int:
    """Estimate token count consistently (~4 chars per token)."""
    stripped = text.strip()
    if not stripped:
        return 0
    return math.ceil(len(stripped) / 4)


def tokenize_for_bm25(text: str) -> list[str]:
    """Lowercase alphanumeric tokenization for BM25 scoring."""
    return TOKEN_SPLIT_RE.findall(text.lower())


def _light_stem(token: str) -> str:
    """Tiny suffix normalizer so 'official'/'officials' and 'politics'/'political' align in BM25."""
    if len(token) < 6 or token.isdigit():
        return token
    for suffix in ("ically", "ings", "ment", "tion", "ical", "ness", "ing", "ics", "ies", "ion", "ous", "ers", "ed", "es", "al", "ly"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    if token.endswith("s") and not token.endswith("ss") and len(token) >= 5:
        return token[:-1]
    return token


def _split_oversized_table(heading: str, table_block: str, max_chars: int = 3200) -> list[str]:
    """Split huge Markdown tables cleanly on row boundaries while repeating the header row."""
    if len(table_block) <= max_chars:
        return [f"{heading}\n{table_block}" if heading else table_block]
    lines = table_block.splitlines()
    header_lines: list[str] = []
    body_start = 0
    for i, line in enumerate(lines[:3]):
        if line.strip().startswith("|") or line.strip().startswith("Table:"):
            header_lines.append(line)
            body_start = i + 1
            if i + 1 < len(lines) and lines[i + 1].strip().startswith("| ---"):
                header_lines.append(lines[i + 1])
                body_start = i + 2
                break
        else:
            break
    if not header_lines or body_start >= len(lines):
        return [f"{heading}\n{table_block}" if heading else table_block]

    header_block = "\n".join(header_lines)
    pieces: list[str] = []
    cur: list[str] = []
    cur_len = len(header_block)
    for row in lines[body_start:]:
        if cur and cur_len + len(row) + 1 > max_chars:
            part = header_block + "\n" + "\n".join(cur)
            pieces.append(f"{heading}\n{part}" if heading else part)
            cur = [row]
            cur_len = len(header_block) + len(row)
        else:
            cur.append(row)
            cur_len += len(row) + 1
    if cur:
        part = header_block + "\n" + "\n".join(cur)
        pieces.append(f"{heading}\n{part}" if heading else part)
    return pieces


def _split_long_section(heading: str, body: str, max_words: int = 180) -> list[str]:
    """Split oversized sections into paragraph-aligned chunks while keeping heading context."""
    paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
    if not paragraphs:
        return [heading] if heading else []

    chunks: list[str] = []
    current_parts: list[str] = []
    current_words = 0

    for para in paragraphs:
        if para.startswith("|") and len(para) > 3200:
            if current_parts:
                section_text = "\n\n".join(current_parts)
                chunks.append(f"{heading}\n{section_text}" if heading else section_text)
                current_parts = []
                current_words = 0
            chunks.extend(_split_oversized_table(heading, para))
            continue
        para_words = len(para.split())
        if current_parts and current_words + para_words > max_words:
            section_text = "\n\n".join(current_parts)
            chunks.append(f"{heading}\n{section_text}" if heading else section_text)
            current_parts = [para]
            current_words = para_words
        else:
            current_parts.append(para)
            current_words += para_words

    if current_parts:
        section_text = "\n\n".join(current_parts)
        chunks.append(f"{heading}\n{section_text}" if heading else section_text)

    return chunks


def chunk_by_heading(page: PageInput, *, max_words_per_chunk: int = 180) -> list[TextChunk]:
    """Split a cleaned document into heading-scoped chunks."""
    if not page.clean_text.strip():
        return []

    sections: list[tuple[str, list[str]]] = []
    current_heading = page.title or ""
    current_lines: list[str] = []

    for block in page.clean_text.split("\n\n"):
        stripped = block.strip()
        if not stripped:
            continue
        if HEADING_LINE_RE.match(stripped):
            if current_lines:
                sections.append((current_heading, current_lines))
            current_heading = stripped
            current_lines = []
        else:
            current_lines.append(stripped)

    if current_lines or (current_heading and not sections):
        sections.append((current_heading, current_lines))

    chunks: list[TextChunk] = []
    for heading, body_blocks in sections:
        body = "\n\n".join(body_blocks)
        for chunk_text in _split_long_section(heading, body, max_words=max_words_per_chunk):
            if chunk_text.strip():
                chunks.append(
                    TextChunk(
                        url=page.url,
                        title=page.title,
                        heading=heading,
                        text=chunk_text,
                        slice_id=f"slice-{len(chunks) + 1}",
                        published_date=page.published_date,
                        is_replaced=page.is_replaced,
                        quality_multiplier=page.quality_multiplier,
                    )
                )
    return chunks


def score_chunks(query: str, chunks: list[TextChunk]) -> list[TextChunk]:
    """Score chunks against query using BM25 with a term-match fallback for tiny corpora."""
    if not chunks:
        return []

    raw_query_tokens = tokenize_for_bm25(query)
    filtered_query_tokens = [t for t in raw_query_tokens if t not in BM25_STOPWORDS]
    query_tokens = filtered_query_tokens or raw_query_tokens
    raw_corpus_tokens = [tokenize_for_bm25(f"{chunk.title} {chunk.text}") for chunk in chunks]
    if not query_tokens or not any(raw_corpus_tokens):
        return list(chunks)

    corpus_tokens = [[_light_stem(t) for t in toks] for toks in raw_corpus_tokens]
    stemmed_query = [_light_stem(t) for t in query_tokens]

    # Inside a large single document, down-select away from page-title words when >= 2 discriminating terms exist.
    single_doc = len({c.url for c in chunks}) == 1
    doc_title_tokens = (
        {_light_stem(t) for t in tokenize_for_bm25(chunks[0].title)}
        if (single_doc and chunks[0].title)
        else set()
    )
    discriminating_tokens = [t for t in stemmed_query if t not in doc_title_tokens]
    if single_doc and len(chunks) >= 5 and len(discriminating_tokens) >= 2:
        bm25_query_tokens = discriminating_tokens
    else:
        bm25_query_tokens = stemmed_query

    bm25 = BM25Okapi(corpus_tokens, b=0.25)
    scores = [float(s) for s in bm25.get_scores(bm25_query_tokens)]

    # BM25Okapi IDF collapses when N is tiny; fall back to gently length-damped TF + unique term count.
    if max(scores, default=0.0) <= 0.0:
        fallback_q = stemmed_query
        scores = [
            sum(math.log1p(tokens.count(qt)) for qt in set(fallback_q) if qt in tokens)
            / (1.0 + 0.003 * len(tokens))
            for tokens in corpus_tokens
        ]
        bm25_query_tokens = fallback_q

    query_set = set(bm25_query_tokens)
    full_query_set = set(query_tokens)
    query_lower = " ".join(query_tokens)
    tabular_query = bool(full_query_set & TABULAR_QUERY_TERMS)
    asks_balance_sheet = "balance" in full_query_set and ("sheet" in full_query_set or "sheets" in full_query_set)
    asks_for_changes = any(w in full_query_set for w in ("change", "changes", "reallocat", "reallocation", "stripped", "doping"))
    if asks_balance_sheet and any("statement of financial position" in c.text.lower() for c in chunks):
        # Match full GAAP balance sheet statement heading without pulling narrative MD&A "Financial Position" sections.
        syn_tokens = [_light_stem("statement"), _light_stem("financial"), _light_stem("position")]
        if all(st not in bm25_query_tokens for st in syn_tokens):
            bm25_query_tokens = [*bm25_query_tokens, *syn_tokens]
            scores = [float(s) for s in bm25.get_scores(bm25_query_tokens)]
            query_set = set(bm25_query_tokens)
    asks_for_dissent = any(w in full_query_set for w in ("dissent", "dissenting", "concur", "concurring", "separate"))
    asks_for_release = any(w in full_query_set for w in ("release", "released", "date", "when", "notes", "announced", "version"))
    adjusted_scores: list[float] = []
    asks_recent = any(w in full_query_set for w in ("newest", "latest", "recent", "lts", "current", "supported", "2024", "2025", "2026"))
    asks_future_or_eol = any(w in full_query_set for w in ("future", "roadmap", "upcoming", "unsupported", "eol", "deprecated", "legacy", "old"))
    wants_recent = asks_recent and not asks_future_or_eol
    balance_sheet_markers = (
        "current assets",
        "total assets",
        "total current assets",
        "cash and cash equivalents",
        "deferred taxes",
        "goodwill",
        "inventories",
        "property, plant",
        "total liabilities",
    )
    release_date_re = re.compile(
        r"\b(?:\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+20\d{2}"
        r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2},?\s+20\d{2}"
        r"|20\d{2}-\d{2}-\d{2})\b",
        re.IGNORECASE,
    )
    for idx, (chunk, tokens, base_score) in enumerate(zip(chunks, corpus_tokens, scores)):
        bonus = 1.0
        token_set = set(tokens)
        if query_set:
            coverage = len(query_set & token_set) / len(query_set)
            bonus *= 0.50 + (1.20 * coverage)
        header_preview = " ".join(chunk.text.splitlines()[:2]).lower()
        chunk_head_250 = chunk.text[:250].lower()
        header_tokens = {_light_stem(t) for t in tokenize_for_bm25(f"{chunk.title} {chunk.heading} {header_preview}")}
        if query_set and header_tokens:
            header_hits = len(query_set & header_tokens)
            if header_hits:
                bonus += min(1.5, 0.30 * header_hits)
        clean_heading = chunk.heading.lstrip("# ").strip().lower()
        if len(clean_heading) >= 8 and clean_heading in query_lower:
            bonus += 1.40
        if idx == 0 and any(w in full_query_set for w in ("paid", "plan", "price", "pricing", "born", "birth", "overview")):
            bonus *= 1.35
        if wants_recent:
            current_yr = date.today().year
            if any(
                bad_h in clean_heading
                for bad_h in ("future roadmap", "upcoming", "unsupported", "end-of-life", "end of life", "historical release")
            ):
                bonus *= 0.35
            else:
                chunk_years = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", chunk.text[:900])]
                released_years = [y for y in chunk_years if y <= current_yr]
                if released_years:
                    max_yr = max(released_years)
                    if max_yr >= current_yr:
                        bonus *= 1.95
                    elif max_yr == current_yr - 1:
                        bonus *= 1.55
                    elif max_yr == current_yr - 2:
                        bonus *= 1.30
                    elif max_yr <= current_yr - 11:
                        bonus *= 0.25
                elif any(str(current_yr - d) in f"{clean_heading} {header_preview}" for d in (0, 1, 2)):
                    bonus *= 1.25
        if asks_for_release:
            if clean_heading in {"download", "downloads", "sha1", "sha256", "checksum", "checksums", "mirrors", "sponsors", "contributing"}:
                bonus *= 0.35
            elif ("release" in f"{clean_heading} {chunk_head_250}") and release_date_re.search(chunk.text[:350]):
                bonus *= 1.45
        if not asks_for_dissent:
            if any(m in chunk_head_250 for m in ("dissenting", "concurring", "j., dissenting", "j., concurring")):
                bonus *= 0.55
            elif any(m in chunk_head_250 for m in ("opinion of the court", "delivered the opinion", "we hold")):
                bonus *= 1.25
        if tabular_query:
            table_lines = [line for line in chunk.text.splitlines() if line.strip().startswith("|")]
            max_cols = max((line.strip().strip("|").count("|") + 1 for line in table_lines), default=0)
            if max_cols >= 3 and len(table_lines) >= 12:
                bonus *= 2.10
            elif max_cols >= 3 and len(table_lines) >= 5:
                bonus *= 1.60
            elif len(table_lines) >= 5:
                bonus *= 1.25
            elif table_lines:
                bonus *= 1.15
            if table_lines:
                chunk_low = chunk.text.lower()
                bs_hits = sum(1 for marker in balance_sheet_markers if marker in chunk_low)
                if bs_hits >= 3:
                    bonus *= 2.25 if (asks_balance_sheet and bs_hits >= 4) else 1.45
                if asks_balance_sheet and "statement of financial position" in chunk_low:
                    bonus *= 1.50
                if any(
                    kw in clean_heading
                    for kw in (
                        "medal table",
                        "state rankings",
                        "population by state",
                        "balance sheet",
                        "financial position",
                        "final standings",
                        "final ranking",
                        "tournament ranking",
                    )
                ):
                    bonus *= 1.30
        if not asks_for_changes and any(p in clean_heading for p in ("changes in medal", "reallocation", "stripped")):
            bonus *= 0.35
        if clean_heading in {"references", "external links", "see also", "notes", "further reading"}:
            bonus *= 0.45
        adjusted_scores.append(base_score * bonus)

    return [
        TextChunk(
            url=chunk.url,
            title=chunk.title,
            heading=chunk.heading,
            text=chunk.text,
            score=score,
            slice_id=chunk.slice_id,
            published_date=chunk.published_date,
            is_replaced=chunk.is_replaced,
            quality_multiplier=chunk.quality_multiplier,
        )
        for chunk, score in zip(chunks, adjusted_scores)
    ]


def _freshness_multiplier(published_date: str, is_replaced: bool) -> float:
    """Prefer newest valid sources and strongly downrank replaced/deprecated pages."""
    if is_replaced:
        return 0.45
    year_match = re.match(r"^(20\d{2})", (published_date or "").strip())
    if not year_match:
        return 1.0
    year = int(year_match.group(1))
    if year >= 2026:
        return 1.25
    if year == 2025:
        return 1.12
    if year == 2024:
        return 1.04
    return 0.85


def rank_chunks(
    query: str,
    pages: list[PageInput],
    *,
    top_k: int = 5,
    prefer_official: bool = True,
) -> list[TextChunk]:
    """Chunk all pages by heading and return top_k chunks ranked by BM25."""
    all_chunks: list[TextChunk] = []
    for page in pages:
        all_chunks.extend(chunk_by_heading(page))

    scored = score_chunks(query, all_chunks)
    adjusted: list[TextChunk] = []
    for c in scored:
        mult = 1.0
        if c.score > 0:
            if prefer_official and is_official_docs_url(c.url):
                mult *= 1.35
            mult *= _freshness_multiplier(c.published_date, c.is_replaced)
            mult *= c.quality_multiplier
        adjusted.append(
            TextChunk(
                url=c.url,
                title=c.title,
                heading=c.heading,
                text=c.text,
                score=c.score * mult,
                slice_id=c.slice_id,
                published_date=c.published_date,
                is_replaced=c.is_replaced,
                quality_multiplier=c.quality_multiplier,
            )
        )
    adjusted.sort(key=lambda c: c.score, reverse=True)
    return adjusted[:top_k]


def sentence_exists_in_chunks(sentence: str, chunks: list[TextChunk]) -> str | None:
    """Return the matching source URL if sentence appears verbatim (whitespace-normalized)."""
    target = " ".join(sentence.split()).strip().lower()
    if len(target) < 8:
        return None
    for chunk in chunks:
        haystack = " ".join(chunk.text.split()).lower()
        if target in haystack:
            return chunk.url
    return None
