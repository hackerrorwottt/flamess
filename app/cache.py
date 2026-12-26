"""Lightweight in-memory TTL cache for fetched pages and search responses."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import time
from typing import Generic, TypeVar

T = TypeVar("T")

DEFAULT_CACHE_TTL_SECONDS = 300.0
MAX_CACHE_ENTRIES = 256


@dataclass
class _CacheEntry(Generic[T]):
    value: T
    expires_at: float


class TTLCache(Generic[T]):
    """Bounded in-memory TTL cache keyed by deterministic string keys."""

    def __init__(self, ttl_seconds: float = DEFAULT_CACHE_TTL_SECONDS, max_entries: int = MAX_CACHE_ENTRIES) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._store: dict[str, _CacheEntry[T]] = {}

    def get(self, key: str) -> T | None:
        """Return cached value if present and unexpired."""
        entry = self._store.get(key)
        if entry is None:
            return None
        if time.monotonic() >= entry.expires_at:
            self._store.pop(key, None)
            return None
        return entry.value

    def set(self, key: str, value: T, *, ttl_seconds: float | None = None) -> None:
        """Insert value with TTL, evicting oldest entry if capacity is reached."""
        if len(self._store) >= self._max_entries and key not in self._store:
            oldest_key = next(iter(self._store))
            self._store.pop(oldest_key, None)
        ttl = self._ttl if ttl_seconds is None else ttl_seconds
        self._store[key] = _CacheEntry(value=value, expires_at=time.monotonic() + ttl)

    def clear(self) -> None:
        """Remove all cached entries."""
        self._store.clear()


def cookie_cache_key(cookie_header: str) -> str:
    """Hash cookies with SHA-256 so raw cookie values are never stored as cache keys."""
    cleaned = cookie_header.strip()
    if not cleaned:
        return "anon"
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


page_cache: TTLCache[object] = TTLCache(ttl_seconds=300.0)
search_response_cache: TTLCache[object] = TTLCache(ttl_seconds=180.0)
auth_session_cache: TTLCache[str] = TTLCache(ttl_seconds=300.0)


def clear_all_caches() -> None:
    """Clear page, search response, and auth session caches (used by tests)."""
    page_cache.clear()
    search_response_cache.clear()
    auth_session_cache.clear()
