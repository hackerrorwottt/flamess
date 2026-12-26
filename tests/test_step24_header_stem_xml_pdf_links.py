"""Tests for stemmed header matching, XML/octet-stream PDF handling, prose key links, PDF dates, and error hosts."""

import asyncio

import fitz
import httpx

from app.extract import extract_page, extract_pdf
from app.ranker import TextChunk, is_wrapper_or_meta_url, score_chunks
import app.search as search_mod


def test_header_tokens_match_stemmed_query_terms() -> None:
    right = TextChunk(
        url="https://www.sec.gov/filing.htm",
        title="Annual Report",
        heading="## Deferred Taxes & Inventories",
        text="## Deferred Taxes & Inventories\nSummary values.",
        slice_id="slice-right",
    )
    wrong = TextChunk(
        url="https://www.sec.gov/filing.htm",
        title="Annual Report",
        heading="## General Overview",
        text="## General Overview\nDeferred taxes and inventories discussed briefly in footnote text.",
        slice_id="slice-wrong",
    )
    ranked = sorted(
        score_chunks("deferred taxes inventories positions", [wrong, right]),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked[0].slice_id == "slice-right"


def test_prose_and_list_preserve_actionable_links_without_wiki_bloat() -> None:
    html = """<html><body><main>
      <h1>Cases for 347 U.S. 483</h1>
      <ul>
        <li><a href="/supremecourt/text/347/483/USSC_PRO_347_483_1">Brown v. Board of Education</a></li>
        <li><a href="/wiki/United_States">United States</a> overview sentence.</li>
      </ul>
      <p>Read the <a href="https://example.org/files/study-2025.pdf">full study PDF</a> for methodology.</p>
    </main></body></html>"""
    doc = extract_page(html, base_url="https://www.law.cornell.edu/supremecourt/text/347/483")
    assert "https://www.law.cornell.edu/supremecourt/text/347/483/USSC_PRO_347_483_1" in doc.clean_text
    assert "https://example.org/files/study-2025.pdf" in doc.clean_text
    assert "/wiki/United_States" not in doc.clean_text


def test_fetch_allows_xml_and_sniffs_octet_stream_pdf() -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Sample govinfo report text.")
    doc.set_metadata({"title": "GovInfo Report", "creationDate": "D:20240517120000Z"})
    pdf_bytes = doc.tobytes()
    doc.close()

    extracted = extract_pdf(pdf_bytes)
    assert extracted.published_date == "2024-05-17"
    assert "Sample govinfo report text." in extracted.clean_text

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith(".xml"):
            return httpx.Response(200, text="<doc><title>Filing</title><p>123</p></doc>", headers={"Content-Type": "application/xml"})
        return httpx.Response(200, content=pdf_bytes, headers={"Content-Type": "application/octet-stream"})

    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            xml_pg = await search_mod.fetch_page(
                "https://www.sec.gov/filing.xml",
                client=client,
                resolver=fake_resolve,
                allow_pdf=True,
                use_cache=False,
            )
            assert xml_pg.status_code == 200
            assert "123" in xml_pg.html

            pdf_pg = await search_mod.fetch_page(
                "https://www.govinfo.gov/content/pkg/doc",
                client=client,
                resolver=fake_resolve,
                allow_pdf=True,
                use_cache=False,
            )
            assert pdf_pg.content_type == "application/pdf"
            assert pdf_pg.content_bytes.startswith(b"%PDF-")

    asyncio.run(run())


def test_practice14_dead_and_blocked_hosts_flagged() -> None:
    for bad in (
        "https://form10k.levelfields.ai/filing",
        "https://releaserun.com/app",
        "https://study.com/academy/lesson",
        "https://www.biography.com/person",
        "https://www.publicnow.com/view/123",
        "https://www.thissportlife.com/sports/2018.htm",
    ):
        assert is_wrapper_or_meta_url(bad) is True, bad
