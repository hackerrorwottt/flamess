"""Heading-based chunking, BM25 ranking, and token/sentence utilities."""

from __future__ import annotations

from dataclasses import dataclass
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
    "statcan.gc.ca",
    "python.org",
    "postgresql.org",
    "fastapi.tiangolo.com",
    "djangoproject.com",
    "ruby-lang.org",
    "go.dev",
    "pkg.go.dev",
    "sqlite.org",
    "aclanthology.org",
    "mozilla.org",
    "w3.org",
    "rfc-editor.org",
    "arxiv.org",
    "readthedocs.io",
    "cloudflare.com",
    "olympics.com",
    "fifa.com",
    "en.wikipedia.org",
    "github.com",
)
OFFICIAL_TLDS = (".gov", ".edu", ".mil")
OFFICIAL_PATH_PREFIXES = ("/docs/", "/documentation/", "/manual/", "/reference/", "/api/", "/spec/")
LOW_QUALITY_WRAPPER_HOSTS = (
    "brainly.com",
    "cliffsnotes.com",
    "collegesidekick.com",
    "chegg.com",
    "coursehero.com",
    "legalclarity.org",
    "courtdocket.org",
    "patentcourt.org",
    "handwiki.org",
)
NON_ENGLISH_PATH_RE = re.compile(r"^/(?:ja|zh|zh-cn|zh-tw|ko|de|fr|es|ru|pt|it|nl|pl|vi|ar|uk)(?:/|$)", re.IGNORECASE)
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
    path = (parsed.path or "").lower()
    if not host:
        return False
    if host in LOW_QUALITY_WRAPPER_HOSTS or "/footnote/q/" in path:
        return False
    if host.endswith("wikipedia.org") and any(
        meta in path for meta in ("/wiki/talk:", "/wiki/user:", "/wiki/wikipedia:", "/wiki/category:")
    ):
        return False
    if host.startswith(OFFICIAL_HOST_PREFIXES) or host.endswith(OFFICIAL_TLDS) or ".gov." in host or host.endswith(".gc.ca"):
        return True
    if any(host == d or host.endswith(f".{d}") for d in OFFICIAL_DOMAINS):
        return True
    return any(path.startswith(prefix) for prefix in OFFICIAL_PATH_PREFIXES)


def is_wrapper_or_meta_url(url: str) -> bool:
    """Detect third-party summary/QA/eval-dump wrappers or wiki Talk pages that should not outrank primary sources."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    path = (parsed.path or "").lower()
    if host in LOW_QUALITY_WRAPPER_HOSTS or "/footnote/q/" in path or "financebench" in path:
        return True
    if host.endswith("wikipedia.org") and any(
        meta in path for meta in ("/wiki/talk:", "/wiki/user:", "/wiki/wikipedia:", "/wiki/category:")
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


def _split_long_section(heading: str, body: str, max_words: int = 180) -> list[str]:
    """Split oversized sections into paragraph-aligned chunks while keeping heading context."""
    paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
    if not paragraphs:
        return [heading] if heading else []

    chunks: list[str] = []
    current_parts: list[str] = []
    current_words = 0

    for para in paragraphs:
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

    query_tokens = tokenize_for_bm25(query)
    corpus_tokens = [tokenize_for_bm25(f"{chunk.title} {chunk.text}") for chunk in chunks]
    if not query_tokens or not any(corpus_tokens):
        return list(chunks)

    bm25 = BM25Okapi(corpus_tokens)
    scores = [float(s) for s in bm25.get_scores(query_tokens)]

    # BM25Okapi IDF collapses to 0 when N <= 2 and df == 1; fall back to normalized TF match.
    if max(scores, default=0.0) <= 0.0:
        scores = [
            sum(tokens.count(qt) for qt in query_tokens) / max(1, len(tokens))
            for tokens in corpus_tokens
        ]

    query_set = set(query_tokens)
    tabular_query = bool(query_set & TABULAR_QUERY_TERMS)
    adjusted_scores: list[float] = []
    for chunk, base_score in zip(chunks, scores):
        bonus = 1.0
        header_preview = " ".join(chunk.text.splitlines()[:2]).lower()
        header_tokens = set(tokenize_for_bm25(f"{chunk.heading} {header_preview}"))
        if query_set and header_tokens:
            header_hits = len(query_set & header_tokens)
            if header_hits:
                bonus += min(1.2, 0.25 * header_hits)
        if tabular_query and any(line.strip().startswith("|") for line in chunk.text.splitlines()):
            bonus *= 1.35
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
