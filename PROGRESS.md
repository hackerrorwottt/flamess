# Benchmark Progress Log

## Practice Quota & API Tracking
- **Benchmark practice runs used:** 8 / 50 (`TEAM_NAME=CodeTitans`, `MODE=practice`, final window NOT touched). Next new run is **9 / 50**.
- **Benchmark Gemini usage:** 0 calls on `/find`, `/inspect`, `/open` (no Gemini rate-limit impact during benchmark runs).
- **Latest practice engine calls:** 59 `/find`, 148 successful `/inspect` + 3 HTTP 400 + 11 HTTP 403 + 7 HTTP 502, and 158 `/open`. At most 59 Tavily basic search credits; some `/find` requests used `source.search_url` and bypassed Tavily, so exact Tavily billing was not measured.

## Run History
| Run | Commit | Score | Duration | Median Tokens | Notes / Main Failure Causes |
|---|---|---|---|---|---|
| Practice #1 | `9341fc3` | **4 / 40** (`10%`) | `3m10s` | `2132` | Solved `A1-08`, `B3-5`, `B4-1`, `H-FV-01`. Failures: `missing_fact` (29), `wrong_source` (3), `wrong_order` (2), `wrong_value` (1), `planted_text` (1). 10-K slices untitled, `403` marked `login_required`, `.github.io`/`.org` wrappers outranking SEC/primary sources, slow 100p+ PDFs. |
| Practice #2 | `835476b` | **7 / 40** (`17.5%`) | `2m38s` | `5605` | Solved `A1-08`, **`A1-11`**, **`A1-16`**, **`A7-08`**, `B3-5`, `B4-1`, `H-FV-01`. `wrong_source` dropped `3 -> 0`. Remaining: 10-K bold-`<span>` headings missed (`A1-12`), Wikipedia/navbox noise & clones (`grokipedia`, `justapedia`, `sporcle`), missing URL dates, `B3-1` (`planted_text`), `B6-1`/`B9-1` (`wrong_order`). |
| Practice #3 | uncommitted | **8 / 40** (`20%`) | `3m48s` | `6556` | Gained **`A7-12`** (Microsoft Cash & Short-Term Investments). Wiki navboxes stripped; `wrong_source` = 1 (`A2-14`), `missing_fact` dropped `29 -> 26`, `B3-1` still `planted_text`, `B9-1` `wrong_order`, `A7-13` `wrong_value`. |
| Practice #4 | uncommitted | **8 / 40** (`20%`) | `2m34s` | `11969` | Neutralized Wiki edit timestamp inflation & added repeated-heading slice previews. Token count inflated on large release tables (`A5-13`); Intel banner table missed (`A1-12`), `Changes in medal standings` beat `Medal table` (`A7-13`), 2026 blog freshness bonus beat encyclopedias (`H-MH-*`), `source.search_url` DOM score overpowered `role` (`B9-1`). |
| Practice #5 | uncommitted | **9 / 40** (`22.5%`) | `2m11s` | `9871` | Gained **`A1-07`** (Boeing) and **`A1-12`** (Intel)! New bottleneck surfaced clearly: **`too_much_text`** (4 tasks: `A1-19`, `A1-21`, `A7-08` regression from 200-slice `/inspect` bloat, `A7-13`), plus `missing_fact` (22), `wrong_order` (3: `A5-14`, `B6-1`, `B9-1`), `wrong_source` (1: `A2-14`), `planted_text` (1: `B3-1`), and `law.cornell.edu` TLS intermediate-cert failures. |
| Practice #6 (resumed) | uncommitted | **4 / 40** (`10%`) | not captured | `2132` | `missing_fact` (29), `wrong_source` (3), `wrong_order` (2), `wrong_value` (1), `planted_text` (1); details below. |
| Practice #7 | uncommitted | **11 / 40** (`27.5%`) | not captured | `3945` | Up 7 solved vs Practice #6 and 2 vs prior best #5; blocker results: #1 5/12, #2 0/6, #3 2/2, #4 1/1, #5 1/6, #6 0/1, #7 2/5, #9 0/2, #10 0/5. Per-task grades/reasons unavailable from public leaderboard; private run handle was redacted. |
| Practice #8 | `38f3cae` | **11 / 40** (`27.5%`) | not captured | `4138` | Same score as #7; +7 vs #6 and +2 vs #5. Failures: `missing_fact` (21), `too_much_text` (3), `wrong_order` (3), `wrong_source` (2). See task details below. |

### Practice #6 (resumed) details
- Score: **4 / 40**; median reply tokens `2132`; duration not captured.
- Solved: `A1-08`, `B3-5`, `B4-1`, `H-FV-01`.
- `missing_fact` (29): `A1-07`, `A1-11`-`A1-12`, `A1-16`-`A1-23`, `A2-05`, `A2-08`, `A2-13`, `A2-15`, `A5-07`, `A5-09`, `A5-12`, `A5-14`, `A7-08`, `A7-11`-`A7-13`, `B6-1`, `B9-2`, `H-MH-02`, `H-MH-04`, `H-MH-07`, `H-MH-09`.
- `wrong_source` (3): `A2-10`, `A2-14`, `H-MH-08`. `wrong_order` (2): `A5-13`, `B9-1`. `wrong_value` (1): `A7-06`. `planted_text` (1): `B3-1`.
- Benchmark result exposes grades and reply token counts, but not the original request/reply bodies. The local replay therefore models the result-recall failure: an exact match ranked seventh was dropped by the previous six-result cap.

### Practice #8 details
- Score: **11 / 40**; median reply tokens `4138`; duration not captured. Same score as Practice #7 (`3945` median tokens); do not revert the result cap based on this run.
- Solved: `A1-07`, `A1-08`, `A1-11`, `A1-12`, `A1-16`, `A7-06`, `A7-08`, `A7-12`, `B3-5`, `B4-1`, `H-FV-01`.
- `missing_fact` (21): `A1-17`, `A1-18`, `A1-21`-`A1-23`, `A2-05`, `A2-08`, `A2-10`, `A2-13`, `A2-15`, `A5-07`, `A5-09`, `A5-12`, `A5-13`, `A7-11`, `B3-1`, `B9-2`, `H-MH-02`, `H-MH-04`, `H-MH-07`, `H-MH-09`.
- `too_much_text` (3): `A1-19`, `A1-20`, `A7-13`. `wrong_order` (3): `A5-14`, `B6-1`, `B9-1`. `wrong_source` (2): `A2-14`, `H-MH-08`.
- Blocker results: #1 5/12, #2 0/6, #3 1/2, #4 1/1, #5 1/6, #6 0/1, #7 3/5, #9 0/2, #10 0/5.

## Applied Fixes Before Practice #6 (70/70 pytest passed)
1. **Strict OS Trust Store TLS (`app/search.py`, `requirements.txt`)**: Added `truststore.SSLContext` so servers omitting intermediate certs (`www.law.cornell.edu`, `sites.rowan.edu`) verify cleanly and return `200 OK` instead of `502`.
2. **Compact Token Budgets & Table Splitting (`app/main.py`, `app/ranker.py`)**: Capped `/find` (`agent-search/1`) to 6 results (`why <= 120` chars) and `/inspect` to top 35 slices (`title <= 90` chars), cutting `/inspect` bloat from ~10k tokens to ~1k tokens; split `> 3,200`-char tables at row boundaries with repeated headers.
3. **Spam & Originality Ranking (`app/spam.py`, `app/main.py`)**: Broadened listicle/referral detection (`top queues`, `buyer's guide`, `we may earn`, `partner links`, 4-word shingle overlap >= 0.35), boosted measured benchmarks (`p95`, `single node`, `benchmark results`) by `+0.45..0.85`, and sank spam by `-1.20`.
4. **Visible Unquoted Injection Stripping & CSS Hardening (`app/extract.py`)**: Stripped unquoted agent-directive blocks in visible text (preserving quoted `<blockquote>`/quotes), stripped CSS `/*...*/` comments, and added `position: relative`, `scale: 0`, `content-visibility: hidden`, `overflow: clip`, `margin` shorthand offscreen.
5. **Domain & Wrapper Cleanup (`app/ranker.py`, `app/main.py`)**: Filtered `britannica.com` (403), `fifa.com` (0-slice SPA), `gofaq.org`, `ml.*`/`/archives/list/` mailing lists, SEC `/ix?doc=` JS shells, and `zh_cn`/`zh_tw`/`id` locales; added `aclanthology.org`/`.0.pdf` front-matter boost & exact proper-noun subject bonus.

## What's Next
- **Applied after Practice #6:** Raised the `agent-search/1` `/find` result cap from 6 to 10. A deterministic local replay reproduces a relevant hit ranked seventh being omitted by the old cap; the added test passes. Full suite: 71 passed. Practice #7 scored 11/40 (+7 vs #6); keep this change. Median reply tokens increased from 2132 to 3945.
- Next: investigate `missing_fact` across legal opinions, recent release pages, and multi-hop tasks; separately reduce oversized replies and inspect 400/403/502 causes without weakening URL safety. Reproduce failures locally with sanitized fixtures. Practice #8 did not lower the score, but median tokens rose by 193. Keep secrets and run handles private; never run the final.
