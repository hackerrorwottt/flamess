"""Tests for empty-column stripping with preserved compact separators, adaptive caps, and Practice #15 hosts."""

from app.main import (
    AGENT_INSPECT_LARGE_DOC_MAX_SLICES,
    AGENT_INSPECT_MAX_SLICES,
    _compact_agent_open_content,
)
from app.ranker import is_wrapper_or_meta_url


def test_compact_table_drops_all_empty_columns_and_keeps_header_separator() -> None:
    rows = "\n".join(
        f"| {i} |  | State {i} | {1000 * i} | {900 * i} | {100 * i} |"
        for i in range(1, 40)
    )
    raw = (
        "## State rankings\n"
        "| Rank |  | State | 2010 | 2000 | Change |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        f"{rows}\n\n\n"
        "Footnote line."
    )
    compact = _compact_agent_open_content(raw)
    assert "|Rank|State|2010|2000|Change|" in compact
    assert "|---|---|---|---|---|" in compact
    assert "|1|State 1|1000|900|100|" in compact
    assert "||" not in compact
    assert "\n\n\n" not in compact
    assert len(compact) < len(raw) * 0.80


def test_adaptive_inspect_caps_keep_small_docs_tight_and_large_docs_deep() -> None:
    assert AGENT_INSPECT_MAX_SLICES == 10
    assert AGENT_INSPECT_LARGE_DOC_MAX_SLICES == 20


def test_practice15_logged_error_hosts_filtered() -> None:
    for bad in (
        "https://www150.statcan.gc.ca/n1/daily-quotidien/220209/dq220209a-eng.htm",
        "https://www.olympiandatabase.com/index.php",
        "https://www.casemine.com/judgement/us/123",
        "https://www.studocu.vn/document/123",
        "https://in.investing.com/equities/ibm",
        "https://npplan.com/parks",
        "https://tribuna.com/en/news",
        "https://footballsee.com/fifa-world-cup-2018",
        "https://ptacts.uspto.gov/ptacts/doc",
        "https://dsc.duq.edu/cgi/viewcontent.cgi",
        "https://nobel-laurets.vercel.app/api",
        "https://baike.baidu.com/item/foo",
        "https://prepp.in/news/bar",
        "https://digital-classroom.nma.gov.au/resource",
        "https://olympics.fandom.com/wiki/2000",
        "https://www2.sqlite.org/chronology.html",
    ):
        assert is_wrapper_or_meta_url(bad) is True, bad


def test_compact_table_strips_trailing_footnote_glyphs() -> None:
    rows = "\n".join(f"| {i} | Country {i} ‡ | {30 - i} | {i} | {i} | {30 + i} |" for i in range(1, 38))
    raw = f"## Medal table\n| Rank | NOC | Gold | Silver | Bronze | Total |\n| --- | --- | --- | --- | --- | --- |\n{rows}\n| 4 | Australia * | 16 | 25 | 17 | 58 |"
    compact = _compact_agent_open_content(raw)
    assert "|4|Australia|16|25|17|58|" in compact
    assert "‡" not in compact
