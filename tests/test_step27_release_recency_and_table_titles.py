"""Tests for release-chunk recency scoring, future/unsupported demotion, and split-table first-row titles."""

from app.main import _derive_slice_title
from app.ranker import TextChunk, score_chunks


def test_newest_release_chunk_beats_old_tail_chunk_and_unsupported_roadmap() -> None:
    old_tail = TextChunk(
        url="https://example.org/releases",
        title="Release History",
        heading="### Releases by version",
        text=(
            "### Releases by version\n"
            "| Release Version | Release Date |\n"
            "| --- | --- |\n"
            "| App 1.8.6 | 2009-04-18 |\n"
            "| App 1.8.5 | 2008-08-01 |"
        ),
        slice_id="slice-old",
    )
    new_head = TextChunk(
        url="https://example.org/releases",
        title="Release History",
        heading="### Releases by version",
        text=(
            "### Releases by version\n"
            "| Release Version | Release Date |\n"
            "| --- | --- |\n"
            "| App 4.1.0 | 2026-12-20 |\n"
            "| App 4.0.1 | 2026-11-10 |\n"
            "| App 3.4.0 | 2024-12-25 |"
        ),
        slice_id="slice-new",
    )
    ranked = sorted(
        score_chunks("App newest stable minor release date", [old_tail, new_head]),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked[0].slice_id == "slice-new"

    future = TextChunk(
        url="https://example.org/download",
        title="Download",
        heading="## Future Roadmap",
        text="## Future Roadmap\n| Series | Date |\n| --- | --- |\n| 6.2 LTS | April 2027 |",
        slice_id="slice-future",
    )
    unsupported = TextChunk(
        url="https://example.org/download",
        title="Download",
        heading="## Unsupported versions",
        text="## Unsupported versions\n| Series | Date |\n| --- | --- |\n| 3.8 LTS | 2019-10-14 |",
        slice_id="slice-unsup",
    )
    supported = TextChunk(
        url="https://example.org/download",
        title="Download",
        heading="## Supported Versions",
        text="## Supported Versions\n| Series | Date |\n| --- | --- |\n| 5.2 LTS | 2025-04-02 |",
        slice_id="slice-sup",
    )
    ranked_sup = sorted(
        score_chunks("latest LTS release version date", [future, unsupported, supported]),
        key=lambda c: c.score,
        reverse=True,
    )
    assert ranked_sup[0].slice_id == "slice-sup"


def test_split_table_title_shows_first_data_row_instead_of_repeated_header() -> None:
    chunk = TextChunk(
        url="https://example.org/releases",
        title="Releases",
        heading="### Releases by version",
        text=(
            "### Releases by version\n"
            "| Release Version | Release Date | Download URL |\n"
            "| --- | --- | --- |\n"
            "| Ruby 4.1.0 | 2026-12-25 | https://example.org/ruby-4.1.0 |"
        ),
        slice_id="slice-5",
    )
    title = _derive_slice_title(
        chunk,
        chunk.title,
        force_preview=True,
        drop_repeated_prefix=True,
        max_len=44,
        kind="table",
    )
    assert "Ruby 4.1.0" in title
    assert "2026-12-25" in title
