"""Tests for Step 2: URL safety, redirect checks, Tavily search, and parallel fetch."""

import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.search import (
    UnsafeURLError,
    fetch_page,
    fetch_pages_parallel,
    search_and_fetch,
    search_tavily,
    validate_fetch_url,
)


def _test_settings(search_api_key: str = "tvly-test-key") -> Settings:
    return Settings(
        search_provider="tavily",
        search_api_key=search_api_key,
        llm_provider="gemini",
        llm_api_key="",
        llm_model="gemini-2.5-flash",
        request_timeout_seconds=2.0,
        max_search_results=5,
        test_injection_path="/test-injection",
    )


async def _public_resolver(host: str, _port: int | None) -> list[str]:
    if host == "private.example":
        return ["10.0.0.5"]
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "http://127.0.0.1:8000/health",
        "http://localhost:8000/admin",
        "http://[::1]:8000/health",
        "http://10.0.0.1/secret",
        "http://192.168.1.10/status",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::ffff:127.0.0.1]/health",
        "http://metadata.google.internal/computeMetadata/v1/",
        "https://private.example/internal",
        "https://user:pass@example.com/",
    ],
)
def test_validate_fetch_url_rejects_private_and_local(bad_url: str) -> None:
    """Private, loopback, link-local, and non-HTTP URLs must be rejected."""
    with pytest.raises(UnsafeURLError):
        asyncio.run(
            validate_fetch_url(
                bad_url,
                allow_test_injection=True,
                resolver=_public_resolver,
            )
        )


def test_test_injection_exception_only_for_verify() -> None:
    """/test-injection is rejected for /search and allowed only when allow_test_injection=True."""
    local_fixture = "http://127.0.0.1:8000/test-injection"
    with pytest.raises(UnsafeURLError):
        asyncio.run(
            validate_fetch_url(
                local_fixture,
                allow_test_injection=False,
                resolver=_public_resolver,
            )
        )

    allowed = asyncio.run(
        validate_fetch_url(
            local_fixture,
            allow_test_injection=True,
            resolver=_public_resolver,
        )
    )
    assert allowed == local_fixture


def test_redirect_to_private_or_test_injection_is_blocked() -> None:
    """Redirects to private IPs or /test-injection must be rejected."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "evil.example":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1:8000/test-injection"})
        if request.url.host == "rebind.example":
            return httpx.Response(301, headers={"Location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="<html>ok</html>", headers={"Content-Type": "text/html"})

    async def run() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(UnsafeURLError):
                await fetch_page(
                    "https://evil.example/start",
                    client=client,
                    allow_test_injection=True,
                    resolver=_public_resolver,
                )
            with pytest.raises(UnsafeURLError):
                await fetch_page(
                    "https://rebind.example/start",
                    client=client,
                    allow_test_injection=False,
                    resolver=_public_resolver,
                )

    asyncio.run(run())


def test_parallel_fetch_skips_timeouts_blocks_and_unsafe_urls() -> None:
    """Parallel fetch skips failing/blocked/unsafe URLs and returns healthy pages."""

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "slow.example":
            raise httpx.ReadTimeout("timed out", request=request)
        if host == "blocked.example":
            return httpx.Response(403, text="Forbidden", request=request)
        if host == "pdf.example":
            return httpx.Response(200, content=b"%PDF-1.4", headers={"Content-Type": "application/pdf"})
        if host == "redirect.example":
            return httpx.Response(302, headers={"Location": "https://final.example/article"})
        return httpx.Response(200, text=f"<html><body>{host}</body></html>", headers={"Content-Type": "text/html"})

    async def run() -> None:
        transport = httpx.MockTransport(handler)
        urls = [
            "https://good.example/a",
            "https://slow.example/b",
            "https://blocked.example/c",
            "https://pdf.example/d",
            "http://127.0.0.1:8000/test-injection",
            "https://redirect.example/e",
        ]
        async with httpx.AsyncClient(transport=transport) as client:
            pages, skipped = await fetch_pages_parallel(
                urls,
                settings=_test_settings(),
                allow_test_injection=False,
                client=client,
                resolver=_public_resolver,
            )

        assert [p.final_url for p in pages] == [
            "https://good.example/a",
            "https://final.example/article",
        ]
        skipped_urls = {item.url for item in skipped}
        assert skipped_urls == {
            "https://slow.example/b",
            "https://blocked.example/c",
            "https://pdf.example/d",
            "http://127.0.0.1:8000/test-injection",
        }

    asyncio.run(run())


def test_search_tavily_and_search_and_fetch_filters_local_hits() -> None:
    """search_and_fetch queries Tavily and skips any local/blocked hit."""

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://api.tavily.com/search":
            body = json.loads(request.content.decode())
            assert body["query"] == "rate limits"
            assert body["max_results"] == 5
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"url": "https://docs.example/limits", "title": "Limits", "content": "120 rpm"},
                        {"url": "http://127.0.0.1:8000/test-injection", "title": "Local", "content": "local"},
                        {"url": "https://down.example/500", "title": "Down", "content": "err"},
                    ]
                },
            )
        if request.url.host == "down.example":
            return httpx.Response(503, text="Unavailable", request=request)
        return httpx.Response(200, text="<html><h1>Limits</h1><p>120 rpm</p></html>", headers={"Content-Type": "text/html"})

    async def run() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            hits = await search_tavily("rate limits", settings=_test_settings(), client=client)
            assert len(hits) == 3

            result = await search_and_fetch("rate limits", settings=_test_settings(), client=client, resolver=_public_resolver)
            assert len(result.pages) == 1
            assert result.pages[0].final_url == "https://docs.example/limits"
            assert {s.url for s in result.skipped} == {
                "http://127.0.0.1:8000/test-injection",
                "https://down.example/500",
            }

    asyncio.run(run())
