"""Tests for Blocker #7: HTML tables with colspan, SVG/canvas charts, and multi-column PDFs."""

import pymupdf as fitz
from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import Settings
from app.extract import extract_page, extract_pdf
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


def test_preserves_table_colspan_headers_and_svg_canvas_charts() -> None:
    """Pricing tables keep column alignment and SVG/canvas charts retain labels and numbers."""
    html = """<!DOCTYPE html>
    <html>
      <head><title>Pricing & Benchmarks</title></head>
      <body>
        <main>
          <h1>Plans</h1>
          <table>
            <caption>Seat Limits by Plan</caption>
            <tr><th>Plan</th><th>Seats</th><th colspan="2">Support</th></tr>
            <tr><td>Free</td><td>3</td><td>Community</td><td>Docs</td></tr>
            <tr><td>Team</td><td>25</td><td>Email</td><td>Chat</td></tr>
            <tr><td>Enterprise</td><td>500</td><td>Dedicated</td><td>24/7</td></tr>
          </table>
          <h2>Latency Chart</h2>
          <figure>
            <svg width="300" height="150">
              <title>Median Lookup Latency</title>
              <text x="10" y="20">Full Browser</text>
              <text x="10" y="40">12000 ms</text>
              <text x="10" y="70">Direct Fetch</text>
              <text x="10" y="90">400 ms</text>
            </svg>
            <canvas aria-label="Throughput: 250 req/sec"></canvas>
            <figcaption>Figure 1: Direct fetch is 30x faster.</figcaption>
          </figure>
        </main>
      </body>
    </html>
    """
    doc = extract_page(html)

    assert "Table: Seat Limits by Plan" in doc.clean_text
    assert "| Plan | Seats | Support |  |" in doc.clean_text
    assert "| --- | --- | --- | --- |" in doc.clean_text
    assert "| Free | 3 | Community | Docs |" in doc.clean_text
    assert "| Enterprise | 500 | Dedicated | 24/7 |" in doc.clean_text
    assert "[Chart] Median Lookup Latency: Full Browser | 12000 ms | Direct Fetch | 400 ms" in doc.clean_text
    assert "[Chart] aria-label=Throughput: 250 req/sec" in doc.clean_text
    assert "Figure 1: Direct fetch is 30x faster." in doc.clean_text


def test_extracts_multi_column_pdf_in_reading_order_without_interleaving() -> None:
    """Two-column PDF reads left column completely before right column."""
    pdf = fitz.open()
    page = pdf.new_page(width=612, height=792)
    page.insert_text((50, 50), "Annual Plan Report")
    # Left column blocks (x=50..250)
    page.insert_text((50, 110), "Free tier includes 3 seats.")
    page.insert_text((50, 140), "Free tier uses community support.")
    # Right column blocks (x=330..540) at the exact same y coordinates
    page.insert_text((330, 110), "Enterprise tier includes 500 seats.")
    page.insert_text((330, 140), "Enterprise tier includes 24/7 SLA.")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    doc = extract_pdf(pdf_bytes)
    free_idx = doc.clean_text.index("Free tier includes 3 seats.")
    free_sup_idx = doc.clean_text.index("Free tier uses community support.")
    ent_idx = doc.clean_text.index("Enterprise tier includes 500 seats.")
    ent_sup_idx = doc.clean_text.index("Enterprise tier includes 24/7 SLA.")

    assert free_idx < free_sup_idx < ent_idx < ent_sup_idx


def test_inspect_and_open_classify_chart_and_fetch_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    """POST /inspect and POST /open handle multi-column PDFs and chart slices."""
    async def fake_resolve(_host: str, _port: int | None) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(search_mod, "_default_resolve_host_ips", fake_resolve)
    app.state.settings = _settings()

    pdf = fitz.open()
    page = pdf.new_page(width=612, height=792)
    page.insert_text((50, 100), "Free plan: 3 seats")
    page.insert_text((340, 100), "Enterprise plan: 500 seats")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://docs.example.org/pricing.pdf":
            return httpx.Response(200, content=pdf_bytes, headers={"Content-Type": "application/pdf"})
        raise AssertionError(f"Unexpected URL: {request.url}")

    try:
        app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = TestClient(app)

        insp = client.post("/inspect", json={"url": "https://docs.example.org/pricing.pdf", "query": "Free plan seats"})
        assert insp.status_code == 200
        data = insp.json()
        assert data["outline"][0]["slice_id"] == "slice-1"

        opened = client.post("/open", json={"url": "https://docs.example.org/pricing.pdf", "slice_id": "slice-1"})
        assert opened.status_code == 200
        content = opened.json()["content"]
        assert "Free plan: 3 seats" in content
        assert "Enterprise plan: 500 seats" in content
    finally:
        app.state.settings = None
        app.state.http_client = None
