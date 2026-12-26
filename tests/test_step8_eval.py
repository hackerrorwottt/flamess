"""Unit tests for eval.py grading rules."""

import httpx

from eval import EVAL_CASES, evaluate_response, run_eval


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


def test_run_eval_sleeps_between_cases_without_inflating_latency() -> None:
    """Inter-case delay runs between cases (N-1 times) and is excluded from latency_ms."""
    sleep_calls: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/search":
            return httpx.Response(
                200,
                json={
                    "answer": "",
                    "passage": "",
                    "url": "",
                    "verdict": "unsupported",
                    "warnings": [],
                    "tokens_before": 100,
                    "tokens_after": 0,
                    "latency_ms": 250,
                },
            )
        return httpx.Response(
            200,
            json={
                "answer": "",
                "passage": "",
                "url": str(request.url),
                "verdict": "unsupported",
                "warnings": [],
                "tokens_before": 50,
                "tokens_after": 0,
                "latency_ms": 100,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        summary = run_eval(
            base_url="http://testserver",
            delay_seconds=6.5,
            client=client,
            sleep_fn=sleep_calls.append,
        )

    assert len(sleep_calls) == len(EVAL_CASES) - 1
    assert all(s == 6.5 for s in sleep_calls)
    assert summary["case_delay_seconds"] == 6.5
    assert summary["avg_latency_ms"] < 250.0
