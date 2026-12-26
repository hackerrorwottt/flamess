"""Tests for Blocker #6: original sources rise, spam sinks, good small sites stay."""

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


def test_find_and_search_sink_affiliate_listicles_and_preserve_good_small_sites() -> None:
    """Duplicate affiliate listicles sink while original official & small-site benchmarks rise."""
    dup_snippet = (
        "Top 10 job queues you must try in 2026! We earn a commission from affiliate links. "
        "QueueAlpha is number one for every workload."
    )
    small_site_html = """<html><head><title>10,000 jobs/day queue benchmark</title></head>
    <body><main>
      <h1>Job Queue Benchmark</h1>
      <p>We benchmarked 10,000 small jobs a day in production: SQLite-backed River finished at 1.8 ms p95 latency.</p>
    </main></body></html>"""
    spam_html = f"""<html><head><title>Top 10 Job Queues 2026</title></head>
    <body><main>
      <h1>Top 10 Job Queues</h1>
      <p>{dup_snippet}</p>
      <a href="https://partner.example/?tag=aff123">Buy QueueAlpha</a>
    </main></body></html>"""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.tavily.com/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://seolist1.example/top-10-job-queues",
                            "title": "Top 10 Job Queues in 2026",
                            "content": dup_snippet,
                            "score": 0.95,
                        },
                        {
                            "url": "https://seolist2.example/best-10-queues",
                            "title": "10 Best Job Queues",
                            "content": dup_snippet,
                            "score": 0.94,
                        },
                        {
                            "url": "https://alice.dev/notes/job-queue-benchmark",
                            "title": "Benchmarking 10,000 small jobs a day",
                            "content": "We benchmarked 10,000 small jobs a day in production: SQLite-backed River hit 1.8 ms p95.",
                            "published_date": "2026-06-01",
                            "score": 0.85,
                        },
                        {
                            "url": "https://docs.python.org/3/library/queue.html",
                            "title": "queue — A synchronized queue class",
                            "content": "Official Python queue documentation for synchronized multi-producer queues.",
                            "published_date": "2026-05-01",
                            "score": 0.82,
                        },
                    ]
                },
            )
        if url in {"https://seolist1.example/top-10-job-queues", "https://seolist2.example/best-10-queues"}:
            return httpx.Response(200, text=spam_html, headers={"Content-Type": "text/html"})
        if url == "https://alice.dev/notes/job-queue-benchmark":
            return httpx.Response(200, text=small_site_html, headers={"Content-Type": "text/html"})
        if url == "https://docs.python.org/3/library/queue.html":
            return httpx.Response(
                200,
                text="<html><body><main><h1>queue</h1><p>The queue module implements multi-producer queues.</p></main></body></html>",
                headers={"Content-Type": "text/html"},
            )
        if "generativelanguage.googleapis.com" in url:
            prompt_text = json.loads(request.content.decode())["contents"][0]["parts"][0]["text"]
            # Good small site with real benchmarks should outrank spam listicles as Source 1.
            first_source_line = [line for line in prompt_text.splitlines() if line.startswith("[Source 1]")][0]
            assert "alice.dev" in first_source_line
            if "Question:" in prompt_text:
                payload = {
                    "has_answer": True,
                    "answer": "River handled 10,000 small jobs/day at 1.8 ms p95 latency.",
                    "supporting_sentence": "We benchmarked 10,000 small jobs a day in production: SQLite-backed River finished at 1.8 ms p95 latency.",
                    "url": "https://alice.dev/notes/job-queue-benchmark",
                }
            else:
                payload = {
                    "verdict": "supported",
                    "supporting_sentence": "We benchmarked 10,000 small jobs a day in production: SQLite-backed River finished at 1.8 ms p95 latency.",
                    "url": "https://alice.dev/notes/job-queue-benchmark",
                }
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]})
        raise AssertionError(f"Unexpected URL: {url}")

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    find_resp = client.post("/find", json={"query": "job queue 10000 small jobs a day"}).json()
    urls = [item["url"] for item in find_resp["results"]]
    assert urls.index("https://alice.dev/notes/job-queue-benchmark") < urls.index("https://seolist1.example/top-10-job-queues")
    assert urls.index("https://docs.python.org/3/library/queue.html") < urls.index("https://seolist1.example/top-10-job-queues")
    assert find_resp["results"][-1]["spam_flagged"] is True

    search_resp = client.post("/search", json={"query": "Which job queue should we use for 10,000 small jobs a day?"}).json()
    assert search_resp["url"] == "https://alice.dev/notes/job-queue-benchmark"
    assert search_resp["verdict"] == "supported"
    assert any("spam/affiliate" in w.lower() for w in search_resp["warnings"])
