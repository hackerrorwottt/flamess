"""In-memory watched-page snapshot store and section-level diffing."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib

from app.ranker import TextChunk


@dataclass(frozen=True)
class WatchSnapshot:
    """Stored baseline state for a watched URL."""

    url: str
    content_hash: str
    sections: dict[str, str]
    checked_at: str


@dataclass(frozen=True)
class WatchDiffResult:
    """Comparison result between current page sections and prior snapshot."""

    url: str
    status: str
    changed: bool
    added: list[str]
    removed: list[str]
    modified: list[dict[str, str]]
    checked_at: str


_WATCH_STORE: dict[str, WatchSnapshot] = {}


def reset_watch_store() -> None:
    """Clear all watched-page snapshots (used by tests)."""
    _WATCH_STORE.clear()


def list_watched_urls() -> list[dict[str, str]]:
    """Return metadata for currently watched URLs."""
    return [
        {"url": snap.url, "checked_at": snap.checked_at, "content_hash": snap.content_hash}
        for snap in _WATCH_STORE.values()
    ]


def _chunks_to_section_map(chunks: list[TextChunk]) -> dict[str, str]:
    """Map unique section headings to normalized section text."""
    sections: dict[str, str] = {}
    counts: dict[str, int] = {}
    for chunk in chunks:
        base_heading = chunk.heading or "(intro)"
        idx = counts.get(base_heading, 0) + 1
        counts[base_heading] = idx
        key = base_heading if idx == 1 else f"{base_heading} [{idx}]"
        sections[key] = " ".join(chunk.text.split())
    return sections


def check_and_update_watch(url: str, clean_text: str, chunks: list[TextChunk]) -> WatchDiffResult:
    """Record initial snapshot or compute added/removed/modified sections since last check."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    new_sections = _chunks_to_section_map(chunks)
    new_hash = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()[:16]

    prev = _WATCH_STORE.get(url)
    _WATCH_STORE[url] = WatchSnapshot(
        url=url,
        content_hash=new_hash,
        sections=new_sections,
        checked_at=now_iso,
    )

    if prev is None:
        return WatchDiffResult(
            url=url,
            status="baseline_recorded",
            changed=False,
            added=[],
            removed=[],
            modified=[],
            checked_at=now_iso,
        )

    added = [h for h in new_sections if h not in prev.sections]
    removed = [h for h in prev.sections if h not in new_sections]
    modified = [
        {
            "heading": h,
            "before_preview": prev.sections[h][:160],
            "after_preview": new_sections[h][:160],
        }
        for h in new_sections
        if h in prev.sections and new_sections[h] != prev.sections[h]
    ]

    changed = bool(added or removed or modified)
    return WatchDiffResult(
        url=url,
        status="changed" if changed else "unchanged",
        changed=changed,
        added=added,
        removed=removed,
        modified=modified,
        checked_at=now_iso,
    )
