"""Heading-based chunking, BM25 ranking, and token/sentence utilities."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from urllib.parse import urlparse

from rank_bm25 import BM25Okapi

TOKEN_SPLIT_RE = re.compile(r"[a-z0-9]+")
HEADING_LINE_RE = re.compile(r"^(#{1,6})\s+(.+)$")

OFFICIAL_HOST_PREFIXES = ("docs.", "developer.", "api.", "man.", "spec.", "learn.")
OFFICIAL_DOMAINS = (
    "github.com",
    "python.org",
    "postgresql.org",
    "fastapi.tiangolo.com",
    "mozilla.org",
    "w3.org",
    "rfc-editor.org",
    "arxiv.org",
    "readthedocs.io",
    "github.io",
)
OFFICIAL_TLDS = (".gov", ".edu", ".org")
OFFICIAL_PATH_PREFIXES = ("/docs/", "/documentation/", "/manual/", "/reference/", "/api/", "/spec/")


def is_official_docs_url(url: str) -> bool:
    """Heuristic check for official documentation, standards, and authoritative domains."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    path = (parsed.path or "").lower()
    if not host:
        return False
    if host.startswith(OFFICIAL_HOST_PREFIXES) or host.endswith(OFFICIAL_TLDS):
        return True
    if any(host == d or host.endswith(f".{d}") for d in OFFICIAL_DOMAINS):
        return True
    return any(path.startswith(prefix) for prefix in OFFICIAL_PATH_PREFIXES)


@dataclass(frozen=True)
class PageInput:
    """Extracted clean text from a single fetched URL."""

    url: str
    title: str
    clean_text: str


@dataclass(frozen=True)
class TextChunk:
    """A heading-scoped passage extracted from a page."""

    url: str
    title: str
    heading: str
    text: str
    score: float = 0.0
    slice_id: str = ""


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

    return [
        TextChunk(
            url=chunk.url,
            title=chunk.title,
            heading=chunk.heading,
            text=chunk.text,
            score=score,
            slice_id=chunk.slice_id,
        )
        for chunk, score in zip(chunks, scores)
    ]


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
    if prefer_official:
        scored = [
            TextChunk(
                url=c.url,
                title=c.title,
                heading=c.heading,
                text=c.text,
                # Boost only chunks that already match the query so irrelevant docs never win.
                score=c.score * 1.35 if (c.score > 0 and is_official_docs_url(c.url)) else c.score,
                slice_id=c.slice_id,
            )
            for c in scored
        ]
    scored.sort(key=lambda c: c.score, reverse=True)
    return scored[:top_k]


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
