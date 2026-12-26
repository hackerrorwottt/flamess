"""Tests for Step 4: heading chunking, BM25 ranking, token reduction, and sentence checks."""

from app.ranker import PageInput, chunk_by_heading, estimate_tokens, rank_chunks, sentence_exists_in_chunks


def test_chunk_by_heading_and_bm25_achieves_over_70_percent_token_reduction() -> None:
    """BM25 surfaces the exact upload-limit chunk from a long document with >=70% token savings."""
    filler_sections = []
    for idx in range(1, 25):
        filler_sections.append(
            f"## Section {idx}: Webhook Retries and Signatures\n\n"
            + ("Webhooks are signed with HMAC-SHA256 headers and retried exponentially. " * 25)
        )

    long_doc = "\n\n".join(
        [
            "# API Reference",
            "## Upload Rate Limits\n\nThe upload endpoint allows 100 uploads a minute per workspace.",
            *filler_sections,
        ]
    )
    page = PageInput(url="https://docs.example/api", title="API Reference", clean_text=long_doc)
    chunks = chunk_by_heading(page)
    assert len(chunks) >= 25

    ranked = rank_chunks("How many uploads a minute does this API allow?", [page], top_k=1)
    assert len(ranked) == 1
    assert "100 uploads a minute" in ranked[0].text

    tokens_before = estimate_tokens(long_doc)
    tokens_after = estimate_tokens(ranked[0].text)
    reduction = 1.0 - (tokens_after / tokens_before)
    assert reduction >= 0.70


def test_sentence_exists_in_chunks_rejects_hallucinated_quotes() -> None:
    """Exact sentence matcher accepts verbatim text and rejects altered claims."""
    chunks = chunk_by_heading(
        PageInput(
            url="https://blog.example/study",
            title="Onboarding Study",
            clean_text="## Activation\n\nTeams saw up to 40% higher activation in the first week.",
        )
    )
    assert sentence_exists_in_chunks("Teams saw up to 40% higher activation in the first week.", chunks) == "https://blog.example/study"
    assert sentence_exists_in_chunks("Onboarding email lifts activation by exactly 40%.", chunks) is None
