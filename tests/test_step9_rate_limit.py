"""Tests for Gemini 429 retry/backoff and UI rate-limit error handling."""

import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
import app.llm as llm_mod
from app.main import TEST_INJECTION_HTML, app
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
def _stub_env(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    monkeypatch.setattr(llm_mod.asyncio, "sleep", no_sleep)
    app.state.settings = _settings()
    yield
    app.state.settings = None
    app.state.http_client = None


def test_gemini_429_retries_with_backoff_and_succeeds() -> None:
    """Transient HTTP 429 from Gemini retries and succeeds when the next attempt returns 200."""
    gemini_calls = 0
    page_html = "<html><body><main><h1>SSH</h1><p>SSH uses TCP port 22 by default.</p></main></body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        url = str(request.url)
        if url == "https://api.tavily.com/search":
            return httpx.Response(
                200,
                json={"results": [{"url": "https://docs.example.org/ssh", "title": "SSH", "content": "port 22"}]},
            )
        if url == "https://docs.example.org/ssh":
            return httpx.Response(200, text=page_html, headers={"Content-Type": "text/html"})
        if "generativelanguage.googleapis.com" in url:
            gemini_calls += 1
            if gemini_calls == 1:
                return httpx.Response(429, json={"error": {"message": "Too Many Requests"}}, headers={"Retry-After": "1"})
            prompt_text = json.loads(request.content.decode())["contents"][0]["parts"][0]["text"]
            if "Question:" in prompt_text:
                payload = {
                    "has_answer": True,
                    "answer": "22",
                    "supporting_sentence": "SSH uses TCP port 22 by default.",
                    "url": "https://docs.example.org/ssh",
                }
            else:
                payload = {
                    "verdict": "supported",
                    "supporting_sentence": "SSH uses TCP port 22 by default.",
                    "url": "https://docs.example.org/ssh",
                }
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]})
        raise AssertionError(f"Unexpected URL: {url}")

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)
    resp = client.post("/search", json={"query": "What is the default SSH port?"})

    assert resp.status_code == 200
    assert resp.json()["answer"] == "22"
    assert resp.json()["verdict"] == "supported"
    assert gemini_calls == 3


def test_persistent_gemini_429_returns_clear_rate_limit_error_and_ui_message() -> None:
    """When Gemini stays rate-limited across retries, API returns 429 and UI shows clear message."""
    gemini_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        url = str(request.url)
        if url == "http://127.0.0.1:8000/test-injection":
            return httpx.Response(200, text=TEST_INJECTION_HTML, headers={"Content-Type": "text/html"})
        if "generativelanguage.googleapis.com" in url:
            gemini_calls += 1
            return httpx.Response(429, json={"error": {"message": "Too Many Requests"}})
        raise AssertionError(f"Unexpected URL: {url}")

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    resp = client.post(
        "/verify",
        json={
            "claim": "Standard workspaces allow up to 120 requests per minute per API key.",
            "url": "http://127.0.0.1:8000/test-injection",
        },
    )
    assert resp.status_code == 429
    assert "rate limited, try again" in resp.json()["detail"].lower()
    assert gemini_calls == 3

    ui_html = client.get("/").text
    assert "Rate limited, try again." in ui_html
    assert "response.status === 429" in ui_html


def test_gemini_503_retries_with_backoff_and_succeeds() -> None:
    """Transient HTTP 503 from Gemini retries like 429 and succeeds when attempt returns 200."""
    gemini_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        url = str(request.url)
        if url == "http://127.0.0.1:8000/test-injection":
            return httpx.Response(200, text=TEST_INJECTION_HTML, headers={"Content-Type": "text/html"})
        if "generativelanguage.googleapis.com" in url:
            gemini_calls += 1
            if gemini_calls == 1:
                return httpx.Response(503, json={"error": {"message": "Service Unavailable"}})
            payload = {
                "verdict": "supported",
                "supporting_sentence": "Standard workspaces allow up to 120 requests per minute per API key.",
                "url": "http://127.0.0.1:8000/test-injection",
            }
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]})
        raise AssertionError(f"Unexpected URL: {url}")

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    resp = client.post(
        "/verify",
        json={
            "claim": "Standard workspaces allow up to 120 requests per minute per API key.",
            "url": "http://127.0.0.1:8000/test-injection",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["verdict"] == "supported"
    assert gemini_calls == 2
