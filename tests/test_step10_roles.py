"""Tests for Blocker #9: distinct, better top-3 lists across sales, security, and engineering."""

import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.main import app
import app.search as search_mod


def _settings() -> Settings:
    return Settings(
        search_provider="tavily",
        search_api_key="tvly-test",
        llm_provider="gemini",
        llm_api_key="gemini-test",
        llm_model="gemini-3.5-flash-lite",
        request_timeout_seconds=3.0,
        max_search_results=5,
        test_injection_path="/test-injection",
    )


@pytest.fixture(autouse=True)
def _stub_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    app.state.settings = _settings()
    yield
    app.state.settings = None
    app.state.http_client = None


def test_find_gives_three_distinct_role_specific_top3_lists() -> None:
    """One query across sales, security, and engineering returns three distinct top-3 lists."""
    shared_candidates = [
        {
            "url": "https://northwind.example/",
            "title": "Northwind Cloud Homepage",
            "content": "Northwind Cloud is a modern platform founded in 2020.",
            "published_date": "2023-01-10",
            "score": 0.90,
        },
        {
            "url": "https://northwind.example/pricing",
            "title": "Northwind Cloud Pricing Plans",
            "content": "Team plan costs $25 per seat per month; Enterprise billing quotes available.",
            "published_date": "2026-10-01",
            "score": 0.85,
        },
        {
            "url": "https://northwind.example/plans/enterprise",
            "title": "Northwind Enterprise Seat Licensing",
            "content": "Compare Free tier vs annual seat pricing and volume discounts.",
            "published_date": "2026-09-15",
            "score": 0.80,
        },
        {
            "url": "https://northwind.example/billing/faq",
            "title": "Northwind Billing and Per-User Cost FAQ",
            "content": "How per user pricing and seat upgrades work.",
            "published_date": "2026-08-01",
            "score": 0.78,
        },
        {
            "url": "https://northwind.example/security/advisories",
            "title": "Northwind Security Advisories and Breach History",
            "content": "2025 incident disclosure, CVE patches, and SOC 2 compliance audit.",
            "published_date": "2026-11-01",
            "score": 0.85,
        },
        {
            "url": "https://nvd.nist.gov/vuln/detail/CVE-2025-9999",
            "title": "CVE-2025-9999 Northwind Cloud Vulnerability",
            "content": "Security vulnerability advisory affecting token validation.",
            "published_date": "2025-12-01",
            "score": 0.82,
        },
        {
            "url": "https://northwind.example/trust",
            "title": "Northwind Trust Center — Encryption & ISO 27001",
            "content": "Security compliance reports, penetration tests, and encryption details.",
            "published_date": "2026-07-01",
            "score": 0.79,
        },
        {
            "url": "https://docs.northwind.example/api/rate-limits",
            "title": "Northwind API Rate Limits & Quotas",
            "content": "REST API allows 120 requests per minute per key; HTTP 429 webhook retry.",
            "published_date": "2026-11-20",
            "score": 0.86,
        },
        {
            "url": "https://developer.northwind.example/reference/sdk",
            "title": "Northwind SDK & Endpoint Reference",
            "content": "Developer documentation for Python SDK authentication and endpoints.",
            "published_date": "2026-10-12",
            "score": 0.81,
        },
        {
            "url": "https://docs.northwind.example/api/webhooks",
            "title": "Northwind Webhooks API Documentation",
            "content": "API endpoint payloads, latency targets, and HMAC authentication.",
            "published_date": "2026-09-22",
            "score": 0.77,
        },
    ]

    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.tavily.com/search"
        body = json.loads(request.content.decode())
        seen_queries.append(body["query"])
        assert body["max_results"] == 10
        return httpx.Response(200, json={"results": shared_candidates})

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    sales_urls = [
        item["url"]
        for item in client.post("/find", json={"query": "Northwind Cloud", "role": "sales"}).json()["results"]
    ]
    security_urls = [
        item["url"]
        for item in client.post("/find", json={"query": "Northwind Cloud", "role": "security"}).json()["results"]
    ]
    eng_urls = [
        item["url"]
        for item in client.post("/find", json={"query": "Northwind Cloud", "role": "engineering"}).json()["results"]
    ]

    assert len(sales_urls) == 3
    assert len(security_urls) == 3
    assert len(eng_urls) == 3
    assert set(sales_urls).isdisjoint(set(security_urls))
    assert set(sales_urls).isdisjoint(set(eng_urls))
    assert set(security_urls).isdisjoint(set(eng_urls))
    assert "https://northwind.example/pricing" in sales_urls
    assert "https://northwind.example/security/advisories" in security_urls
    assert "https://docs.northwind.example/api/rate-limits" in eng_urls
    assert len(seen_queries) == 3
