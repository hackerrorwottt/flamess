# Benchmark Progress Log

## Practice Quota & API Tracking
- **Benchmark practice runs used:** 13 / 50 (`TEAM_NAME=CodeTitans`, `MODE=practice`, final window NOT touched). Next new run is **14 / 50**.
- **Benchmark Gemini usage:** 0 calls on `/find`, `/inspect`, `/open` (no Gemini rate-limit impact during benchmark runs).
- **Latest practice run (Practice #13, `7368fd9`):** `12 / 55` (benchmark expanded from 40 -> 55 tasks!), **`medianTokens=2441`** (**-41% vs #8's `4138`**!), `3m07s`, **`wrong_source: 0`**, **b2 legal `0/6 -> 2/9`** (`A2-17`, `A2-18` solved!). HTTP: 86 `/find` 200, 228 `/inspect` 200 / 3×400 / 9×403 / 2×404 / 8×502, 238 `/open` 200.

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

## What's Next
- **Deep debugging completed after Practice #12 (`11/40`, `medianTokens=2664`, -36% vs #8).** Practice quota still **`12 / 50` used** (no new run spent during debugging!).
- **Major root causes fixed & verified locally (87/87 pytest + live `/find` -> `/inspect` -> `/open` replays):**
  1. **Primary Legal (`b2` was `0/6`):** Proved live that `caselaw.findlaw.com`, `openjurist.org`, and `supreme.justia.com` return `403` Cloudflare, `oyez.org` returns a 1.7 KB empty SPA shell, and `courtlistener.com` returns `202` empty — removed `caselaw.findlaw.com`/`oyez.org` from `OFFICIAL_DOMAINS` and added `search_primary_legal` (Cornell LII U.S. reporter URLs including consolidated `USSC_PRO_...` stub resolution + Wikisource full texts skipping disambiguation/`/Concurrence`/`/Dissent`). Verified **4/4 live SCOTUS opinions hit rank `#0` with exact backing text** (`Brown 347/483` `slice-19` 211t, `Miranda 384/436` `slice-71` 372t, `Barnette 319/624` `slice-31` 250t, `Gideon 372/335` `slice-14` 609t).
  2. **Case-name mismatch penalty:** Demotes later `supremecourt.gov`/`uscourts.gov` opinions with a different `<PartyA> v. <PartyB>` title that merely cite the queried landmark case.
  3. **SEC EDGAR accession year & Exhibit 13 links (`A1-17`, `A7-11`):** Parsed accession-number filing years when filename lacks `YYYYMMDD` (demotes 2019 `ex-13` below 2023 10-K) and preserved `ex-13`/`_d2.htm`/Exhibit 13 hyperlinks in `>60`-row tables. Verified `ibm-20231231.htm` keeps `ibm-20231231_d2.htm`, and `slice-195` (`6,656` deferred taxes, 796t) ranks `#1`.
  4. **Wikipedia & data tables (`A1-19`, `A1-20`, `A1-21`, `A1-22`, `A7-13`):** Stripped `<sup class="reference">[N]</sup>`, filtered `Template:` namespace, added table/filler stopwords (`standings`, `rankings`, `final`, etc.) to `WIKI_STOPWORDS`, added BM25 light stemming + single-doc title downweighting, multi-column table boost (`slice-23` `State rankings` and `slice-6` `Medal table` now rank `#0`), and lowered `AGENT_INSPECT_MAX_SLICES` to `12` (`title<=60`, `why<=36` on `/find`).
  5. **Anti-spam guard (`B6-1`):** Blocked `"we tested"` / `<pre>` from rescuing listicle/affiliate spam into `is_original=True`, while excluding `OFFICIAL_DOMAINS` from the duplicate-listicle check so mirrors copying SEC filings never penalize SEC.
  6. **Privacy-safe host-only logging:** Logs `(path, status, code, host)` on `AgentSearchError` (no query strings, cookies, tokens, or handles) so Practice #13 immediately reveals any remaining 400/403/502 hosts.
  7. **Blocker #5 (`A5-*` releases) & URL cleanup (`88/88` pytest + live `/find` replay):** Skipping `search_wikipedia` on `release`/`newest`/`latest`/`changelog`/`lts` queries removed `Burmese_pythons_in_Florida`, `Celebs_Go_Dating`, `Killing_of_Michelle_Go`, `Ruby_Franke`, `Pokémon_Omega_Ruby`, and `Information_schema` — lifting `devguide.python.org/versions`, `go.dev/doc/devel/release`, `ruby-lang.org/en/downloads/releases`, `sqlite.org/chronology.html`, and `djangoproject.com/download` all cleanly to **`[0]`**. Added `linkedin.com` to wrapper hosts, collapsed duplicate `//` slashes in canonical URLs, URL-decoded dedup keys (removes `Django_(web_framework)` vs `%28`/`%29` duplicates), penalized `/oldnews`/`/archive/` on freshness queries, and gated Wikipedia's `+0.35` official sort bonus on `title_url_overlap_count >= 1`.
- **Next:** Run **Practice #13** when ready, inspect the score jump and host-only `agent_error` logs, then target remaining `H-MH-*` (multi-hop) and `B3-1`/`B6-1`/`B9-1`/`B9-2`. Keep secrets and run handles private; never run the final.
