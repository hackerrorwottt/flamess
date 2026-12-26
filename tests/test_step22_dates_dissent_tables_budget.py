"""Tests for date priority, prose dates, dissent demotion, data-table/balance-sheet boost, recency, and budgets."""

import asyncio

from fastapi.testclient import TestClient
import httpx
import pytest

from app.cache import clear_all_caches
from app.config import Settings
from app.extract import extract_page
from app.main import AGENT_FIND_MAX_RESULTS, AGENT_INSPECT_MAX_SLICES, app
from app.ranker import TextChunk, score_chunks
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


def test_url_date_beats_last_modified_and_footer_time() -> None:
    html = """<!DOCTYPE html>
    <html>
      <head><title>Lang 3.4.0 Released</title></head>
      <body>
        <main>
          <h1>Lang 3.4.0 Released</h1>
          <p>We are pleased to announce the release of Lang 3.4.0.</p>
        </main>
        <footer><time datetime="2026-12-26">Dec 26, 2026</time></footer>
      </body>
    </html>
    """
    doc = extract_page(
        html,
        last_modified="Sat, 26 Dec 2026 10:00:00 GMT",
        base_url="https://example.org/en/news/2024/12/25/lang-3-4-0-released/",
    )
    assert doc.published_date == "2024-12-25"


def test_prose_byline_date_extracted_when_meta_missing() -> None:
    html = """<!DOCTYPE html>
    <html>
      <head><title>Runtime 1.24 Release</title></head>
      <body>
        <main>
          <h1>Runtime 1.24 is released!</h1>
          <p>Release team, 11 February 2025</p>
          <p>Today we announce Runtime 1.24 with improved tooling.</p>
        </main>
      </body>
    </html>
    """
    doc = extract_page(html, base_url="https://example.org/blog/runtime1.24")
    assert doc.published_date == "2025-02-11"


def test_majority_opinion_outranks_dissent_unless_queried() -> None:
    dissent = TextChunk(
        url="https://tile.loc.gov/case.pdf",
        title="Case Opinion",
        heading="## Page 95",
        text="## Page 95\nWHITE, J., dissenting.\nWe discuss whether warnings must say statements can be used against him.",
        slice_id="slice-2",
    )
    majority = TextChunk(
        url="https://tile.loc.gov/case.pdf",
        title="Case Opinion",
        heading="## Page 44",
        text="## Page 44\nOpinion of the Court.\nThe warning must explain that anything said can be used against him.",
        slice_id="slice-1",
    )
    ranked = sorted(
        score_chunks("warnings used against him", [dissent, majority]),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked[0].slice_id == "slice-1"


def test_balance_sheet_table_and_full_data_table_boost() -> None:
    rows = "\n".join(f"| Country {i} | {20 - i} | {i} | {i} | {20 + i} |" for i in range(14))
    medal_table = TextChunk(
        url="https://en.wikipedia.org/wiki/Sample_games",
        title="Sample games medal table",
        heading="## Medal table",
        text=f"## Medal table\n| Nation | Gold | Silver | Bronze | Total |\n| --- | --- | --- | --- | --- |\n{rows}",
        slice_id="slice-7",
    )
    infobox = TextChunk(
        url="https://en.wikipedia.org/wiki/Sample_games",
        title="Sample games medal table",
        heading="# Sample games medal table",
        text="# Sample games medal table\n| Key | Val |\n| --- | --- |\n| Host | Sydney |\n| Total medals | 927 |",
        slice_id="slice-1",
    )
    ranked_medals = sorted(
        score_chunks("Sample games medal table bronze silver", [infobox, medal_table]),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked_medals[0].slice_id == "slice-7"

    bs_chunk = TextChunk(
        url="https://www.sec.gov/filing.htm",
        title="Annual Report",
        heading="## Exhibit",
        text=(
            "## Exhibit\n| Line | 2023 |\n| --- | --- |\n"
            "| Cash and cash equivalents | 13,068 |\n"
            "| Inventories | 1,161 |\n"
            "| Total current assets | 32,908 |\n"
            "| Deferred taxes | 6,656 |\n"
            "| Goodwill | 60,178 |\n"
            "| Total assets | 135,241 |\n"
        ),
        slice_id="slice-bs",
    )
    prose_chunk = TextChunk(
        url="https://www.sec.gov/filing.htm",
        title="Annual Report",
        heading="## Deferred Taxes Note",
        text="## Deferred Taxes Note\nDeferred taxes fluctuate based on tax jurisdiction rules and current assets timing.",
        slice_id="slice-note",
    )
    ranked_bs = sorted(
        score_chunks("2023 financial position deferred taxes total current assets", [prose_chunk, bs_chunk]),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked_bs[0].slice_id == "slice-bs"


def test_release_header_chunk_outranks_download_block() -> None:
    download = TextChunk(
        url="https://example.org/news/2024/12/25/lang-3-4-0-released/",
        title="Lang 3.4.0 Released",
        heading="## Download",
        text="## Download\nhttps://cache.example.org/lang-3.4.0.tar.gz\nSHA1: abcdef123456\nRelease archive.",
        slice_id="slice-20",
    )
    header = TextChunk(
        url="https://example.org/news/2024/12/25/lang-3-4-0-released/",
        title="Lang 3.4.0 Released",
        heading="# Lang 3.4.0 Released",
        text="# Lang 3.4.0 Released\nPosted on 25 Dec 2024\nWe are pleased to announce the release of Lang 3.4.0.",
        slice_id="slice-4",
    )
    ranked = sorted(
        score_chunks("Lang 3.4.0 released date", [download, header]),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked[0].slice_id == "slice-4"


def test_search_wikipedia_skips_software_version_release_queries() -> None:
    hits = asyncio.run(search_mod.search_wikipedia("Go 1.24 release notes date", max_results=3))
    assert hits == []


def test_single_doc_title_downweight_and_wiki_reference_stripping() -> None:
    statute = TextChunk(
        url="https://www.law.cornell.edu/case.html",
        title="West Virginia State Board of Education v. Barnette",
        heading="# Case",
        text=(
            "# Case\nWest Virginia State Board of Education public courses. "
            "State board of education shall prescribe courses of instruction in public schools."
        ),
        slice_id="slice-statute",
    )
    holding = TextChunk(
        url="https://www.law.cornell.edu/case.html",
        title="West Virginia State Board of Education v. Barnette",
        heading="# Case",
        text=(
            "# Case\nNo official, high or petty, can prescribe what shall be orthodox "
            "in politics, nationalism, religion, or other matters of opinion."
        ),
        slice_id="slice-holding",
    )
    fillers = [
        TextChunk(
            url="https://www.law.cornell.edu/case.html",
            title="West Virginia State Board of Education v. Barnette",
            heading="# Case",
            text=f"# Case\nProcedural background paragraph {i} regarding West Virginia schools.",
            slice_id=f"slice-filler-{i}",
        )
        for i in range(4)
    ]
    ranked = sorted(
        score_chunks(
            "West Virginia State Board of Education v. Barnette public officials prescribe orthodox political beliefs",
            [statute, *fillers, holding],
        ),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked[0].slice_id == "slice-holding"

    wiki_html = (
        "<html><body><main><table><tr><th>Year</th><th>Pop</th></tr>"
        "<tr><td>2000<sup class='reference'><a>[55]</a></sup></td><td>281,421,906</td></tr>"
        "</table><p>Keep [example] brackets.</p></main></body></html>"
    )
    doc = extract_page(wiki_html)
    assert "[55]" not in doc.clean_text
    assert "281,421,906" in doc.clean_text
    assert "[example]" in doc.clean_text


def test_extended_non_english_locales_and_eol_wrappers() -> None:
    from app.ranker import is_non_english_localized_url, is_wrapper_or_meta_url

    assert is_non_english_localized_url("https://patchletter.com/da/software/ruby") is True
    assert is_non_english_localized_url("https://example.org/sv/docs") is True
    assert is_wrapper_or_meta_url("https://www.versio.io/en/product-release-end-of-life-eol-google-go.html") is True
    assert is_wrapper_or_meta_url("https://eosl.date/eol/product/sqlite") is True
    assert is_wrapper_or_meta_url("https://go.dev/blog/go1.24") is False


def test_proportional_recency_minor_series_and_tighter_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_all_caches()

    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    app.state.settings = _settings()

    many_sections = "\n".join(f"<h2>Section {i}</h2><p>Content item {i} for testing.</p>" for i in range(1, 25))
    big_html = f"<html><head><title>Doc</title></head><body><main>{many_sections}</main></body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.tavily.com/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://sqlite.org/releaselog/3_0_5.html",
                            "title": "SQLite Release 3.0.5 On 2004-08-29",
                            "content": "SQLite minor series release notes.",
                            "published_date": "2004-08-29",
                            "score": 0.90,
                        },
                        {
                            "url": "https://sqlite.org/releaselog/3_52_0.html",
                            "title": "SQLite Release 3.52.0 On 2026-03-06",
                            "content": "SQLite minor series release notes.",
                            "published_date": "2026-03-06",
                            "score": 0.85,
                        },
                        {
                            "url": "https://sqlite.org/releaselog/3_51_2.html",
                            "title": "SQLite Release 3.51.2 On 2026-01-10",
                            "content": "SQLite patch release notes.",
                            "published_date": "2026-01-10",
                            "score": 0.85,
                        },
                    ]
                },
            )
        return httpx.Response(200, text=big_html, headers={"Content-Type": "text/html"})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            app.state.http_client = mock_client
            with TestClient(app) as client:
                r = client.post(
                    "/find",
                    json={"contract": "agent-search/1", "query": "newest SQLite minor series release"},
                )
                assert r.status_code == 200
                results = r.json()["results"]
                assert len(results) <= AGENT_FIND_MAX_RESULTS
                assert results[0]["url"] == "https://sqlite.org/releaselog/3_52_0.html"
                assert results[-1]["url"] == "https://sqlite.org/releaselog/3_0_5.html"
                for item in results:
                    assert len(item["title"]) <= 52
                    assert len(item["why"]) <= 16

                insp = client.post(
                    "/inspect",
                    json={"contract": "agent-search/1", "url": "https://example.org/doc", "query": "Section 1"},
                )
                assert insp.status_code == 200
                outline = insp.json()["outline"]
                assert len(outline) <= AGENT_INSPECT_MAX_SLICES
                assert AGENT_INSPECT_MAX_SLICES == 10
                for sl in outline:
                    assert len(sl["title"]) <= 52

    asyncio.run(run())
    app.state.http_client = None
