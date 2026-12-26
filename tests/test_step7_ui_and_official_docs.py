"""Tests for Step 2 (static/index.html UI) and Step 3 (official docs preference)."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.main import app
from app.ranker import PageInput, is_official_docs_url, rank_chunks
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


def test_root_serves_plain_html_demo_with_safe_rendering() -> None:
    """GET / serves static/index.html with dark UI controls and plain-text rendering."""
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    html = resp.text

    assert "Evidence Search" in html
    assert "Test True Claim (120)" in html
    assert "Test False Claim (1200)" in html
    assert "Full-Page Tokens" in html
    assert "Tokens Saved" in html
    assert "innerHTML" not in html
    assert "textContent" in html
    assert Path("static/index.html").is_file()


def test_rank_chunks_prefers_official_docs_only_when_matching() -> None:
    """Official docs win over blogs when both match, but unrelated docs stay below matches."""
    assert is_official_docs_url("https://docs.python.org/3/library/asyncio.html")
    assert is_official_docs_url("https://example.com/docs/rate-limits")
    assert not is_official_docs_url("https://random-blog.example/post")

    blog_page = PageInput(
        url="https://random-blog.example/postgres-port",
        title="Postgres Tips",
        clean_text="## Port\n\nPostgreSQL uses port 5432 by default.",
    )
    official_page = PageInput(
        url="https://www.postgresql.org/docs/current/runtime-config-connection.html",
        title="PostgreSQL Documentation",
        clean_text="## Connection Settings\n\nThe default port is 5432.",
    )
    unrelated_official = PageInput(
        url="https://docs.python.org/3/library/json.html",
        title="json module",
        clean_text="## Encoders\n\nJSON encoding and decoding utilities.",
    )

    ranked = rank_chunks("PostgreSQL default port", [blog_page, official_page, unrelated_official], top_k=3)
    assert ranked[0].url == official_page.url
    assert ranked[-1].url == unrelated_official.url


def test_search_prefers_official_docs_when_both_support_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """POST /search cites official documentation when both blog and official docs support it."""
    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    app.state.settings = _settings()

    blog_html = "<html><body><main><h1>Blog</h1><p>The default PostgreSQL port is 5432.</p></main></body></html>"
    docs_html = "<html><body><main><h1>Runtime Config</h1><p>By default PostgreSQL listens on port 5432.</p></main></body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.tavily.com/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"url": "https://random-blog.example/pg", "title": "PG Blog", "content": "5432"},
                        {"url": "https://www.postgresql.org/docs/current/config.html", "title": "PG Docs", "content": "5432"},
                    ]
                },
            )
        if url == "https://random-blog.example/pg":
            return httpx.Response(200, text=blog_html, headers={"Content-Type": "text/html"})
        if url == "https://www.postgresql.org/docs/current/config.html":
            return httpx.Response(200, text=docs_html, headers={"Content-Type": "text/html"})
        if "generativelanguage.googleapis.com" in url:
            prompt_text = json.loads(request.content.decode())["contents"][0]["parts"][0]["text"]
            assert "(official docs)" in prompt_text
            if "Question:" in prompt_text:
                payload = {
                    "has_answer": True,
                    "answer": "5432",
                    "supporting_sentence": "By default PostgreSQL listens on port 5432.",
                    "url": "https://www.postgresql.org/docs/current/config.html",
                }
            else:
                payload = {
                    "verdict": "supported",
                    "supporting_sentence": "By default PostgreSQL listens on port 5432.",
                    "url": "https://www.postgresql.org/docs/current/config.html",
                }
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]})
        raise AssertionError(f"Unexpected URL: {url}")

    try:
        app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = TestClient(app)
        resp = client.post("/search", json={"query": "What is the default PostgreSQL port?"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["verdict"] == "supported"
        assert data["url"] == "https://www.postgresql.org/docs/current/config.html"
    finally:
        app.state.settings = None
        app.state.http_client = None
