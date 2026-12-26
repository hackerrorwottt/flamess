"""Search client, SSRF-safe URL validation, and parallel page fetching."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import ipaddress
import socket
from typing import Awaitable, Callable
from urllib.parse import urljoin, urlparse

import httpx

from app.cache import cookie_cache_key, page_cache
from app.config import Settings, load_settings

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
MAX_REDIRECTS = 5
ALLOWED_SCHEMES = {"http", "https"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".arpa")
ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
PDF_CONTENT_TYPES = ("application/pdf",)

ResolverFn = Callable[[str, int | None], Awaitable[list[str]]]


class UnsafeURLError(ValueError):
    """Raised when a URL targets a disallowed scheme, private IP, or local host."""


@dataclass(frozen=True)
class SearchHit:
    """Single search result returned by the search provider."""

    url: str
    title: str
    snippet: str
    published_date: str | None = None
    score: float = 0.0


@dataclass(frozen=True)
class FetchedPage:
    """Successfully fetched page content."""

    url: str
    final_url: str
    status_code: int
    html: str
    content_type: str = "text/html"
    content_bytes: bytes = b""
    last_modified: str | None = None
    from_cache: bool = False


@dataclass(frozen=True)
class SkippedURL:
    """Record of a candidate URL skipped during validation or fetch."""

    url: str
    reason: str


@dataclass(frozen=True)
class SearchFetchResult:
    """Combined results from search and parallel page fetching."""

    hits: list[SearchHit]
    pages: list[FetchedPage]
    skipped: list[SkippedURL]


def _is_public_ip(ip_str: str) -> bool:
    """Return True only when ip_str parses as a globally routable IP address."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False

    # Unwrap IPv4-mapped IPv6 addresses such as ::ffff:127.0.0.1 before checking.
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    return (
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


async def _default_resolve_host_ips(host: str, port: int | None) -> list[str]:
    """Resolve host to a deduplicated list of IP address strings."""
    target_port = port or 80

    def _lookup() -> list[str]:
        infos = socket.getaddrinfo(host, target_port, type=socket.SOCK_STREAM)
        ips: list[str] = []
        for info in infos:
            sockaddr = info[4]
            if sockaddr:
                ip = sockaddr[0]
                if ip not in ips:
                    ips.append(ip)
        return ips

    try:
        return await asyncio.to_thread(_lookup)
    except socket.gaierror as exc:
        raise UnsafeURLError(f"DNS resolution failed for host: {host}") from exc


def _is_test_injection_url(parsed, test_injection_path: str) -> bool:
    """Return True only when URL points to allowed local test fixtures."""
    host = (parsed.hostname or "").rstrip(".").lower()
    return host in LOOPBACK_HOSTS and parsed.path in {test_injection_path, "/test-locked"}


async def validate_fetch_url(
    url: str,
    *,
    allow_test_injection: bool = False,
    test_injection_path: str = "/test-injection",
    resolver: ResolverFn | None = None,
) -> str:
    """Validate URL safety, blocking private/local targets except optional /test-injection."""
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise UnsafeURLError(f"Disallowed URL scheme: {parsed.scheme or '<empty>'}")
    if not parsed.hostname:
        raise UnsafeURLError("URL must include a hostname")
    if parsed.username or parsed.password:
        raise UnsafeURLError("URLs with embedded credentials are not allowed")

    if allow_test_injection and _is_test_injection_url(parsed, test_injection_path):
        return parsed.geturl()

    host = parsed.hostname.rstrip(".").lower()
    if host in LOOPBACK_HOSTS or host.endswith(BLOCKED_HOST_SUFFIXES):
        raise UnsafeURLError(f"Disallowed local or internal hostname: {host}")

    try:
        ipaddress.ip_address(host)
    except ValueError:
        resolve_fn = resolver or _default_resolve_host_ips
        ips = await resolve_fn(host, parsed.port)
        if not ips:
            raise UnsafeURLError(f"No IP addresses resolved for host: {host}")
    else:
        ips = [host]

    for ip in ips:
        if not _is_public_ip(ip):
            raise UnsafeURLError(f"Disallowed non-public IP address: {ip}")

    return parsed.geturl()


def _normalize_mime(content_type: str) -> str:
    """Extract lowercase mime type from Content-Type header."""
    return content_type.split(";", 1)[0].strip().lower() if content_type else ""


def _is_allowed_content_type(content_type: str, *, allow_pdf: bool = False) -> bool:
    """Allow HTML and plain-text responses (and PDF when allow_pdf=True)."""
    if not content_type:
        return True
    mime = _normalize_mime(content_type)
    if mime in ALLOWED_CONTENT_TYPES:
        return True
    return allow_pdf and mime in PDF_CONTENT_TYPES


async def fetch_page(
    url: str,
    *,
    client: httpx.AsyncClient,
    allow_test_injection: bool = False,
    test_injection_path: str = "/test-injection",
    resolver: ResolverFn | None = None,
    cookie_header: str = "",
    allow_pdf: bool = False,
    use_cache: bool = True,
) -> FetchedPage:
    """Fetch a single URL safely, validating redirects and scoping cookies to the initial host."""
    current_url = await validate_fetch_url(
        url,
        allow_test_injection=allow_test_injection,
        test_injection_path=test_injection_path,
        resolver=resolver,
    )
    cache_key = f"{current_url}|{int(allow_pdf)}|{cookie_cache_key(cookie_header)}"
    if use_cache:
        cached_page = page_cache.get(cache_key)
        if isinstance(cached_page, FetchedPage):
            return FetchedPage(
                url=cached_page.url,
                final_url=cached_page.final_url,
                status_code=cached_page.status_code,
                html=cached_page.html,
                content_type=cached_page.content_type,
                content_bytes=cached_page.content_bytes,
                last_modified=cached_page.last_modified,
                from_cache=True,
            )

    initial_host = (urlparse(current_url).hostname or "").rstrip(".").lower()
    scoped_cookie = cookie_header.strip()

    for _ in range(MAX_REDIRECTS + 1):
        current_host = (urlparse(current_url).hostname or "").rstrip(".").lower()
        headers = {"User-Agent": "EvidenceSearchBot/0.1"}
        # Never forward cookies to a different domain, including across redirects.
        if scoped_cookie and current_host == initial_host:
            headers["Cookie"] = scoped_cookie

        response = await client.get(
            current_url,
            follow_redirects=False,
            headers=headers,
        )
        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("location")
            if not location:
                raise httpx.HTTPStatusError(
                    "Redirect missing Location header",
                    request=response.request,
                    response=response,
                )
            next_url = urljoin(current_url, location)
            # Never allow an external redirect to pivot into local /test-injection.
            current_url = await validate_fetch_url(
                next_url,
                allow_test_injection=False,
                test_injection_path=test_injection_path,
                resolver=resolver,
            )
            continue

        if response.status_code in {401, 403}:
            raise PermissionError(f"Page is locked (HTTP {response.status_code} authentication required)")

        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if not _is_allowed_content_type(content_type, allow_pdf=allow_pdf):
            raise ValueError(f"Unsupported content-type: {content_type}")

        mime = _normalize_mime(content_type) or "text/html"
        is_pdf = mime in PDF_CONTENT_TYPES
        fetched = FetchedPage(
            url=url,
            final_url=current_url,
            status_code=response.status_code,
            html="" if is_pdf else response.text,
            content_type=mime,
            content_bytes=response.content if is_pdf else b"",
            last_modified=response.headers.get("last-modified"),
            from_cache=False,
        )
        if use_cache:
            page_cache.set(cache_key, fetched)
        return fetched

    raise httpx.TooManyRedirects(f"Exceeded {MAX_REDIRECTS} redirects")


async def fetch_pages_parallel(
    urls: list[str],
    *,
    settings: Settings | None = None,
    allow_test_injection: bool = False,
    client: httpx.AsyncClient | None = None,
    resolver: ResolverFn | None = None,
    cookie_header: str = "",
    allow_pdf: bool = False,
    use_cache: bool = True,
) -> tuple[list[FetchedPage], list[SkippedURL]]:
    """Fetch candidate URLs in parallel, skipping blocked, unsafe, or timed-out pages."""
    cfg = settings or load_settings()

    async def _run_with_client(active_client: httpx.AsyncClient) -> tuple[list[FetchedPage], list[SkippedURL]]:
        tasks = [
            fetch_page(
                url,
                client=active_client,
                allow_test_injection=allow_test_injection,
                test_injection_path=cfg.test_injection_path,
                resolver=resolver,
                cookie_header=cookie_header if len(urls) == 1 else "",
                allow_pdf=allow_pdf,
                use_cache=use_cache,
            )
            for url in urls
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        pages: list[FetchedPage] = []
        skipped: list[SkippedURL] = []
        for url, result in zip(urls, results):
            if isinstance(result, BaseException):
                skipped.append(SkippedURL(url=url, reason=str(result) or type(result).__name__))
            else:
                pages.append(result)
        return pages, skipped

    if client is not None:
        return await _run_with_client(client)

    timeout = httpx.Timeout(cfg.request_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout) as owned_client:
        return await _run_with_client(owned_client)


VALID_TIME_RANGES = {"day", "week", "month", "year"}


async def filter_safe_hits(
    hits: list[SearchHit],
    *,
    settings: Settings | None = None,
    resolver: ResolverFn | None = None,
) -> tuple[list[SearchHit], list[SkippedURL]]:
    """Validate search hits against SSRF rules (strictly public URLs only)."""
    cfg = settings or load_settings()
    tasks = [
        validate_fetch_url(
            hit.url,
            allow_test_injection=False,
            test_injection_path=cfg.test_injection_path,
            resolver=resolver,
        )
        for hit in hits
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    safe_hits: list[SearchHit] = []
    skipped: list[SkippedURL] = []
    for hit, result in zip(hits, results):
        if isinstance(result, BaseException):
            skipped.append(SkippedURL(url=hit.url, reason=str(result) or type(result).__name__))
        else:
            safe_hits.append(hit)
    return safe_hits, skipped


async def search_tavily(
    query: str,
    *,
    freshness: str = "",
    max_results: int | None = None,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> list[SearchHit]:
    """Query Tavily Search API and return top search hits."""
    cfg = settings or load_settings()
    if not cfg.search_api_key:
        raise RuntimeError("SEARCH_API_KEY is not configured in .env")

    target_count = max_results or cfg.max_search_results
    payload: dict[str, object] = {
        "api_key": cfg.search_api_key,
        "query": query,
        "max_results": target_count,
        "search_depth": "basic",
        "include_answer": False,
        "include_raw_content": False,
    }
    norm_freshness = freshness.strip().lower()
    if norm_freshness in VALID_TIME_RANGES:
        payload["time_range"] = norm_freshness

    async def _post(active_client: httpx.AsyncClient) -> list[SearchHit]:
        response = await active_client.post(TAVILY_SEARCH_URL, json=payload)
        response.raise_for_status()
        data = response.json()
        hits: list[SearchHit] = []
        for item in data.get("results", []):
            url = (item.get("url") or "").strip()
            if not url:
                continue
            raw_date = item.get("published_date")
            published_date = str(raw_date).strip() if raw_date else None
            raw_score = item.get("score")
            score = float(raw_score) if isinstance(raw_score, (int, float)) else 0.0
            hits.append(
                SearchHit(
                    url=url,
                    title=(item.get("title") or "").strip(),
                    snippet=(item.get("content") or "").strip(),
                    published_date=published_date or None,
                    score=score,
                )
            )
        return hits[:target_count]

    if client is not None:
        return await _post(client)

    timeout = httpx.Timeout(cfg.request_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout) as owned_client:
        return await _post(owned_client)


async def search_and_fetch(
    query: str,
    *,
    search_query: str | None = None,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    resolver: ResolverFn | None = None,
) -> SearchFetchResult:
    """Search Tavily and fetch top results in parallel with strict public-URL safety."""
    cfg = settings or load_settings()

    async def _run(active_client: httpx.AsyncClient) -> SearchFetchResult:
        hits = await search_tavily(search_query or query, settings=cfg, client=active_client)
        urls = [hit.url for hit in hits]
        # /search must never fetch private/local addresses or /test-injection.
        pages, skipped = await fetch_pages_parallel(
            urls,
            settings=cfg,
            allow_test_injection=False,
            client=active_client,
            resolver=resolver,
            allow_pdf=True,
        )
        return SearchFetchResult(hits=hits, pages=pages, skipped=skipped)

    if client is not None:
        return await _run(client)

    timeout = httpx.Timeout(cfg.request_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout) as owned_client:
        return await _run(owned_client)
