"""Search client, SSRF-safe URL validation, and parallel page fetching."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import ipaddress
import re
import socket
import ssl
from typing import Awaitable, Callable
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup
import httpx
try:
    import truststore
except ImportError:  # pragma: no cover
    truststore = None  # type: ignore[assignment]

from app.cache import auth_session_cache, cookie_cache_key, page_cache
from app.config import Settings, load_settings


def _build_ssl_context() -> ssl.SSLContext | bool:
    """Use OS trust store (via truststore) so servers missing intermediate certs verify strictly."""
    if truststore is not None:
        try:
            return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except Exception:
            pass
    return True

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
USER_AGENT = "EvidenceSearch/1.0 (bot@evidencesearch.org)"
MAX_REDIRECTS = 5
ALLOWED_SCHEMES = {"http", "https"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".arpa")
ALLOWED_CONTENT_TYPES = (
    "text/html",
    "application/xhtml+xml",
    "text/plain",
    "text/csv",
    "text/markdown",
    "text/xml",
    "application/xml",
)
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
    allowed_cookie_host: str | None = None,
    allow_pdf: bool = False,
    use_cache: bool = True,
) -> FetchedPage:
    """Fetch a single URL safely, validating redirects and scoping cookies to the target host."""
    current_url = await validate_fetch_url(
        url,
        allow_test_injection=allow_test_injection,
        test_injection_path=test_injection_path,
        resolver=resolver,
    )
    initial_host = (urlparse(current_url).hostname or "").rstrip(".").lower()
    expected_cookie_host = (allowed_cookie_host or initial_host).rstrip(".").lower()
    effective_cookie = cookie_header.strip() if initial_host == expected_cookie_host else ""

    cache_key = f"{current_url}|{int(allow_pdf)}|{cookie_cache_key(effective_cookie)}"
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

    for _ in range(MAX_REDIRECTS + 1):
        current_host = (urlparse(current_url).hostname or "").rstrip(".").lower()
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf;q=0.8,*/*;q=0.7",
            "Accept-Language": "en-US,en;q=0.9",
        }
        # Never forward cookies to a different domain, including across redirects.
        if effective_cookie and current_host == expected_cookie_host:
            headers["Cookie"] = effective_cookie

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
        mime = _normalize_mime(content_type) or "text/html"
        raw_bytes = response.content if (mime in PDF_CONTENT_TYPES or mime == "application/octet-stream") else b""
        # Official hosts (govinfo.gov, sec.gov) occasionally serve PDFs as application/octet-stream.
        sniffed_pdf = (
            allow_pdf
            and mime == "application/octet-stream"
            and (
                current_url.lower().split("?", 1)[0].endswith(".pdf")
                or raw_bytes[:5] == b"%PDF-"
            )
        )
        if sniffed_pdf:
            mime = "application/pdf"
        elif not _is_allowed_content_type(content_type, allow_pdf=allow_pdf):
            raise ValueError(f"Unsupported content-type: {content_type}")

        is_pdf = mime in PDF_CONTENT_TYPES
        fetched = FetchedPage(
            url=url,
            final_url=current_url,
            status_code=response.status_code,
            html="" if is_pdf else response.text,
            content_type=mime,
            content_bytes=raw_bytes if is_pdf else b"",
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
    allowed_cookie_host: str | None = None,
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
                allowed_cookie_host=allowed_cookie_host,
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

    read_timeout = max(cfg.request_timeout_seconds, 14.0) if len(urls) == 1 else cfg.request_timeout_seconds
    timeout = httpx.Timeout(read_timeout, connect=min(6.0, read_timeout))
    async with httpx.AsyncClient(timeout=timeout, verify=_build_ssl_context()) as owned_client:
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
            if not published_date:
                published_date = _extract_date_candidate(url) or _extract_date_candidate(
                    f"{item.get('title') or ''} {item.get('content') or ''}"
                )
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
    async with httpx.AsyncClient(timeout=timeout, verify=_build_ssl_context()) as owned_client:
        return await _post(owned_client)


WIKI_SEARCH_URL = "https://en.wikipedia.org/w/api.php"
WIKISOURCE_SEARCH_URL = "https://en.wikisource.org/w/api.php"
US_REPORTER_CITE_RE = re.compile(r"\b(\d{1,4})\s+U\.?S\.?\s+(\d{1,4})\b", re.IGNORECASE)
LEGAL_CASE_QUERY_RE = re.compile(r"\bv\.\s+[A-Z]", re.UNICODE)
WIKI_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "before", "between", "birth", "born",
    "both", "by", "calendar", "chart", "chief", "cite", "death", "dedication", "designer",
    "did", "difference", "distinct", "does", "edition", "engineer", "entirely", "exact",
    "explorer", "feature", "final", "first", "for", "founding", "from", "front", "give",
    "has", "holding", "how", "in", "initial", "is", "it", "launch", "located", "longest",
    "many", "matter", "minor", "most", "named", "namesake", "newest", "not", "notes", "of",
    "official", "officially", "on", "opened", "opening", "or", "original", "other", "over",
    "overview", "papers", "quote", "ranking", "rankings", "recent", "release", "releases",
    "sentence", "separate", "series", "stable", "standings", "summary", "than", "that",
    "the", "this", "to", "took", "total", "totals", "verdict", "was", "were", "what",
    "when", "where", "which", "who", "whom", "with", "within", "year", "years",
}


async def search_primary_legal(
    query: str,
    *,
    max_results: int = 3,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> list[SearchHit]:
    """Resolve primary U.S. reporter opinions (Cornell LII) and Wikisource full texts cleanly."""
    q = (query or "").strip()
    cite_match = US_REPORTER_CITE_RE.search(q)
    is_case = bool(cite_match or LEGAL_CASE_QUERY_RE.search(q))
    if not is_case:
        return []

    wants_separate = any(w in q.lower() for w in ("dissent", "dissenting", "concur", "concurring"))

    async def _run(active_client: httpx.AsyncClient) -> list[SearchHit]:
        hits: list[SearchHit] = []
        if cite_match:
            vol, page_num = cite_match.group(1), cite_match.group(2)
            cornell_url = f"https://www.law.cornell.edu/supremecourt/text/{vol}/{page_num}"
            try:
                r = await active_client.get(
                    cornell_url,
                    follow_redirects=True,
                    headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
                )
                if r.status_code == 200:
                    html = r.text or ""
                    # Consolidated SCOTUS cases return a small "Cases for ..." stub linking to USSC_PRO_... opinions.
                    if "cases for " in html.lower() and len(html) < 40_000:
                        sub_links = list(
                            dict.fromkeys(
                                re.findall(
                                    rf'href=["\'](/supremecourt/text/{re.escape(vol)}/{re.escape(page_num)}/USSC_PRO_[^"\']+)["\']',
                                    html,
                                )
                            )
                        )
                        if sub_links:
                            for idx, sub_path in enumerate(sub_links[:2]):
                                hits.append(
                                    SearchHit(
                                        url=f"https://www.law.cornell.edu{sub_path}",
                                        title=f"{vol} U.S. {page_num} - Cornell LII Opinion {idx + 1}",
                                        snippet=f"Full U.S. Supreme Court opinion text for {vol} U.S. {page_num}.",
                                        published_date=None,
                                        score=0.95 - idx * 0.03,
                                    )
                                )
                        else:
                            hits.append(
                                SearchHit(
                                    url=str(r.url),
                                    title=f"{vol} U.S. {page_num} - Cornell LII",
                                    snippet=f"Full U.S. Supreme Court opinion text for {vol} U.S. {page_num}.",
                                    published_date=None,
                                    score=0.95,
                                )
                            )
                    else:
                        hits.append(
                            SearchHit(
                                url=str(r.url),
                                title=f"{vol} U.S. {page_num} - Cornell LII",
                                snippet=f"Full U.S. Supreme Court opinion text for {vol} U.S. {page_num}.",
                                published_date=None,
                                score=0.95,
                            )
                        )
            except Exception:
                pass

        # Extract concise case-name query for Wikisource full-text opinion lookup.
        case_match = re.search(
            r"([A-Z][A-Za-z0-9'.,-]+(?:\s+[A-Za-z0-9'.,-]+){0,4}\s+v\.\s+[A-Z][A-Za-z0-9'.,-]+(?:\s+[A-Za-z0-9'.,-]+){0,4})",
            q,
        )
        ws_query = case_match.group(1) if case_match else q[:80]
        try:
            ws_resp = await active_client.get(
                WIKISOURCE_SEARCH_URL,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": ws_query,
                    "srlimit": str(max(1, min(6, max_results + 2))),
                    "format": "json",
                },
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            )
            ws_resp.raise_for_status()
            ws_items = ws_resp.json().get("query", {}).get("search", [])
            added = 0
            for idx, item in enumerate(ws_items):
                title = str(item.get("title") or "").strip()
                if not title:
                    continue
                low_title = title.lower()
                if not wants_separate and ("/concurrence" in low_title or "/dissent" in low_title):
                    continue
                slug = quote_plus(title.replace(" ", "_")).replace("%2F", "/")
                url = f"https://en.wikisource.org/wiki/{slug}"
                raw_snip = re.sub(r"<[^>]+>", "", str(item.get("snippet") or ""))
                clean_snip = " ".join(raw_snip.split())
                if "may refer to:" in clean_snip.lower():
                    continue
                hits.append(
                    SearchHit(
                        url=url,
                        title=f"{title} - Wikisource",
                        snippet=clean_snip,
                        published_date=None,
                        score=max(0.55, 0.82 - idx * 0.06),
                    )
                )
                added += 1
                if added >= max_results:
                    break
        except Exception:
            pass
        return hits

    try:
        if client is not None:
            return await _run(client)
        timeout = httpx.Timeout(2.5, connect=2.0)
        async with httpx.AsyncClient(timeout=timeout, verify=_build_ssl_context()) as owned_client:
            return await _run(owned_client)
    except Exception:
        return []


async def search_wikipedia(
    query: str,
    *,
    max_results: int = 5,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> list[SearchHit]:
    """Query Wikipedia's public search API cleanly as a fast non-blocking supplement."""
    q_low = (query or "").lower()
    if any(kw in q_low for kw in ("release", "released", "releaselog", "changelog", "lts", "newest", "latest")):
        return []
    words = [w for w in re.findall(r"[A-Za-z0-9'-]+", query) if w.lower() not in WIKI_STOPWORDS]
    srsearch = " ".join(words[:7]) if words else query.strip()
    if not srsearch:
        return []

    params = {
        "action": "query",
        "list": "search",
        "srsearch": srsearch,
        "srlimit": str(max(1, min(10, max_results))),
        "format": "json",
    }

    async def _get(active_client: httpx.AsyncClient) -> list[SearchHit]:
        resp = await active_client.get(
            WIKI_SEARCH_URL,
            params=params,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        resp.raise_for_status()
        data = resp.json()
        hits: list[SearchHit] = []
        for idx, item in enumerate(data.get("query", {}).get("search", [])):
            title = str(item.get("title") or "").strip()
            if not title or title.startswith(("Talk:", "User:", "Wikipedia:", "Category:", "Template:")):
                continue
            slug = quote_plus(title.replace(" ", "_")).replace("%2F", "/")
            url = f"https://en.wikipedia.org/wiki/{slug}"
            raw_snip = re.sub(r"<[^>]+>", "", str(item.get("snippet") or ""))
            snippet = " ".join(raw_snip.split())
            hits.append(
                SearchHit(
                    url=url,
                    title=f"{title} - Wikipedia",
                    snippet=snippet,
                    published_date=None,
                    score=max(0.30, 0.55 - idx * 0.05),
                )
            )
        return hits

    try:
        if client is not None:
            return await _get(client)
        timeout = httpx.Timeout(2.5, connect=2.0)
        async with httpx.AsyncClient(timeout=timeout, verify=_build_ssl_context()) as owned_client:
            return await _get(owned_client)
    except Exception:
        return []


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
    async with httpx.AsyncClient(timeout=timeout, verify=_build_ssl_context()) as owned_client:
        return await _run(owned_client)


def _format_cookie_header(jar: httpx.Cookies) -> str:
    """Format cookie jar entries into a request Cookie header string."""
    return "; ".join(f"{name}={value}" for name, value in jar.items())


async def resolve_account_cookie(
    account: dict[str, object] | None,
    target_url: str,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    resolver: ResolverFn | None = None,
) -> tuple[str, str | None]:
    """Resolve site-scoped Cookie header and allowed host from an optional account object."""
    if not account or not isinstance(account, dict):
        return "", None

    target_host = (urlparse(target_url).hostname or "").rstrip(".").lower()
    raw_cookie = str(account.get("cookie") or "").strip()
    login_url = str(account.get("login_url") or "").strip()
    username = str(account.get("username") or "").strip()
    password = str(account.get("password") or "").strip()

    allowed_host = target_host or None
    if login_url:
        validated_login_url = await validate_fetch_url(
            login_url,
            allow_test_injection=False,
            test_injection_path=(settings or load_settings()).test_injection_path,
            resolver=resolver,
        )
        login_host = (urlparse(validated_login_url).hostname or "").rstrip(".").lower()
        if target_host and login_host != target_host:
            # Never reuse an account/session across unrelated sites.
            return "", login_host
        allowed_host = login_host
    else:
        validated_login_url = ""

    if raw_cookie:
        return raw_cookie, allowed_host

    if not (validated_login_url and username and password and allowed_host):
        return "", allowed_host

    cache_digest = hashlib.sha256(f"{allowed_host}|{username}|{password}".encode("utf-8")).hexdigest()[:24]
    cached_cookie = auth_session_cache.get(cache_digest)
    if cached_cookie:
        return cached_cookie, allowed_host

    cfg = settings or load_settings()

    async def _authenticate(active_client: httpx.AsyncClient) -> str:
        jar = httpx.Cookies()
        get_resp = await active_client.get(
            validated_login_url,
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT},
        )
        jar.extract_cookies(get_resp)

        action_url = validated_login_url
        form_data: dict[str, str] = {"username": username, "password": password}
        if "html" in (get_resp.headers.get("content-type") or "").lower() and get_resp.text:
            soup = BeautifulSoup(get_resp.text, "html.parser")
            form = soup.find("form")
            if form is not None:
                raw_action = str(form.get("action") or "").strip()
                if raw_action:
                    candidate_action = urljoin(validated_login_url, raw_action)
                    validated_action = await validate_fetch_url(
                        candidate_action,
                        allow_test_injection=False,
                        test_injection_path=cfg.test_injection_path,
                        resolver=resolver,
                    )
                    if (urlparse(validated_action).hostname or "").rstrip(".").lower() == allowed_host:
                        action_url = validated_action
                parsed_fields: dict[str, str] = {}
                user_field = "username"
                pass_field = "password"
                for inp in form.find_all("input"):
                    name = str(inp.get("name") or "").strip()
                    if not name:
                        continue
                    inp_type = str(inp.get("type") or "text").strip().lower()
                    if inp_type == "password":
                        pass_field = name
                    elif inp_type in {"text", "email"} and any(
                        tok in name.lower() for tok in ("user", "email", "login", "name", "id")
                    ):
                        user_field = name
                    elif inp_type == "hidden":
                        parsed_fields[name] = str(inp.get("value") or "")
                parsed_fields[user_field] = username
                parsed_fields[pass_field] = password
                form_data = parsed_fields

        post_headers = {"User-Agent": USER_AGENT}
        existing_cookie = _format_cookie_header(jar)
        if existing_cookie:
            post_headers["Cookie"] = existing_cookie

        post_resp = await active_client.post(
            action_url,
            data=form_data,
            follow_redirects=False,
            headers=post_headers,
        )
        jar.extract_cookies(post_resp)

        if post_resp.status_code in {400, 415, 422} and not jar:
            json_resp = await active_client.post(
                action_url,
                json={"username": username, "password": password},
                follow_redirects=False,
                headers=post_headers,
            )
            jar.extract_cookies(json_resp)
            post_resp = json_resp

        # Follow up to MAX_REDIRECTS only within the same allowed host to capture final session cookies.
        current_resp = post_resp
        current_url = action_url
        for _ in range(MAX_REDIRECTS):
            if current_resp.status_code not in {301, 302, 303, 307, 308}:
                break
            location = current_resp.headers.get("location")
            if not location:
                break
            next_url = await validate_fetch_url(
                urljoin(current_url, location),
                allow_test_injection=False,
                test_injection_path=cfg.test_injection_path,
                resolver=resolver,
            )
            if (urlparse(next_url).hostname or "").rstrip(".").lower() != allowed_host:
                break
            redir_headers = {"User-Agent": USER_AGENT}
            cookie_str = _format_cookie_header(jar)
            if cookie_str:
                redir_headers["Cookie"] = cookie_str
            current_resp = await active_client.get(next_url, follow_redirects=False, headers=redir_headers)
            jar.extract_cookies(current_resp)
            current_url = next_url

        cookie_header_str = _format_cookie_header(jar)
        if cookie_header_str:
            auth_session_cache.set(cache_digest, cookie_header_str)
        return cookie_header_str

    if client is not None:
        return (await _authenticate(client)), allowed_host

    timeout = httpx.Timeout(cfg.request_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout, verify=_build_ssl_context()) as owned_client:
        return (await _authenticate(owned_client)), allowed_host


def _build_source_query_url(search_url: str, query: str) -> tuple[str, bool]:
    """Attach query to search_url via {query}/{q} placeholder or ?q= query parameter."""
    if "{query}" in search_url or "{q}" in search_url:
        encoded = quote_plus(query)
        return search_url.replace("{query}", encoded).replace("{q}", encoded), True
    parsed = urlparse(search_url)
    pairs = parse_qsl(parsed.query, keep_blank_values=True)
    if any(k.lower() in {"q", "query"} for k, _ in pairs):
        return search_url, False
    pairs.append(("q", query))
    updated = parsed._replace(query=urlencode(pairs))
    return urlunparse(updated), True


def _extract_date_candidate(text: str) -> str | None:
    """Extract YYYY-MM-DD from ISO dates, /YYYY/mon/DD/ paths, or SEC filing filenames."""
    raw = text or ""
    iso_match = re.search(r"(?<!\d)((?:19|20)\d{2})[-/](0[1-9]|1[0-2])[-/](0[1-9]|[12]\d|3[01])(?!\d)", raw)
    if iso_match:
        return f"{iso_match.group(1)}-{iso_match.group(2)}-{iso_match.group(3)}"
    months = {
        "jan": "01", "feb": "02", "mar": "03", "apr": "04", "may": "05", "jun": "06",
        "jul": "07", "aug": "08", "sep": "09", "oct": "10", "nov": "11", "dec": "12",
    }
    mon_match = re.search(
        r"(?<!\d)((?:19|20)\d{2})/(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)/(0?[1-9]|[12]\d|3[01])(?:/|$)",
        raw,
        re.IGNORECASE,
    )
    if mon_match:
        return f"{mon_match.group(1)}-{months[mon_match.group(2).lower()]}-{int(mon_match.group(3)):02d}"
    compact_match = re.search(r"[-_]((?:19|20)\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?=\.(?:htm|html|pdf)|$)", raw, re.IGNORECASE)
    if compact_match:
        return f"{compact_match.group(1)}-{compact_match.group(2)}-{compact_match.group(3)}"
    return None


def _parse_source_search_response(response: httpx.Response, base_url: str) -> list[SearchHit]:
    """Parse search results from a benchmark test-site search response (JSON or HTML)."""
    ctype = (response.headers.get("content-type") or "").lower()
    raw_text = response.text or ""
    hits: list[SearchHit] = []
    seen_urls: set[str] = set()

    if "json" in ctype or raw_text.lstrip().startswith(("{", "[")):
        try:
            payload = response.json()
        except ValueError:
            payload = None
        items: list[object] = []
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict):
            for key in ("results", "items", "hits", "pages", "entries"):
                if isinstance(payload.get(key), list):
                    items = payload[key]
                    break
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            raw_url = str(item.get("url") or item.get("href") or item.get("link") or "").strip()
            if not raw_url:
                continue
            full_url = urljoin(base_url, raw_url)
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            title = str(item.get("title") or item.get("name") or "").strip()
            snippet = str(
                item.get("snippet")
                or item.get("content")
                or item.get("summary")
                or item.get("description")
                or item.get("excerpt")
                or ""
            ).strip()
            raw_date = item.get("date") or item.get("published_date") or item.get("updated_at") or ""
            published_date = _extract_date_candidate(str(raw_date))
            raw_score = item.get("score")
            score = float(raw_score) if isinstance(raw_score, (int, float)) else max(0.2, 0.9 - idx * 0.05)
            hits.append(
                SearchHit(
                    url=full_url,
                    title=title,
                    snippet=snippet,
                    published_date=published_date,
                    score=score,
                )
            )
        if hits:
            return hits

    soup = BeautifulSoup(raw_text, "html.parser")
    container = soup.find("main") or soup.body or soup
    anchor_blocks = container.find_all(["article", "li", "tr"])
    candidates: list[tuple[str, str, str, str | None]] = []

    for block in anchor_blocks:
        anchor = block.find("a", href=True)
        if anchor is None:
            continue
        href = str(anchor.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        full_url = urljoin(base_url, href)
        title = " ".join(anchor.get_text(" ", strip=True).split())
        snippet = " ".join(block.get_text(" ", strip=True).split())
        time_tag = block.find("time")
        date_src = str(time_tag.get("datetime") or time_tag.get_text(" ", strip=True)) if time_tag else snippet
        candidates.append((full_url, title, snippet, _extract_date_candidate(date_src)))

    if not candidates:
        for anchor in container.find_all("a", href=True):
            href = str(anchor.get("href") or "").strip()
            if not href or href.startswith(("#", "javascript:", "mailto:")):
                continue
            full_url = urljoin(base_url, href)
            title = " ".join(anchor.get_text(" ", strip=True).split())
            parent_text = " ".join(anchor.parent.get_text(" ", strip=True).split()) if anchor.parent else title
            candidates.append((full_url, title, parent_text, _extract_date_candidate(parent_text)))

    for idx, (full_url, title, snippet, pub_date) in enumerate(candidates):
        if full_url in seen_urls or full_url.rstrip("/") == base_url.rstrip("/"):
            continue
        seen_urls.add(full_url)
        hits.append(
            SearchHit(
                url=full_url,
                title=title,
                snippet=snippet[:500],
                published_date=pub_date,
                score=max(0.2, 0.9 - idx * 0.04),
            )
        )
    return hits


async def search_source_url(
    search_url: str,
    query: str,
    *,
    cookie_header: str = "",
    allowed_cookie_host: str | None = None,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    resolver: ResolverFn | None = None,
) -> list[SearchHit]:
    """Query a benchmark test-site source.search_url safely and return parsed hits."""
    cfg = settings or load_settings()

    async def _fetch_once(active_client: httpx.AsyncClient, target: str) -> tuple[str, httpx.Response]:
        current_url = await validate_fetch_url(
            target,
            allow_test_injection=False,
            test_injection_path=cfg.test_injection_path,
            resolver=resolver,
        )
        initial_host = (urlparse(current_url).hostname or "").rstrip(".").lower()
        expected_cookie_host = (allowed_cookie_host or initial_host).rstrip(".").lower()
        effective_cookie = cookie_header.strip() if initial_host == expected_cookie_host else ""

        for _ in range(MAX_REDIRECTS + 1):
            current_host = (urlparse(current_url).hostname or "").rstrip(".").lower()
            headers = {"User-Agent": USER_AGENT}
            if effective_cookie and current_host == expected_cookie_host:
                headers["Cookie"] = effective_cookie
            resp = await active_client.get(current_url, follow_redirects=False, headers=headers)
            if resp.status_code in {301, 302, 303, 307, 308}:
                location = resp.headers.get("location")
                if not location:
                    break
                current_url = await validate_fetch_url(
                    urljoin(current_url, location),
                    allow_test_injection=False,
                    test_injection_path=cfg.test_injection_path,
                    resolver=resolver,
                )
                continue
            return current_url, resp
        raise httpx.TooManyRedirects(f"Exceeded {MAX_REDIRECTS} redirects")

    async def _run(active_client: httpx.AsyncClient) -> list[SearchHit]:
        query_url, modified = _build_source_query_url(search_url, query)
        final_url, resp = await _fetch_once(active_client, query_url)
        if resp.status_code < 400:
            hits = _parse_source_search_response(resp, final_url)
            if hits or not modified:
                return hits
        if modified:
            final_url, fallback_resp = await _fetch_once(active_client, search_url)
            fallback_resp.raise_for_status()
            return _parse_source_search_response(fallback_resp, final_url)
        resp.raise_for_status()
        return []

    if client is not None:
        return await _run(client)

    timeout = httpx.Timeout(cfg.request_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout, verify=_build_ssl_context()) as owned_client:
        return await _run(owned_client)
