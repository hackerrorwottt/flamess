"""Tests for Blocker #8: 3x+ lookup speedup cache and /watch change reporting."""

import time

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


def test_cached_lookup_is_more_than_3x_faster() -> None:
    """Repeated /inspect or /open lookups hit TTL cache and achieve >=3x speedup."""
    fetch_calls = 0
    html = "<html><body><main><h1>Status</h1><p>All packages are at v2.1.0.</p></main></body></html>"

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal fetch_calls
        fetch_calls += 1
        time.sleep(0.06)
        return httpx.Response(200, text=html, headers={"Content-Type": "text/html"})

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    t0 = time.perf_counter()
    first = client.post("/inspect", json={"url": "https://packages.example.org/status", "query": "packages"})
    cold_ms = (time.perf_counter() - t0) * 1000
    assert first.status_code == 200
    assert first.json()["cached"] is False

    t1 = time.perf_counter()
    second = client.post("/open", json={"url": "https://packages.example.org/status", "slice_id": "slice-1"})
    warm_ms = (time.perf_counter() - t1) * 1000
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert fetch_calls == 1
    assert cold_ms >= warm_ms * 3.0


def test_watch_reports_baseline_unchanged_and_exact_section_diffs() -> None:
    """POST /watch reports baseline_recorded, unchanged, and added/removed/modified sections."""
    version = 1

    def handler(_request: httpx.Request) -> httpx.Response:
        if version == 1:
            html = """<html><body><main>
              <h1>Packages</h1>
              <p>fastapi is 0.168.5</p>
              <h2>Legacy</h2>
              <p>Deprecated helper note.</p>
            </main></body></html>"""
        elif version == 2:
            html = """<html><body><main>
              <h1>Packages</h1>
              <p>fastapi is 0.168.5</p>
              <h2>Legacy</h2>
              <p>Deprecated helper note.</p>
            </main></body></html>"""
        else:
            html = """<html><body><main>
              <h1>Packages</h1>
              <p>fastapi is 0.169.0</p>
              <h2>Security Patch</h2>
              <p>CVE-2026-100 fixed.</p>
            </main></body></html>"""
        return httpx.Response(200, text=html, headers={"Content-Type": "text/html"})

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    blocked = client.post("/watch", json={"url": "http://127.0.0.1:8000/test-injection"})
    assert blocked.status_code == 400

    r1 = client.post("/watch", json={"url": "https://packages.example.org/releases"}).json()
    assert r1["status"] == "baseline_recorded"
    assert r1["changed"] is False

    version = 2
    r2 = client.post("/watch", json={"url": "https://packages.example.org/releases"}).json()
    assert r2["status"] == "unchanged"
    assert r2["changed"] is False

    version = 3
    r3 = client.post("/watch", json={"url": "https://packages.example.org/releases"}).json()
    assert r3["status"] == "changed"
    assert r3["changed"] is True
    assert "## Security Patch" in r3["added"]
    assert "## Legacy" in r3["removed"]
    assert len(r3["modified"]) == 1
    assert r3["modified"][0]["heading"] == "# Packages"
    assert "0.168.5" in r3["modified"][0]["before_preview"]
    assert "0.169.0" in r3["modified"][0]["after_preview"]
