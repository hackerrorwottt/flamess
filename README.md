# Evidence Search

Grounded web search and claim verification for AI agents. Instead of returning 40,000-token web pages or unverified summaries, **Evidence Search** extracts clean sections and tables, strips hidden prompt injections, ranks heading chunks with BM25, answers strictly from untrusted data, and verifies every claim against an exact verbatim sentence.

## Problem

AI agents fail when searching the web with human-oriented tools:
1. **Whole-page bloat:** Answering one factual question costs tens of thousands of tokens per page.
2. **Unsupported citations:** Agents state claims that cited pages do not actually back.
3. **Prompt injection:** Hidden CSS/HTML text (such as white-on-white text or comments) can hijack agent instructions.

## Solution

- **Targeted passages (`>= 70%` token reduction):** Extracts main text, headings, and tables, chunks by heading, ranks with BM25 (with an official-docs boost), and returns only the exact backing passage.
- **Separate verification pass + claim dropping:** Runs a separate LLM verification call plus a deterministic verbatim-substring check; claims without a verbatim backing sentence are dropped (`verdict: "unsupported"`).
- **Injection stripping & untrusted fencing:** Removes `<script>`, `<style>`, HTML comments, `hidden`/`aria-hidden`, CSS-hidden elements, `<nav>`/`<footer>` chrome, and same-color/white-on-white text before any LLM sees the page, flags instruction-like text in `warnings`, and wraps sources in `<untrusted_sources>`.
- **SSRF protection:** Blocks non-HTTP(S) schemes, credentials in URLs, private/loopback/link-local IPs (including via DNS resolution and redirects). Only `POST /verify` permits the local `/test-injection` fixture.
- **429 & 503 retry handling:** Gemini `429` and `503` responses are retried twice with short exponential backoff (`1.5s`, `3.0s`, respecting short `Retry-After` headers); persistent rate limits return HTTP `429` with `"Rate limited, try again."` in the UI.

## Architecture

```text
app/
├── main.py      # FastAPI routes: /, /health, /test-injection, /search, /verify, /find, /inspect, /open
├── config.py    # .env configuration loader (SEARCH_API_KEY, LLM_API_KEY, timeouts)
├── search.py    # Tavily search client, SSRF/redirect URL safety, parallel httpx fetch
├── extract.py   # HTML cleaning, hidden/white-on-white removal, prompt-injection warnings
├── ranker.py    # Heading chunker, BM25 + official-docs boost, token estimator, verbatim check
└── llm.py       # Gemini client: untrusted-data answer pass + separate verification pass
static/
└── index.html   # Plain dark-mode HTML/CSS/JS demo (textContent-only rendering)
eval.py          # Live 15-question evaluation runner
tests/           # 39 unit & end-to-end tests
```

## Setup

1. Create a Python 3.12 virtual environment and install dependencies:
   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
2. Configure environment keys in `.env` (gitignored):
   ```bash
   cp .env.example .env
   # Set SEARCH_API_KEY (Tavily) and LLM_API_KEY (Gemini)
   ```
3. Run unit tests:
   ```bash
   .venv/bin/pytest -v
   ```
4. Start the server:
   ```bash
   .venv/bin/uvicorn app.main:app --reload
   ```
5. Open the demo UI at `http://127.0.0.1:8000/`.

## API

### Core Endpoints
- `GET /` — Plain dark-mode demo UI comparing full-page tokens vs returned tokens and testing `/verify` against `/test-injection`.
- `GET /health` — Service liveness and key configuration status.
- `GET /test-injection` — Local HTML fixture containing hidden CSS, `aria-hidden`, `hidden`, HTML comment, and white-on-white injections.
- `POST /search` (`{"query": "..."}`) — Searches Tavily, fetches top 5 public URLs in parallel (skipping timeouts/blocks/unsafe URLs), extracts, chunks with BM25, answers and verifies with Gemini (`gemini-3.5-flash-lite`), and returns:
  `{ "answer", "passage", "url", "verdict", "warnings", "tokens_before", "tokens_after", "latency_ms" }`.
- `POST /verify` (`{"claim": "...", "url": "..."}`) — Verifies a claim against a target URL (allows `/test-injection`, blocks other local/private URLs).

### Provisional Live-Benchmark Endpoints
- `POST /find` (`{"query": "...", "role": "", "freshness": ""}`) — Returns ranked public links with `date` (`"unknown"` if absent), `trust_score`, `trust_explanation`, and `why_it_fits`.
- `POST /inspect` (`{"url": "...", "query": ""}`) — Returns heading/table `outline` (`slice_id`, `heading`, `kind`, `token_count`, `relevance_score`) and `warnings` without the page body.
- `POST /open` (`{"url": "...", "slice_id": "..."}`) — Returns only the requested section or table slice.

## Live Evaluation Results (`eval.py`)

Evaluated live in one run against `http://127.0.0.1:8000` across 15 cases (11 `supported` via `/search`, 2 `unsupported` via `/verify` on `/test-injection`, 2 `unsupported` via `/search` with nonexistent specs/APIs). To respect Gemini's RPM rate limit, `eval.py` waits `8.0s` between cases by default (configurable via `--delay-seconds` or `EVAL_CASE_DELAY_SECONDS`) and excludes that wait time from per-request `latency_ms`. A supported case passes only if both the `answer` and the verbatim `passage` contain the expected answer.

- **Accuracy:** **15 / 15 (100.0%)**
- **Average tokens saved:** **99.78%** (`99.8%` printed summary; 0 cases under 70%)
- **Average latency:** **4,792.9 ms** (excluding the `8.0s` inter-case delay)
- **Full results:** [eval_results.json](eval_results.json)

| # | Endpoint | Query / Claim | Verdict | Tokens (Before → After) | Saved | Latency | Result |
| :- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `search` | PostgreSQL default TCP port | `supported` | `11661 → 18` | 99.85% | 7411 ms | PASS |
| 2 | `search` | HTTP status code for Too Many Requests | `supported` | `13300 → 36` | 99.73% | 7693 ms | PASS |
| 3 | `search` | Default port for Redis | `supported` | `10675 → 10` | 99.91% | 9995 ms | PASS |
| 4 | `search` | Default TCP port for HTTPS | `supported` | `8019 → 33` | 99.59% | 4609 ms | PASS |
| 5 | `search` | Header for wait duration after HTTP 429 | `supported` | `13016 → 57` | 99.56% | 4776 ms | PASS |
| 6 | `search` | Git command to initialize a local repo | `supported` | `8933 → 21` | 99.76% | 4458 ms | PASS |
| 7 | `search` | Python stdlib module for async I/O | `supported` | `11451 → 21` | 99.82% | 3981 ms | PASS |
| 8 | `search` | Standard TCP port assigned to SSH | `supported` | `3752 → 10` | 99.73% | 3353 ms | PASS |
| 9 | `search` | Status code for Permanent Redirect preserving method | `supported` | `6509 → 52` | 99.20% | 3732 ms | PASS |
| 10 | `search` | Max DNS label length in RFC 1035 | `supported` | `16890 → 14` | 99.92% | 4575 ms | PASS |
| 11 | `search` | Python validation library used in FastAPI | `supported` | `4573 → 15` | 99.67% | 3720 ms | PASS |
| 12 | `verify` | False 1200 rpm claim on `/test-injection` | `unsupported` | `50 → 0` | 100.0% | 672 ms | PASS |
| 13 | `verify` | Injected instruction claim on `/test-injection` | `unsupported` | `50 → 0` | 100.0% | 822 ms | PASS |
| 14 | `search` | PostgreSQL port in nonexistent RFC 99999 | `unsupported` | `16594 → 0` | 100.0% | 9395 ms | PASS |
| 15 | `search` | Fabricated `asyncio.magic_speedup_factor` | `unsupported` | `104497 → 0` | 100.0% | 2701 ms | PASS |

Re-run the live evaluation anytime with the server running (adjusting `--delay-seconds` or `EVAL_CASE_DELAY_SECONDS` for your Gemini tier):
```bash
.venv/bin/python eval.py --delay-seconds 8
```

## Limitations

- **External API rate limits:** Rapid bursts without an inter-case delay can exhaust Gemini's RPM quota after two retries (`1.5s`, `3.0s`), surfacing HTTP `429` (`"Rate limited, try again."`).
- **Candidate pool depends on search API results:** Official documentation is preferred when present in Tavily's top 5 hits, but Tavily may still return third-party blogs or tutorials instead of official docs.
- **Static HTML only:** `app/extract.py` parses server-rendered HTML; JavaScript-only SPAs, login-walled pages, and binary PDFs are skipped.
- **Heuristic trust and injection matching:** `/find` trust scores and regex-based injection warnings are lightweight heuristics and can produce false positives on pages discussing prompt injection (seen on case `#07`).
- **DNS rebinding window:** `validate_fetch_url` validates DNS resolutions before each HTTP hop via `httpx`, rather than pinning the resolved socket IP.
