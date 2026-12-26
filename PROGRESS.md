# Benchmark Progress Log

## Practice Quota & API Tracking
- **Benchmark practice runs used:** 17 / 50 (`TEAM_NAME=CodeTitans`, `MODE=practice`, final window NOT touched). Ask user before running **Practice #18** (`18 / 50`).
- **Tavily API status:** Working (`HTTP 200 OK`; **86/86 `/find` 200 OK** in Practice #17!).
- **Benchmark Gemini usage:** 0 calls on `/find`, `/inspect`, `/open` (no Gemini rate-limit impact during benchmark runs).
- **Latest practice run (Practice #17, `ad555c9`):** `14 / 55` (-1 vs best `15/55`; **`AGENT_INSPECT_MAX_SLICES=8` reverted to `10`**), **`medianTokens=2449`** (-121t vs #16), `4m53s`. HTTP: **86/86 `/find` 200**, 243 `/inspect` 200 / 1×400 / 2×403 / 1×404 / **3×502** (down from 6!), **252/252 `/open` 200**.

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
| Practice #9 | cap-15 experiment, reverted | **3 / 40** (`7.5%`) | not captured | `721` | Down 8 vs #8. `invalid_reply` (33; zero reply tokens), `missing_fact` (2), `wrong_order` (2). All observed engine responses were HTTP 200; score drop does not establish that the cap caused the invalid replies. Cap rolled back to 10. |
| Practice #11 | `f8420c2` | **11 / 40** (`27.5%`) | `2m13s` | `3136` | Same score as #7/#8; **median tokens cut 24%** (`4138 -> 3136`), 0 `invalid_reply`, 0 `planted_text`. `missing_fact` (20), `too_much_text` (3: `A1-19`, `A1-21`, `A7-13`), `wrong_source` (3: `A2-14`, `H-MH-04`, `H-MH-08`), `wrong_order` (3: `A5-14`, `B6-1`, `B9-1`). |
| Practice #12 | `1a8e3e3` | **11 / 40** (`27.5%`) | `2m22s` | `2664` | **Median tokens cut another 15%** (`3136 -> 2664`, -36% vs #8!). **`A1-20` flipped `missing_fact -> too_much_text`!** Now **4** tasks are `too_much_text` (`A1-19` 2879t, `A1-20` 2619t, `A1-21` 3345t, `A7-13` 3499t), `missing_fact` (19), `wrong_source` (3), `wrong_order` (3). 20 failed `/inspect` calls (3×400, 9×403, 8×502). |
| Practice #13 | `7368fd9` | **12 / 55** (`21.8%`) | `3m07s` | `2441` | Suite expanded 40 -> 55! **Gained `A1-24`, `A2-17`, `A2-18` (b2 `0 -> 2`!)**, **`wrong_source` dropped `3 -> 0`**, **`A1-18` flipped `missing_fact -> too_much_text`**, **`A5-12` flipped `missing_fact -> wrong_order`**, medianTokens down to **`2441`** (-41% vs #8!). Regressed `A1-07`/`A1-11` (10-Ks hurt by `AGENT_INSPECT_MAX_SLICES=12`). Host errors logged: `docs.pythonlang.cn` (429), `filings.tools` (429), `dev.form10.querx.io` (cert), `softotic.com` (expired cert). |
| Practice #14 | `fc85c63` | **9 / 55** (`16.4%`) | `2m50s` | `2368` | **Tavily hit HTTP `432` plan limit at task 42/55** (16× `/find 502`, killing ~12 tasks at 55–165t!). Before quota hit: `A1-21` dropped `3067 -> 2607t` (-460t), `A7-13` dropped `3215 -> 2935t` (-280t), medianTokens `2441 -> 2368`. Logged exact `/inspect` error hosts: `govinfo.gov` (2×400), `sec.gov` (400), `form10k.levelfields.ai` (cert), `releaserun.com` (SSL), `study.com`/`biography.com`/`publicnow.com`/`www150.statcan.gc.ca` (403), `thissportlife.com`/`science.gov`/`aclanthology.org` (timeout). |
| Practice #15 | `314f743` | **12 / 55** (`21.8%`) | `4m02s` | `2732` | Clean full run (0 Tavily errors!). **NEW wins: `A1-17` (IBM 2023 deferred taxes!) and `A2-14` (*Miranda*!)**, recovered **`A1-07`**; `/inspect` `400` `3 -> 1`, `502` `8 -> 3`, `wrong_order` `4 -> 2`. Regressed `A1-12` (`wrong_value`), `A7-06`, `A2-17` (union w/ #13 = **15/55**!). Remaining `too_much_text` (5): `A1-18` (1887t), `A1-19` (2665t), `A1-20` (2524t), `A1-21` (2790t), `A7-13` (3133t). |
| Practice #16 | `fbc4aff` | **15 / 55** (`27.3%`) | `4m08s` | `2570` | **NEW BEST (+3 vs #15, zero regressions vs #15)!** Recovered **`A1-11`**, **`A1-12`**, gained **`B3-1`** (**b3 `2/2`, b4 `1/1`, b1 `7/15`**!). `wrong_value` `1 -> 0`, `wrong_source=0`, `/inspect 403` **`9 -> 2`**, `404` **`4 -> 1`**. All 5 `too_much_text` tasks dropped sharply: `A1-18` `1729t`, `A1-19` `2373t` (-292t), `A1-20` `2616t`, `A1-21` `2376t` (-414t), `A7-13` `2691t` (-442t). |
| Practice #17 | `ad555c9` | **14 / 55** (`25.5%`) | `4m53s` | `2449` | Down 1 vs #16 (`B3-1` regressed, `A1-19` cut off by cap `8` -> **reverted cap `8 -> 10`**!). Best-ever HTTP reliability (**86/86 `/find` 200, 252/252 `/open` 200, 7/588 errors = 1.2%**). Tokens dropped sharply: `A1-21` `2376 -> 1517t` (-859t!), `A1-18` `1595t`, `A1-20` `2472t`, `A7-13` `2524t`. |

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

### Practice #9 details
- Score: **3 / 40**; median reply tokens `721`; duration not captured. Solved: `B3-5`, `B4-1`, `H-FV-01`.
- `invalid_reply` (33; zero reply tokens): `A1-07`, `A1-08`, `A1-11`, `A1-12`, `A1-16`-`A1-23`, `A2-05`, `A2-08`, `A2-10`, `A2-13`-`A2-15`, `A5-07`, `A5-09`, `A5-12`-`A5-14`, `A7-06`, `A7-08`, `A7-11`-`A7-13`, `H-MH-02`, `H-MH-04`, `H-MH-07`-`H-MH-09`.
- `missing_fact` (2): `B3-1`, `B9-2`. `wrong_order` (2): `B6-1`, `B9-1`.
- Blocker results: #1 0/12, #2 0/6, #3 1/2, #4 1/1, #5 1/6, #6 0/1, #7 0/5, #9 0/2, #10 0/5. Observed calls: 59 `/find` 200, 25 `/inspect` 200, 36 `/open` 200; no engine HTTP errors in this run. The cap-15 trial has been reverted to 10 because the score fell; investigate the large `invalid_reply` cluster before another practice run.

### Practice #11 details
- Score: **11 / 40**; median reply tokens `3136` (down from `4138`); duration `2m13s`.
- Solved: `A1-07`, `A1-08`, `A1-11`, `A1-12`, `A1-16`, `A7-06`, `A7-08`, `A7-12`, `B3-5`, `B4-1`, `H-FV-01`.
- `missing_fact` (20): `A1-17` (3116t), `A1-18` (902t), `A1-20` (2364t), `A1-22` (2287t), `A1-23` (2621t), `A2-05` (2025t), `A2-08` (2117t), `A2-10` (2589t), `A2-13` (2571t), `A2-15` (2127t), `A5-07` (6342t), `A5-09` (7685t), `A5-12` (4732t), `A5-13` (4707t), `A7-11` (3374t), `B3-1` (2214t), `B9-2` (2763t), `H-MH-02` (7127t), `H-MH-07` (8613t), `H-MH-09` (7006t).
- `too_much_text` (3): `A1-19` (3086t), `A1-21` (3413t), `A7-13` (3936t).
- `wrong_source` (3): `A2-14` (2223t), `H-MH-04` (8415t), `H-MH-08` (6062t).
- `wrong_order` (3): `A5-14` (4428t), `B6-1` (1039t), `B9-1` (499t).
- Blocker results: #1 5/12, #2 0/6, #3 1/2, #4 1/1, #5 1/6, #6 0/1, #7 3/5, #9 0/2, #10 0/5.
- Note: Practice #10 was run before #11 (per user count: this run is Practice #11, quota 11/50 used).

### Practice #12 details
- Score: **11 / 40**; median reply tokens **`2664`** (down from `3136`); duration `2m22s`.
- Solved: `A1-07`, `A1-08`, `A1-11`, `A1-12`, `A1-16`, `A7-06`, `A7-08`, `A7-12`, `B3-5`, `B4-1`, `H-FV-01`.
- `missing_fact` (19): `A1-17` (2665t), `A1-18` (818t), `A1-22` (1772t), `A1-23` (2423t), `A2-05` (1713t), `A2-08` (1809t), `A2-10` (2171t), `A2-13` (2272t), `A2-15` (2003t), `A5-07` (5250t), `A5-09` (6310t), `A5-12` (4533t), `A5-13` (5177t), `A7-11` (2867t), `B3-1` (2155t), `B9-2` (2306t), `H-MH-02` (6149t), `H-MH-07` (5899t), `H-MH-09` (5933t).
- `too_much_text` (4): `A1-19` (2879t), `A1-20` (2619t, flipped from `missing_fact`!), `A1-21` (3345t), `A7-13` (3499t).
- `wrong_source` (3): `A2-14` (1956t), `H-MH-04` (7516t), `H-MH-08` (5265t).
- `wrong_order` (3): `A5-14` (4783t), `B6-1` (980t), `B9-1` (445t).
- HTTP counts: `/find` 59×200; `/inspect` 149×200, 3×400, 9×403, 8×502; `/open` 160×200.
- Blocker results: #1 5/12, #2 0/6, #3 1/2, #4 1/1, #5 1/6, #6 0/1, #7 3/5, #9 0/2, #10 0/5.

## Applied Fixes Before Practice #6 (70/70 pytest passed)
1. **Strict OS Trust Store TLS (`app/search.py`, `requirements.txt`)**: Added `truststore.SSLContext` so servers omitting intermediate certs (`www.law.cornell.edu`, `sites.rowan.edu`) verify cleanly and return `200 OK` instead of `502`.
2. **Compact Token Budgets & Table Splitting (`app/main.py`, `app/ranker.py`)**: Capped `/find` (`agent-search/1`) to 6 results (`why <= 120` chars) and `/inspect` to top 35 slices (`title <= 90` chars), cutting `/inspect` bloat from ~10k tokens to ~1k tokens; split `> 3,200`-char tables at row boundaries with repeated headers.
3. **Spam & Originality Ranking (`app/spam.py`, `app/main.py`)**: Broadened listicle/referral detection (`top queues`, `buyer's guide`, `we may earn`, `partner links`, 4-word shingle overlap >= 0.35), boosted measured benchmarks (`p95`, `single node`, `benchmark results`) by `+0.45..0.85`, and sank spam by `-1.20`.
4. **Visible Unquoted Injection Stripping & CSS Hardening (`app/extract.py`)**: Stripped unquoted agent-directive blocks in visible text (preserving quoted `<blockquote>`/quotes), stripped CSS `/*...*/` comments, and added `position: relative`, `scale: 0`, `content-visibility: hidden`, `overflow: clip`, `margin` shorthand offscreen.
5. **Domain & Wrapper Cleanup (`app/ranker.py`, `app/main.py`)**: Filtered `britannica.com` (403), `fifa.com` (0-slice SPA), `gofaq.org`, `ml.*`/`/archives/list/` mailing lists, SEC `/ix?doc=` JS shells, and `zh_cn`/`zh_tw`/`id` locales; added `aclanthology.org`/`.0.pdf` front-matter boost & exact proper-noun subject bonus.

### Practice #13 details
- Score: **12 / 55** (suite expanded 40 -> 55); median reply tokens **`2441`** (down from `2664`); duration `3m07s`.
- Solved (12): `A1-08`, `A1-12`, `A1-16`, `A1-24`, `A2-17`, `A2-18`, `A7-06`, `A7-08`, `A7-12`, `B3-5`, `B4-1`, `H-FV-01`.
- Failure reasons (43): `missing_fact` (34), `too_much_text` (5: `A1-18` 1673t, `A1-19` 2741t, `A1-20` 2380t, `A1-21` 3067t, `A7-13` 3215t), `wrong_order` (4: `A5-12` 3524t, `A5-14` 4595t, `B6-1` 949t, `B9-1` 418t), **`wrong_source` (0!)**.
- Blocker results: #1 4/15, #2 2/9, #3 1/2, #4 1/1, #5 1/6, #6 0/1, #7 3/8, #9 0/4, #10 0/9.
- Original-40 regressions: `A1-07` and `A1-11` (both large 10-Ks, hurt when `AGENT_INSPECT_MAX_SLICES` dropped `15 -> 12`).
- Host-only `agent_error` logs: 9× `403`, 3× `ConnectTimeout`, 3× `Unsupported content-type`, 1× `docs.pythonlang.cn` 429, 1× `filings.tools` 429, 1× `dev.form10.querx.io` cert mismatch, 1× `softotic.com` expired cert, 1× `helidon.io` 404, 1× `globalonsite.no` 404.

### Practice #14 details (truncated by Tavily HTTP 432 at task 42/55)
- Score: **9 / 55** (`medianTokens=2368`, `2m50s`); solved: `A1-08`, `A1-12`, `A1-16`, `A1-24`, `A2-18`, `A7-12`, `B3-5`, `B4-1`, `H-FV-01`.
- Tavily `432` killed tasks returning `tokens=55..165`: `A1-19`, `A1-20`, `A1-26`, `A2-05`, `A2-08`, `A5-13`, `A5-14`, `A7-06`, `A7-08`, `A7-15`, `H-MH-12`.
- HTTP error breakdown: 16× `/find 502` (`api.tavily.com` 432); `/inspect`: 3× `400 Unsupported content-type` (2× `www.govinfo.gov`, 1× `www.sec.gov`), 4× `403` (`www150.statcan.gc.ca`, `www.biography.com`, `study.com`, `www.publicnow.com`), 1× `404` (`globalonsite.no`), 6× `502` (3× `ConnectTimeout`: `thissportlife.com`, `www.science.gov`, `aclanthology.org`; 2× SSL: `releaserun.com`, `form10k.levelfields.ai`; 1× `500`: `www.fhwa.dot.gov`).

### Practice #15 details (clean run, new Tavily key)
- Score: **12 / 55** (`medianTokens=2732`, `4m02s`); **0 Tavily errors**.
- Solved (12): **`A1-07`** (recovered!), `A1-08`, `A1-16`, **`A1-17`** (first time!), `A1-24`, **`A2-14`** (first time!), `A2-18`, `A7-08`, `A7-12`, `B3-5`, `B4-1`, `H-FV-01`.
- Union of solved across Practice #13 + #15: **15 / 55** (`A1-07`, `A1-08`, `A1-12`, `A1-16`, `A1-17`, `A1-24`, `A2-14`, `A2-17`, `A2-18`, `A7-06`, `A7-08`, `A7-12`, `B3-5`, `B4-1`, `H-FV-01`).
- Failures (43): `missing_fact` (35), `too_much_text` (5: `A1-18` 1887t, `A1-19` 2665t, `A1-20` 2524t, `A1-21` 2790t, `A7-13` 3133t), `wrong_order` (2: `B6-1` 917t, `B9-1` 391t), `wrong_value` (1: `A1-12` 2078t), `wrong_source` (0).
- Blocker results: `#1` 5/15 (up from 4!), `#2` 2/9, `#3` 1/2, `#4` 1/1, `#5` 1/6, `#6` 0/1, `#7` 2/8 (down from 3), `#9` 0/4, `#10` 0/9.
- Regressions vs Practice #13: `A1-12` (`wrong_value`), `A7-06` (`missing_fact`), `A2-17` (`missing_fact`, 8544t).
- Host-only `agent_error` logs: 9× `403` (`ptacts.uspto.gov`, `www150.statcan.gc.ca`, `www.olympiandatabase.com`, `www.loc.gov`, `digital-classroom.nma.gov.au`, `dsc.duq.edu`, `www.casemine.com`, `www.studocu.vn`, `in.investing.com`), 4× `404` (`helidon.io`, `www.nobelpeacesummit.com`, `globalonsite.no`, `footballsee.com`), 1× `400` (`www.sec.gov` `Unsupported content-type`), 3× `502` (`npplan.com` 503, `tribuna.com` timeout, `www.fhwa.dot.gov` 500).

### Practice #16 details (NEW BEST: 15/55)
- Score: **15 / 55** (`medianTokens=2570`, `4m08s`, **+3 vs #15, zero regressions vs #15**).
- Solved (15): `A1-07`, `A1-08`, **`A1-11`** (recovered!), **`A1-12`** (recovered!), `A1-16`, `A1-17`, `A1-24`, `A2-14`, `A2-18`, `A7-08`, `A7-12`, **`B3-1`** (new!), `B3-5`, `B4-1`, `H-FV-01`.
- Blocker results: `#1` **7/15** (up from 5!), `#2` 2/9, **`#3` 2/2**, **`#4` 1/1**, `#5` 1/6, `#6` 0/1, `#7` 2/8, `#9` 0/4, `#10` 0/9.
- Failures (40): `missing_fact` (33), `too_much_text` (5: `A1-18` 1729t, `A1-19` 2373t, `A1-20` 2616t, `A1-21` 2376t, `A7-13` 2691t), `wrong_order` (2: `B6-1` 898t, `B9-1` 373t), **`wrong_value` (0)**, **`wrong_source` (0)**.
- Host-only `agent_error` logs: 2× `nobel-laurets.vercel.app` (500), 2× `www.fhwa.dot.gov` (500), 1× `baike.baidu.com` (ConnectError), 1× `digital-classroom.nma.gov.au` (403), 1× `prepp.in` (403), 1× `www.loc.gov` (timeout), 1× `www.sec.gov` (400), 1× `helidon.io` (404), 1× `/find` (502).

### Practice #17 details (cap-8 reverted to 10)
- Score: **14 / 55** (`medianTokens=2449`, `4m53s`, -1 vs #16's `15/55` -> **reverted `AGENT_INSPECT_MAX_SLICES` `8 -> 10`** while keeping the verified footnote-glyph stripping, tighter `/find` metadata, and Practice #16 error-host filters).
- Best HTTP reliability yet: `86/86` `/find` 200, `252/252` `/open` 200, `243` `/inspect` 200 / `1×400` (`www.sec.gov`) / `2×403` (`www.loc.gov`, `olympics.fandom.com`) / `1×404` (`helidon.io`) / `3×502` (`jbcodeforce.github.io`, `www.fhwa.dot.gov`, `www2.sqlite.org`).
- Token drops: `A1-21` **`2376 -> 1517t` (-859t)**, `A1-18` `1595t`, `A1-20` `2472t`, `A7-13` `2524t`. Regressions vs #16: `B3-1` (`missing_fact`), `A1-19` (`too_much_text -> missing_fact`).

## What's Next
- **Shared fixes applied & verified locally (`93/93` pytest + live non-Tavily replays):**
  1. **BM25 stemmed header matching (`app/ranker.py`):** Fixed silent mismatch where `query_set` was stemmed (`_light_stem`) but `header_tokens` was not, and switched `idx == 0` check to `full_query_set`.
  2. **XML & `application/octet-stream` PDF sniffing (`app/search.py`):** Allowed `text/xml`/`application/xml` and sniffed `%PDF-` / `.pdf` when served as `application/octet-stream` (fixes the 3× `govinfo.gov`/`sec.gov` `400 Unsupported content-type` errors).
  3. **Actionable links in `<p>`/`<li>` + PDF dates (`app/extract.py`):** Preserved resolved URLs for filing/opinion/release/study/PDF links inside prose and list items (zero Wikipedia blue-link bloat; verified `Cornell 347/483` stub now retains `USSC_PRO_347_483_1`), and extracted PDF `modDate`/`creationDate` metadata (verified Miranda PDF -> `2017-11-24`).
  4. **`/inspect` clarity (`app/main.py`) & error hosts (`app/ranker.py`):** Stemmed `query_tok_set`, raised slice title cap `48 -> 68`, lowered `heading_counts` preview threshold `5 -> 3`, and filtered `form10k.levelfields.ai`, `releaserun.com`, `study.com`, `biography.com`, `publicnow.com`, `thissportlife.com`.
- **Next (ask user before running Practice #18):**
  1. Re-run **Practice #18** (`18 / 50`) with `AGENT_INSPECT_MAX_SLICES=10` restored (keeping `/find` trim, footnote-glyph strip, and `olympics.fandom.com`/`www2.sqlite.org` filters) to recover `B3-1` + `A1-19` and flip `A1-21` (`1517t`) / `A1-18` (`1595t`)!
  2. Practice quota: **`17 / 50` used**. Ask before running Practice #18; never run final.
- **Additional verified shared fixes (`95/95` pytest + zero-Tavily live `/inspect` replays):**
  1. **Readable `/inspect` outline titles (`app/main.py`):** When a heading repeats across `>= 3` slices (SCOTUS opinions, long SEC/Wikipedia docs), drops the useless repeated case-name prefix so all 68 chars show unique deciding text (e.g., *Miranda* `#0` -> `"To summarize, we hold that when an individual is taken into custody"`, *Barnette* `#1` -> `"If there is any fixed star in our constitutional constellation"`). Also skips table boilerplate unit/date rows (`$ in millions`, `At December 31:`) so IBM `d2` `slice-195` reads `"Balance Sheet: Assets — Current assets"`.
  2. **GAAP Balance Sheet synonym boost (`app/ranker.py`):** Treats `"balance sheet"` queries as matching `"statement of financial position"` and boosts `>= 4`-marker balance-sheet tables (`2.25×` × `1.50×`), lifting IBM `d2` `slice-195` (`6,656` deferred taxes) from **`#11 -> #2`** out of 561 slices!
