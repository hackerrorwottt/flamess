"""Unit tests for eval.py grading rules."""

from eval import EVAL_CASES, evaluate_response


def test_eval_has_15_cases_including_unsupported() -> None:
    """Eval suite has 15 cases with both supported and unsupported expectations."""
    assert len(EVAL_CASES) == 15
    assert sum(1 for c in EVAL_CASES if c.expected_verdict == "supported") == 11
    assert sum(1 for c in EVAL_CASES if c.expected_verdict == "unsupported") == 4


def test_supported_case_fails_if_passage_does_not_back_answer() -> None:
    """Supported verdict alone is insufficient if the passage does not contain the answer."""
    case = EVAL_CASES[0]  # PostgreSQL 5432
    graded = evaluate_response(
        case,
        {
            "verdict": "supported",
            "answer": "5432",
            "passage": "PostgreSQL is an object-relational database system.",
            "url": "https://www.postgresql.org/docs/current/intro.html",
            "tokens_before": 1000,
            "tokens_after": 12,
            "latency_ms": 500,
            "warnings": [],
        },
    )
    assert graded["passed"] is False
    assert "passage does not back" in graded["failure_reason"]


def test_flags_cases_with_under_70_percent_token_savings() -> None:
    """Cases saving under 70% tokens are explicitly flagged."""
    case = EVAL_CASES[0]
    graded = evaluate_response(
        case,
        {
            "verdict": "supported",
            "answer": "5432",
            "passage": "The default port for PostgreSQL is 5432.",
            "url": "https://www.postgresql.org/docs/current/runtime-config-connection.html",
            "tokens_before": 100,
            "tokens_after": 40,
            "latency_ms": 400,
            "warnings": [],
        },
    )
    assert graded["passed"] is True
    assert graded["percent_saved"] == 60.0
    assert graded["under_70_flag"] is True
