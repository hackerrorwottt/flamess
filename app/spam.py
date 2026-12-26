"""Originality and anti-spam assessment that preserves good small sites."""

from __future__ import annotations

from dataclasses import dataclass
import re

from app.ranker import is_official_docs_url

LISTICLE_RE = re.compile(
    r"\b(top\s+\d+|best\s+\d+|\d+\s+best|ultimate\s+list|you\s+must\s+try|top\s+(?:job\s+)?queues|best\s+(?:job\s+)?queues|top\s+picks|buyer['’]?s\s+guide|queues\s+reviewed)\b",
    re.IGNORECASE,
)
AFFILIATE_DISCLOSURE_RE = re.compile(
    r"\b(affiliate\s+links?|earn\s+a\s+commission|we\s+(?:may\s+)?earn|referral\s+links?|paid\s+partnership|sponsored\s+(?:post|content)|affiliate\s+disclosure|partner\s+links?)\b",
    re.IGNORECASE,
)
AFFILIATE_URL_RE = re.compile(
    r"([?&](?:tag|aff_id|affiliate|partner|ref)=|amzn\.to/|shareasale\.com|impact\.com|rstyle\.me)",
    re.IGNORECASE,
)
ORIGINAL_EVIDENCE_RE = re.compile(
    r"\b(we\s+benchmarked|we\s+measured|we\s+tested|i\s+benchmarked|i\s+measured|i\s+tested|our\s+benchmarks?|benchmark\s+results?|in\s+production|measured\s+latency|p95|p99|throughput|real\s+workload|single\s+(?:node|server|machine)|postmortem)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SourceQuality:
    """Computed spam vs originality assessment for a candidate page."""

    trust_delta: float
    rank_multiplier: float
    is_spam: bool
    is_original: bool
    reasons: list[str]


def _word_shingles(text: str, size: int = 4) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < size:
        return set()
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def _has_near_duplicate_sibling(text: str, sibling_texts: list[str]) -> bool:
    """Detect syndicated or copied boilerplate shared across sibling results."""
    mine = _word_shingles(text)
    if len(mine) < 4:
        return False
    for other in sibling_texts:
        if other.strip() == text.strip():
            continue
        theirs = _word_shingles(other)
        if not theirs:
            continue
        overlap = len(mine & theirs) / min(len(mine), len(theirs))
        if overlap >= 0.35:
            return True
    return False


def assess_source_quality(
    *,
    url: str,
    title: str,
    text: str,
    raw_html: str = "",
    sibling_texts: list[str] | None = None,
) -> SourceQuality:
    """Score originality vs affiliate/listicle spam without penalizing small domains."""
    combined = f"{title} {text}"
    trust_delta = 0.0
    rank_multiplier = 1.0
    reasons: list[str] = []
    spam_signals = 0

    if LISTICLE_RE.search(title) or LISTICLE_RE.search(url):
        spam_signals += 1
        trust_delta -= 0.15
        rank_multiplier *= 0.65
        reasons.append("listicle pattern (-0.15)")

    if AFFILIATE_DISCLOSURE_RE.search(combined) or AFFILIATE_URL_RE.search(raw_html or combined):
        spam_signals += 2
        trust_delta -= 0.25
        rank_multiplier *= 0.50
        reasons.append("affiliate links/disclosure (-0.25)")

    if sibling_texts and not is_official_docs_url(url) and _has_near_duplicate_sibling(text, sibling_texts):
        spam_signals += 1
        trust_delta -= 0.15
        rank_multiplier *= 0.65
        reasons.append("duplicate listicle boilerplate (-0.15)")

    is_original = False
    if is_official_docs_url(url) and spam_signals == 0:
        is_original = True
        reasons.append("primary/official source")

    if (
        spam_signals == 0
        and (ORIGINAL_EVIDENCE_RE.search(combined) or "<pre" in raw_html.lower() or "```" in text)
    ):
        is_original = True
        trust_delta += 0.15
        rank_multiplier *= 1.25
        reasons.append("original benchmarks/testing (+0.15)")

    is_spam = spam_signals >= 1
    return SourceQuality(
        trust_delta=round(trust_delta, 2),
        rank_multiplier=round(max(0.25, min(1.6, rank_multiplier)), 2),
        is_spam=is_spam,
        is_original=is_original,
        reasons=reasons,
    )
