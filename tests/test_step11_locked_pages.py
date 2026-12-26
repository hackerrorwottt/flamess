"""Tests for Blocker #4: locked-page detection and site-scoped cookie handling."""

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


def test_locked_page_detected_plainly_and_unlocked_with_scoped_cookie() -> None:
    """Locked 200 shell is flagged locked=True; valid cookie unlocks without leaking to LLM."""
    secret_cookie = "session=valid-local-session"
    seen_gemini_prompts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "http://127.0.0.1:8000/test-locked":
            cookie_hdr = request.headers.get("cookie", "")
            if "session=valid-local-session" in cookie_hdr:
                return httpx.Response(
                    200,
                    text="<html><body><main><h1>Release Thread</h1><p>Alice replied: Ship the release after the rate-limit test passes.</p></main></body></html>",
                    headers={"Content-Type": "text/html"},
                )
            return httpx.Response(
                200,
                text="<html><body><main><h1>Private</h1><p>Sign in to continue.</p><form><input type='password' /></form></main></body></html>",
                headers={"Content-Type": "text/html"},
            )
        if "generativelanguage.googleapis.com" in url:
            prompt_text = json.loads(request.content.decode())["contents"][0]["parts"][0]["text"]
            seen_gemini_prompts.append(prompt_text)
            assert secret_cookie not in prompt_text
            assert "cookie" not in request.headers
            payload = {
                "verdict": "supported",
                "supporting_sentence": "Alice replied: Ship the release after the rate-limit test passes.",
                "url": "http://127.0.0.1:8000/test-locked",
            }
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]})
        raise AssertionError(f"Unexpected URL: {url}")

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    # 1. Without cookie -> clearly marked locked=True and never calls Gemini.
    locked_resp = client.post(
        "/verify",
        json={
            "claim": "Alice replied: Ship the release after the rate-limit test passes.",
            "url": "http://127.0.0.1:8000/test-locked",
        },
    )
    assert locked_resp.status_code == 200
    locked_data = locked_resp.json()
    assert locked_data["locked"] is True
    assert locked_data["verdict"] == "unsupported"
    assert locked_data["answer"] == ""
    assert any("login" in w.lower() for w in locked_data["warnings"])
    assert len(seen_gemini_prompts) == 0

    # 2. With cookie -> reads unlocked thread, verifies answer, never leaks cookie.
    unlocked_resp = client.post(
        "/verify",
        json={
            "claim": "Alice replied: Ship the release after the rate-limit test passes.",
            "url": "http://127.0.0.1:8000/test-locked",
            "cookie": secret_cookie,
        },
    )
    assert unlocked_resp.status_code == 200
    unlocked_data = unlocked_resp.json()
    assert unlocked_data["locked"] is False
    assert unlocked_data["verdict"] == "supported"
    assert secret_cookie not in json.dumps(unlocked_data)
    assert len(seen_gemini_prompts) == 1


def test_cookie_is_stripped_on_cross_domain_redirect_and_401_reports_locked() -> None:
    """Cookies must never be sent to a redirected domain; 401/403 returns locked error."""
    secret_cookie = "auth=super-secret-token"
    observed_headers: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        observed_headers.append((str(request.url), request.headers.get("cookie", "")))
        if request.url.host == "portal.example":
            return httpx.Response(302, headers={"Location": "https://other.example/landing"})
        if request.url.host == "other.example":
            return httpx.Response(401, text="Unauthorized")
        raise AssertionError(f"Unexpected URL: {request.url}")

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    resp = client.post(
        "/inspect",
        json={"url": "https://portal.example/thread", "cookie": secret_cookie},
    )
    assert resp.status_code == 423
    assert "locked" in resp.json()["detail"].lower()
    assert secret_cookie not in resp.text

    assert observed_headers[0] == ("https://portal.example/thread", secret_cookie)
    assert observed_headers[1] == ("https://other.example/landing", "")
