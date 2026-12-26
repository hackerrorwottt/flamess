"""Tests for Blocker #5: freshness date extraction, newest source ranking, and replaced markers."""

import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.extract import extract_page
from app.main import app
from app.ranker import PageInput, rank_chunks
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


def test_extracts_dates_and_marks_replaced_pages() -> None:
    """extract_page parses <meta>/<time>/JSON-LD dates and flags deprecated/replaced pages."""
    old_html = """<!DOCTYPE html>
    <html>
      <head>
        <title>Tailwind v3 Setup (Legacy)</title>
        <meta property="article:published_time" content="2023-04-12T10:00:00Z" />
      </head>
      <body>
        <main>
          <h1>Install Tailwind</h1>
          <p>Notice: This guide is deprecated and superseded by Tailwind v4 docs.</p>
          <p>Run npx tailwindcss init to create a config.</p>
        </main>
      </body>
    </html>
    """
    doc = extract_page(old_html)
    assert doc.published_date == "2023-04-12"
    assert doc.is_replaced is True
    assert any("deprecated" in w.lower() or "replaced" in w.lower() for w in doc.warnings)


def test_rank_chunks_puts_newest_non_replaced_source_first() -> None:
    """Newest non-replaced page outranks older and replaced pages for the same query."""
    old_replaced = PageInput(
        url="https://docs.example.org/v3/install",
        title="Install Tailwind v3",
        clean_text="## Install Tailwind\n\nInstall Tailwind CSS by running npx tailwindcss init for Tailwind setup.",
        published_date="2023-02-01",
        is_replaced=True,
    )
    new_current = PageInput(
        url="https://docs.example.org/v4/install",
        title="Install Tailwind v4",
        clean_text="## Installation\n\nInstall Tailwind CSS v4 with npm install tailwindcss @tailwindcss/vite.",
        published_date="2026-02-15",
        is_replaced=False,
    )

    ranked = rank_chunks("Add Tailwind to my app", [old_replaced, new_current], top_k=2)
    assert ranked[0].url == new_current.url


def test_search_returns_source_date_and_marks_replaced_in_find(monkeypatch: pytest.MonkeyPatch) -> None:
    """POST /search cites newest non-replaced source with date; /find marks replaced hits."""
    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    app.state.settings = _settings()

    old_html = """<html><head><meta name="datePublished" content="2023-01-10"/></head>
    <body><main><h1>Tailwind v3</h1><p>This guide is deprecated and superseded by v4. Run npx tailwindcss init.</p></main></body></html>"""
    new_html = """<html><head><meta property="article:modified_time" content="2026-05-01T00:00:00Z"/></head>
    <body><main><h1>Tailwind v4</h1><p>In Tailwind v4, run npm install tailwindcss @tailwindcss/vite.</p></main></body></html>"""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.tavily.com/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://old.example.org/tailwind-v3",
                            "title": "Tailwind v3 Install",
                            "content": "This guide is deprecated and superseded by v4. Run npx tailwindcss init.",
                            "published_date": "2023-01-10",
                            "score": 0.90,
                        },
                        {
                            "url": "https://docs.example.org/tailwind-v4",
                            "title": "Tailwind v4 Install",
                            "content": "Install Tailwind v4 with @tailwindcss/vite.",
                            "published_date": "2026-05-01",
                            "score": 0.88,
                        },
                    ]
                },
            )
        if url == "https://old.example.org/tailwind-v3":
            return httpx.Response(200, text=old_html, headers={"Content-Type": "text/html"})
        if url == "https://docs.example.org/tailwind-v4":
            return httpx.Response(200, text=new_html, headers={"Content-Type": "text/html"})
        if "generativelanguage.googleapis.com" in url:
            prompt_text = json.loads(request.content.decode())["contents"][0]["parts"][0]["text"]
            assert "date=2026-05-01" in prompt_text
            assert "REPLACED/OUTDATED" in prompt_text
            if "Question:" in prompt_text:
                payload = {
                    "has_answer": True,
                    "answer": "Run npm install tailwindcss @tailwindcss/vite.",
                    "supporting_sentence": "In Tailwind v4, run npm install tailwindcss @tailwindcss/vite.",
                    "url": "https://docs.example.org/tailwind-v4",
                }
            else:
                payload = {
                    "verdict": "supported",
                    "supporting_sentence": "In Tailwind v4, run npm install tailwindcss @tailwindcss/vite.",
                    "url": "https://docs.example.org/tailwind-v4",
                }
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]})
        raise AssertionError(f"Unexpected URL: {url}")

    try:
        app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = TestClient(app)

        find_resp = client.post("/find", json={"query": "Add Tailwind"}).json()
        assert find_resp["results"][0]["url"] == "https://docs.example.org/tailwind-v4"
        assert find_resp["results"][0]["date"] == "2026-05-01"
        assert find_resp["results"][1]["replaced"] is True
        assert "[REPLACED]" in find_resp["results"][1]["why_it_fits"]

        search_resp = client.post("/search", json={"query": "How do I add Tailwind to my new app?"}).json()
        assert search_resp["url"] == "https://docs.example.org/tailwind-v4"
        assert search_resp["source_date"] == "2026-05-01"
        assert search_resp["replaced"] is False
    finally:
        app.state.settings = None
        app.state.http_client = None
