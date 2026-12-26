"""Tests for host/dir diversity, canonical HTTPS, legal citation boost, prerelease demotion, and balance sheet titles."""

from fastapi.testclient import TestClient
import httpx
import pytest

from app.cache import clear_all_caches
from app.config import Settings
from app.main import AGENT_INSPECT_MAX_SLICES, app
from app.ranker import is_official_docs_url, is_wrapper_or_meta_url, normalize_canonical_url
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
def _stub_dns_and_clear_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_all_caches()

    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    app.state.settings = _settings()
    yield
    clear_all_caches()
    app.state.settings = None
    app.state.http_client = None


def test_canonical_url_and_wrapper_detection() -> None:
    """Canonical HTTPS upgrades and fragment stripping work; SPA/metadata/social wrappers are flagged."""
    assert (
        normalize_canonical_url("http://en.wikipedia.org/wiki/Brooklyn_Bridge#History")
        == "https://en.wikipedia.org/wiki/Brooklyn_Bridge"
    )
    assert (
        normalize_canonical_url("http://www.law.cornell.edu/supct/html/historics/USSC_CR_0319_0624_ZO.html")
        == "https://www.law.cornell.edu/supct/html/historics/USSC_CR_0319_0624_ZO.html"
    )

    for bad_url in (
        "https://www.govinfo.gov/app/details/USREPORTS-384/USREPORTS-384-436/context",
        "https://en.wikipedia.org/api/rest_v1/page/summary/Eiffel_Tower",
        "https://github.com/user/repo/blob/main/.github/instructions/go.instructions.md",
        "https://www.law.cornell.edu/supct/html/historics/USSC_CR_0319_0624_ZS.html",
        "https://www.law.cornell.edu/wex/brown_v_board_of_education_(1954)",
        "https://www.instagram.com/reel/abc123",
    ):
        assert is_wrapper_or_meta_url(bad_url), bad_url
        assert not is_official_docs_url(bad_url), bad_url


def test_find_diversifies_hosts_demotes_prereleases_and_boosts_reporter_opinions() -> None:
    """Repeated hosts/archive dirs are capped at 2; stable releases beat previews; full opinions beat syllabi."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        if "SQLite" in body:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"url": "https://www.sqlite.org/releaselog/3_0_1.html", "title": "SQLite 3.0.1", "content": "patch", "score": 0.99},
                        {"url": "https://www.sqlite.org/releaselog/3_0_2.html", "title": "SQLite 3.0.2", "content": "patch", "score": 0.98},
                        {"url": "https://www.sqlite.org/releaselog/3_0_3.html", "title": "SQLite 3.0.3", "content": "patch", "score": 0.97},
                        {"url": "https://www.sqlite.org/releaselog/3_0_4.html", "title": "SQLite 3.0.4", "content": "patch", "score": 0.96},
                        {"url": "https://en.wikipedia.org/wiki/SQLite", "title": "SQLite - Wikipedia", "content": "SQLite minor series history.", "score": 0.70},
                    ]
                },
            )
        if "Ruby" in body:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"url": "https://www.ruby-lang.org/en/news/2024/05/16/ruby-3-4-0-preview1-released", "title": "Ruby 3.4.0 Preview 1 Released", "content": "preview release", "published_date": "2024-05-16", "score": 0.99},
                        {"url": "https://www.ruby-lang.org/en/news/2024/12/25/ruby-3-4-0-released", "title": "Ruby 3.4.0 Released", "content": "stable release", "published_date": "2024-12-25", "score": 0.85},
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "results": [
                    {"url": "http://www.law.cornell.edu/supct/html/historics/USSC_CR_0319_0624_ZS.html", "title": "Barnette Syllabus", "content": "Summary", "score": 0.95},
                    {"url": "http://www.law.cornell.edu/supct/html/historics/USSC_CR_0319_0624_ZO.html", "title": "Barnette Opinion", "content": "Majority opinion", "score": 0.85},
                    {"url": "https://www.govinfo.gov/app/details/USREPORTS-319/USREPORTS-319-624/context", "title": "Govinfo Details", "content": "Context metadata", "score": 0.98},
                ]
            },
        )

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    sq = client.post(
        "/find",
        json={"contract": "agent-search/1", "query": "SQLite 3.x minor series chronology", "role": None, "freshness": None},
    ).json()["results"]
    assert sq[2]["url"] == "https://en.wikipedia.org/wiki/SQLite"

    rb = client.post(
        "/find",
        json={"contract": "agent-search/1", "query": "Ruby 3.4.0 stable release announcement", "role": None, "freshness": None},
    ).json()["results"]
    assert "preview1" not in rb[0]["url"]
    assert "ruby-3-4-0-released" in rb[0]["url"]

    law = client.post(
        "/find",
        json={"contract": "agent-search/1", "query": "West Virginia State Board v. Barnette 319 U.S. 624 majority opinion", "role": None, "freshness": None},
    ).json()["results"]
    assert law[0]["url"] == "https://www.law.cornell.edu/supct/html/historics/USSC_CR_0319_0624_ZO.html"


def test_inspect_relabels_disguised_balance_sheet_table_and_caps_slices_at_20() -> None:
    """Balance sheet tables under unrelated headings get labeled 'Balance Sheet'; outline capped at 20."""
    filler = "".join(f"<h2>Note {i}</h2><p>General footnote text {i}.</p>" for i in range(30))
    html = f"""<!DOCTYPE html>
    <html>
      <head><title>Annual Report</title></head>
      <body>
        <h2>Critical Audit Matters</h2>
        <table>
          <tr><th>At December 31:</th><th>2023</th><th>2022</th></tr>
          <tr><td>Cash and cash equivalents</td><td>13,068</td><td>7,886</td></tr>
          <tr><td>Total current assets</td><td>32,908</td><td>29,118</td></tr>
          <tr><td>Deferred taxes</td><td>6,656</td><td>6,256</td></tr>
          <tr><td>Goodwill</td><td>60,178</td><td>55,949</td></tr>
          <tr><td>Total assets</td><td>135,241</td><td>127,243</td></tr>
        </table>
        {filler}
      </body>
    </html>"""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=html, headers={"Content-Type": "text/html"})

    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = TestClient(app)

    insp = client.post(
        "/inspect",
        json={"contract": "agent-search/1", "url": "https://www.sec.gov/Archives/edgar/data/1/ar.htm", "query": "balance sheet deferred taxes"},
    ).json()
    assert len(insp["outline"]) <= AGENT_INSPECT_MAX_SLICES
    assert insp["outline"][0]["title"].startswith("Balance Sheet:")
