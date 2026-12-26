"""Tests for repeated-heading prefix drop, table boilerplate skip in /inspect titles, and GAAP balance-sheet synonym boost."""

from app.main import _derive_slice_title
from app.ranker import TextChunk, score_chunks


def test_derive_slice_title_drops_repeated_case_prefix_and_table_boilerplate() -> None:
    legal_chunk = TextChunk(
        url="https://www.law.cornell.edu/supremecourt/text/319/624",
        title="West Virginia v. Barnette",
        heading="# WEST VIRGINIA STATE BOARD OF EDUCATION et al. v. BARNETTE et al.",
        text=(
            "# WEST VIRGINIA STATE BOARD OF EDUCATION et al. v. BARNETTE et al.\n"
            "If there is any fixed star in our constitutional constellation, no official can prescribe orthodoxy."
        ),
        slice_id="slice-31",
    )
    title = _derive_slice_title(
        legal_chunk,
        legal_chunk.title,
        force_preview=True,
        drop_repeated_prefix=True,
        max_len=68,
        kind="section",
    )
    assert title.startswith("If there is any fixed star")
    assert "WEST VIRGINIA" not in title

    bs_chunk = TextChunk(
        url="https://www.sec.gov/filing_d2.htm",
        title="Annual Report",
        heading="## Critical Audit Matters",
        text=(
            "## Critical Audit Matters\n"
            "| ($ in millions except per share amounts) |\n"
            "| At December 31: | 2023 | 2022 |\n"
            "| Cash and cash equivalents | 13,068 | 7,886 |\n"
            "| Inventories | 1,161 | 1,552 |\n"
            "| Deferred taxes | 6,656 | 6,256 |\n"
            "| Total current assets | 32,908 | 29,118 |\n"
            "| Total assets | 135,241 | 127,243 |"
        ),
        slice_id="slice-195",
    )
    bs_title = _derive_slice_title(bs_chunk, bs_chunk.title, max_len=68, kind="table")
    assert "Balance Sheet:" in bs_title
    assert "Cash and cash equivalents" in bs_title
    assert "$ in millions" not in bs_title


def test_balance_sheet_query_lifts_financial_position_statement_above_footnote() -> None:
    footnote = TextChunk(
        url="https://www.sec.gov/filing_d2.htm",
        title="Annual Report",
        heading="## Deferred Tax Assets",
        text=(
            "## Deferred Tax Assets\n"
            "| ($ in millions) | 2023 | 2022 |\n"
            "| --- | --- | --- |\n"
            "| Tax loss carryforwards | 1,200 | 1,100 |\n"
            "| Research credits | 800 | 750 |\n"
            "| Deferred tax assets total | 6,656 | 6,256 |"
        ),
        slice_id="slice-note",
    )
    balance_sheet = TextChunk(
        url="https://www.sec.gov/filing_d2.htm",
        title="Annual Report",
        heading="## Consolidated Statement of Financial Position",
        text=(
            "## Consolidated Statement of Financial Position\n"
            "| Line | 2023 | 2022 |\n"
            "| --- | --- | --- |\n"
            "| Cash and cash equivalents | 13,068 | 7,886 |\n"
            "| Inventories | 1,161 | 1,552 |\n"
            "| Total current assets | 32,908 | 29,118 |\n"
            "| Deferred taxes | 6,656 | 6,256 |\n"
            "| Goodwill | 60,178 | 55,949 |\n"
            "| Total assets | 135,241 | 127,243 |"
        ),
        slice_id="slice-bs",
    )
    fillers = [
        TextChunk(
            url="https://www.sec.gov/filing_d2.htm",
            title="Annual Report",
            heading=f"## Note {i}",
            text=f"## Note {i}\nGeneral accounting policy disclosures and revenue recognition details {i}.",
            slice_id=f"slice-filler-{i}",
        )
        for i in range(4)
    ]
    ranked = sorted(
        score_chunks("Deferred tax assets on 2023 balance sheet", [footnote, *fillers, balance_sheet]),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked[0].slice_id == "slice-bs"
