"""Tests for primary legal supplement, case mismatch penalty, SEC accession year, spam guard, and Exhibit 13 links."""

import asyncio

from fastapi.testclient import TestClient
import httpx
import pytest

from app.cache import clear_all_caches
from app.config import Settings
from app.extract import extract_page
from app.main import app
from app.ranker import is_official_docs_url, is_wrapper_or_meta_url
import app.search as search_mod
from app.spam import assess_source_quality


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


def test_blocked_legal_and_empty_spa_hosts_are_not_official() -> None:
    for blocked in (
        "https://caselaw.findlaw.com/court/us-supreme-court/347/483.html",
        "https://www.oyez.org/cases/1940-1955/347us483",
        "https://openjurist.org/347/us/483",
        "https://www.courtlistener.com/opinion/105221/brown-v-board-of-education/",
        "https://www12.statcan.gc.ca/census-recensement/2021/dp-pd/prof/index.cfm?Lang=E",
        "https://supremecourtcasebriefs.com/brown-v-board-of-education347-u-s-4831954",
    ):
        assert is_official_docs_url(blocked) is False, blocked
        assert is_wrapper_or_meta_url(blocked) is True, blocked

    for ok in (
        "https://www.law.cornell.edu/supremecourt/text/347/483",
        "https://en.wikisource.org/wiki/Brown_v._Board_of_Education",
    ):
        assert is_official_docs_url(ok) is True, ok
        assert is_wrapper_or_meta_url(ok) is False, ok
    assert is_wrapper_or_meta_url("https://www150.statcan.gc.ca/n1/daily-quotidien/220209/dq220209a-eng.htm") is True


def test_search_primary_legal_resolves_cornell_and_wikisource() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://www.law.cornell.edu/supremecourt/text/347/483":
            return httpx.Response(
                200,
                text='<html><body><h1>Cases for 347 U.S. 483</h1><a href="/supremecourt/text/347/483/USSC_PRO_347_483_1">Brown</a></body></html>',
            )
        if "en.wikisource.org/w/api.php" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "search": [
                            {"title": "Brown v. Board of Education", "snippet": "Brown v. Board of Education may refer to:"},
                            {"title": "Brown v. Board of Education of Topeka (347 U.S. 483)", "snippet": "Separate educational facilities..."},
                            {"title": "Brown v. Board of Education/Concurrence", "snippet": "Concurring..."},
                        ]
                    }
                },
            )
        return httpx.Response(404)

    async def run() -> list[search_mod.SearchHit]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await search_mod.search_primary_legal(
                "Brown v. Board of Education 347 U.S. 483 separate educational facilities",
                client=client,
            )

    hits = asyncio.run(run())
    urls = [h.url for h in hits]
    assert "https://www.law.cornell.edu/supremecourt/text/347/483/USSC_PRO_347_483_1" in urls
    assert "https://en.wikisource.org/wiki/Brown_v._Board_of_Education_of_Topeka_%28347_U.S._483%29" in urls
    assert "https://en.wikisource.org/wiki/Brown_v._Board_of_Education" not in urls
    assert all("/Concurrence" not in u for u in urls)


def test_case_mismatch_penalty_and_sec_accession_year(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_all_caches()

    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    app.state.settings = _settings()

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        if "Brown v. Board" in body:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://www.supremecourt.gov/opinions/22pdf/600us1r53_4g15.pdf",
                            "title": "Students for Fair Admissions, Inc. v. President and Fellows of Harvard College",
                            "content": "Citing Brown v. Board of Education.",
                            "score": 0.92,
                        },
                        {
                            "url": "https://en.wikisource.org/wiki/Brown_v._Board_of_Education",
                            "title": "Brown v. Board of Education - Wikisource",
                            "content": "Separate educational facilities are inherently unequal.",
                            "score": 0.78,
                        },
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://www.sec.gov/Archives/edgar/data/51143/000104746919000712/a2237254zex-13.htm",
                        "title": "EX-13",
                        "content": "Consolidated Statement of Financial Position deferred taxes.",
                        "score": 0.90,
                    },
                    {
                        "url": "https://www.sec.gov/Archives/edgar/data/51143/000005114324000012/ibm-20231231.htm",
                        "title": "IBM Form 10-K",
                        "content": "Form 10-K for fiscal year ended December 31, 2023.",
                        "score": 0.85,
                    },
                ]
            },
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            app.state.http_client = mock_client
            with TestClient(app) as client:
                r1 = client.post(
                    "/find",
                    json={"contract": "agent-search/1", "query": "Brown v. Board of Education separate educational facilities"},
                )
                assert r1.status_code == 200
                assert r1.json()["results"][0]["url"] == "https://en.wikisource.org/wiki/Brown_v._Board_of_Education"

                r2 = client.post(
                    "/find",
                    json={"contract": "agent-search/1", "query": "IBM 2023 Form 10-K deferred taxes"},
                )
                assert r2.status_code == 200
                assert r2.json()["results"][0]["url"].endswith("/ibm-20231231.htm")

    asyncio.run(run())
    app.state.http_client = None


def test_listicle_cannot_be_rescued_by_we_tested_and_exhibit_13_keeps_link() -> None:
    q = assess_source_quality(
        url="https://example.org/best-queues",
        title="Top 10 job queues reviewed",
        text="We tested 10 queues. We may earn a commission from affiliate links.",
        raw_html="<pre>queue.push()</pre>",
    )
    assert q.is_spam is True
    assert q.is_original is False

    filler_rows = "".join(f"<tr><td>{i}</td><td>Filler exhibit {i}</td></tr>" for i in range(65))
    html = (
        "<html><body><main><table><tr><th>No.</th><th>Description</th></tr>"
        f"{filler_rows}"
        "<tr><td>13</td><td><a href='ibm-20231231_d2.htm'>Exhibit 13 Annual Report</a></td></tr>"
        "</table></main></body></html>"
    )
    doc = extract_page(
        html,
        base_url="https://www.sec.gov/Archives/edgar/data/51143/000005114324000012/ibm-20231231.htm",
    )
    assert "https://www.sec.gov/Archives/edgar/data/51143/000005114324000012/ibm-20231231_d2.htm" in doc.clean_text


def test_release_wiki_skip_linkedin_double_slash_and_percent_dedup(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ranker import normalize_canonical_url

    assert is_wrapper_or_meta_url("https://www.linkedin.com/pulse/python-3147-released") is True
    assert normalize_canonical_url("http://sqlite.org//oldnews.html#top") == "https://sqlite.org/oldnews.html"
    assert asyncio.run(search_mod.search_wikipedia("Python newest stable release date", max_results=3)) == []
    assert asyncio.run(search_mod.search_wikipedia("Ruby latest minor release", max_results=3)) == []

    clear_all_caches()

    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    app.state.settings = _settings()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://en.wikipedia.org/wiki/Django_(web_framework)",
                        "title": "Django (web framework) - Wikipedia",
                        "content": "Django framework releases.",
                        "score": 0.90,
                    },
                    {
                        "url": "https://en.wikipedia.org/wiki/Django_%28web_framework%29",
                        "title": "Django (web framework) - Wikipedia",
                        "content": "Django framework releases.",
                        "score": 0.88,
                    },
                    {
                        "url": "https://en.wikipedia.org/wiki/1923",
                        "title": "1923 - Wikipedia",
                        "content": "Unrelated year mentioning Eiffel.",
                        "score": 0.55,
                    },
                    {
                        "url": "https://sqlite.org//oldnews.html",
                        "title": "SQLite Older News",
                        "content": "Older SQLite release archive.",
                        "published_date": "2015-10-14",
                        "score": 0.85,
                    },
                    {
                        "url": "https://sqlite.org/chronology.html",
                        "title": "History Of SQLite Releases",
                        "content": "Recent SQLite releases.",
                        "published_date": "2026-03-06",
                        "score": 0.80,
                    },
                ]
            },
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            app.state.http_client = mock_client
            with TestClient(app) as client:
                r = client.post(
                    "/find",
                    json={"contract": "agent-search/1", "query": "SQLite newest release chronology"},
                )
                assert r.status_code == 200
                urls = [it["url"] for it in r.json()["results"]]
                assert sum("Django_" in u for u in urls) == 1
                assert urls.index("https://sqlite.org/chronology.html") < urls.index("https://sqlite.org/oldnews.html")

    asyncio.run(run())
    app.state.http_client = None


def test_compact_agent_open_tables_and_blocked_error_hosts() -> None:
    from app.main import _compact_agent_open_content

    rows = "\n".join(f"| {i} | Country {i} | {30 - i} | {i} | {i} | {30 + i} |" for i in range(1, 35))
    raw = (
        "## Medal table\n"
        "| Rank | NOC | Gold | Silver | Bronze | Total |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        f"{rows}\n"
        "| 1 | United States | 37 | 24 | 32 | 93 |\n"
        "Summary paragraph unchanged."
    )
    compact = _compact_agent_open_content(raw)
    assert "|1|United States|37|24|32|93|" in compact
    assert "| --- |" not in compact
    assert "Summary paragraph unchanged." in compact
    assert len(compact) < len(raw)

    for bad in (
        "https://docs.pythonlang.cn/3/whatsnew/3.13.html",
        "https://filings.tools/sec/ibm",
        "https://dev.form10.querx.io/filing",
        "https://softotic.com/app",
    ):
        assert is_wrapper_or_meta_url(bad) is True, bad
