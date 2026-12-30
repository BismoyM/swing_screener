# AGENTS.md — Shared Context for AI Agents

This file is the handoff protocol between **GitHub Copilot CLI** and **Claude** (Anthropic).
Both agents read this before starting any task.

> **Note:** This entire project was originally written by Claude. Claude has deep architectural
> context and is the primary reviewer. Copilot CLI handles implementation, commits, and test runs.

---

## Project Snapshot

| Field | Value |
|-------|-------|
| Repo | `github.com/BismoyM/swing_screener` (private) |
| Stack | Python 3.9, Streamlit 1.50.0, SQLite, yfinance, pandas |
| Capital | ₹3,00,000 · max 5 positions · 1% risk/trade |
| Test suite | `python3 -m pytest tests/ -v` — must stay at 212/212 |
| Branch policy | **Never commit directly to `main`** — always use feature branches |

---

## Architecture (4 tiers, strict downward imports only)

```
Presentation  →  dashboard.py · automate.py · morning_brief.py
Decision      →  decision_engine.py · plan_engine.py · entry_report.py · eod_report.py · weekly_review.py
Analysis      →  opportunity_finder.py · exit_signals.py · holdings_advisor.py · breadth.py · screener.py
Data          →  journal.py · fetch.py · regime.py · technical.py · drawdown.py · ipo.py · learning.py
```

**Rules both agents must follow:**
- `dashboard.py` — presentation only, no business logic
- `morning_brief.py` — coordinator only (ADR-011)
- New logic → new focused module, never into the coordinator
- Python 3.9: no `X | Y` union syntax in runtime code, no `match`/`case`
- Never hardcode `300_000`, `5`, `3_000` — always import from `config`
- All `@st.cache_data` imports must be inside the function body (circular import guard)

---

## Agent Roles

| Agent | Role | Best for |
|-------|------|----------|
| **Claude** | Original author · Architect · Lead reviewer | Architecture decisions, deep review, subtle logic bugs, API design, explaining intent |
| **Copilot CLI** | Implementer · Committer | Writing code, fixing bugs, running tests, creating branches/PRs, file edits |

**Division of labour:**
- Claude designs the solution and reviews the diff
- Copilot CLI writes the code and verifies it passes tests
- Owner relays messages between the two via copy-paste

---

## Workflow Protocol

```
1. Owner describes task to Copilot CLI (or Claude creates a design)
2. Copilot CLI: creates feature branch → implements → runs tests (212/212) → pushes
3. Owner pastes the diff or branch link to Claude:
       "Claude, please review: github.com/BismoyM/swing_screener/compare/feature/X"
4. Claude: reviews diff against its architectural knowledge, returns findings
5. Owner pastes Claude's feedback to Copilot CLI: "Address these comments"
6. Copilot CLI: fixes on same branch → pushes → updates AGENTS.md handoff log
7. Repeat steps 3–6 until Claude is satisfied
8. Owner merges PR to main
```

**Prompt templates for the owner:**

*Asking Claude to review a Copilot CLI PR:*
```
Please review this PR to swing_screener:
[paste diff or URL]

Context: This was implemented by Copilot CLI based on the bug list in BUG_REPORT.md.
You built this project originally, so you have full architectural context.
Focus on: correctness, edge cases, architecture violations, anything that looks wrong.
Return: a numbered list of issues with severity (MUST FIX / SHOULD FIX / OK).
```

*Asking Copilot CLI to implement a Claude design:*
```
Claude has reviewed and designed this fix. Please implement it on a feature branch,
run all tests, and push. Here is Claude's specification:
[paste Claude's design]
```

---

## Current State

| What | Detail |
|------|--------|
| Open journal trades | 1 — INDOMIM (IPO, listing ~Aug 4–5, ID=7) |
| Long-term holdings | 8 — ANANTRAJ, AZAD, PARAS, RADICO, RELIANCE, BSE, HFCL, COALINDIA |
| Holdings deployed | ₹1,86,248 (sum of `notify.HOLDINGS_META` allocated values) |
| Last audit | 2026-07-29 — see `BUG_REPORT.md`, `CODE_AUDIT.md` |
| Last fix commits | `15f41fc` (11 bugs) · `86205fb` (Codex MUST FIX items) |

---

## Known Remaining Issues (not yet fixed)

See `BUG_REPORT.md` and `REVIEW_ACTION_ITEMS.md` for full detail.

**MUST FIX remaining:**
| ID | File | Issue |
|----|------|-------|
| — | `universe.py`, `config.py` | Cache readers don't validate `cache_version` — accept stale data silently |

**SHOULD FIX:**
| ID | File | Issue |
|----|------|-------|
| DB5 | `holdings_advisor.py` | Imports from `notify.py` (analysis → delivery tier violation) |
| DB6 | `dashboard.py` | Screener uses lightweight `opportunity_finder` vs full `screener.py` in email |
| DB9 | `dashboard.py` | Capital allocation computed twice with different TTLs |
| H2 | `risk.py` | Division by zero when `capital == 0` |
| H3 | `technical.py` | `crossover_detected` crashes on empty DataFrame |
| M3 | Multiple | Timezone naive vs UTC inconsistency |
| — | Multiple | No regression tests for any of the verified fixes |

---

## Operational Traps — read this BEFORE debugging

Each of these has cost multiple hours and produced a *confidently wrong* answer at
least once. They are listed because none of them announce themselves as errors.

**1. `HOME` decides which data and which database you are reading.**
The systemd units and the crontab both set `HOME=/root/Bismoy_new/bismoy`; an
interactive shell defaults to `/root`. Cache dirs and DB paths are built from
`expanduser("~")`, so running repo code from a plain shell silently reads a
*different, usually empty* dataset — it does not error, it just returns fast and
wrong. A collector that truly takes 206 s measured 9 s this way, and an entire
empty `intraday_paper_trading.db` was created under `/root` before anyone noticed.
Always run repo code as `HOME=/root/Bismoy_new/bismoy ./venv/bin/python3 ...`.
`intraday_paper_engine.ensure_db()` now warns loudly on stderr when it is about to
create a new empty DB while the real one sits beside the repo, so this fails
visibly rather than silently — but it cannot catch every wrong-HOME read.

**2. "curl works but Python hangs" always means IPv6, not TLS.**
DNS returns AAAA first for some providers while IPv6 egress black-holes. curl
survives via Happy Eyeballs; Python takes the first address and blocks to timeout.
It surfaces as a *TLS* error (`_ssl.c:1130 handshake operation timed out`) or a
`ReadTimeout`, which sends you hunting the wrong layer. Fixed in-repo by
`net_compat.prefer_ipv4()`, applied from `config.py`. Do not "fix" this in
`/etc/gai.conf` only — that is not version-controlled and dies on a rebuild.

**3. Never re-derive entry-time geometry from a tunable global.**
`stop_loss` is mutated by the trailing ratchet, so `(entry_price - stop_loss)`
after the fact is **circular**: winners trail into profit and therefore appear to
have had tiny or negative stops. Bucketing on it produced a fictitious
"67.7% win rate" cohort. R was also reconstructed as `(target-entry)/TARGET_RR`,
and because `TARGET_RR` was retuned 1.5 → 2.2, every position opened under the old
value had R understated by ~32%. Use the persisted `initial_stop_loss`; it is
written once at entry and must never be rewritten. Tests:
`tests/test_entry_geometry_and_net.py`.

**4. `intraday_log_<date>.json` is a scan/alert log, NOT a trade log.**
It holds ticker/price/vol_ratio for things that were *looked at*. The only
authoritative record of what was actually traded is `id_positions` in
`intraday_paper_trading.db`. Analysing the JSON answers a different question than
the one you are asking.

**5. Validate any performance split across both halves of the sample.**
Intraday n is small (~130 closed trades). Every finding acted on so far was first
checked for consistency in the first *and* second half; several plausible splits
did not survive that check.

**6. A tunable's value in source may not be the value in force.**
`apply_engine.py` (loop 5) can override a whitelisted intraday tunable via
`~/intraday_overrides.json`. If a gate behaves unlike the literal in
`intraday_paper_runner.py`, run `python3 intraday_overrides.py` *first* — it
prints every active override, who set it, when, and why. `rm
~/intraday_overrides.json` restores source defaults exactly.

**7. A read-only reader cannot run its own migration.**
`learning_engine.load_closed_trades()` opens the book read-only and wraps the
query in `except sqlite3.Error: rows = []`. Naming a not-yet-migrated column
there raises `OperationalError`, which that handler quietly converts into
*"there are no trades"* — the learning engine goes blind rather than erroring.
Optional columns must be probed with `PRAGMA table_info` and defaulted. The same
shape exists in any reader with a broad `sqlite3.Error` catch.

**8. Module-level path constants bind at import, not at call.**
`OVERRIDES_PATH`/`STATE_PATH` etc. are derived from `HOME` at import time. Using
them as *default argument values* (`def load(path=OVERRIDES_PATH)`) freezes them
at definition, so monkeypatching the module attribute silently has no effect and
the code keeps using the original path. Take `path: Optional[str] = None` and
resolve `path = path or CONST` in the body. This is the same capture-at-
definition-time failure mode as trap 3's `TARGET_RR`.

**9. Automation that can only remove will eventually remove everything.**
Any auto-tuning lane needs a way to be proven wrong. Loop 5 originally had only
a de-risk lane and did not persist declined candidates, so an exclusion could
never generate the evidence that would reverse it — it looked "finished" after
one change and would have shrunk the system indefinitely. If you add a new
automated gate, add the counterfactual record at the same time (see
`shadow_book.py`), and check `python3 shadow_book.py` before concluding a setup
is genuinely bad rather than merely excluded.

**10. A green test suite can hide a feed-shaped bug in the fixture.**
`shadow_book` scored 0 of 90 recorded declines for two weeks while 20 tests
passed. The live feed stamps 15m bars in **UTC** (09:15 IST arrives as
`03:45+00:00`); decision timestamps are naive IST. `replace(tzinfo=None)`
therefore compared 09:45 UTC against 10:50 IST and classified *every* bar of
the session as pre-decision, so the counterfactual lane recorded forever and
concluded nothing -- the ratchet of trap 9, reincarnated one layer down. The
fixture built naive timestamps, so it could never reproduce it. Normalise with
`_to_ist_naive()` (which uses `ist.IST`), and when a fixture stands in for a
feed, make it carry the feed's timezone. This is AGENTS.md's known `M3`.

**11. Per-trade averages lie about anything that changes the trade count.**
`apply_engine.check_rollbacks` compared *avg net per trade* before and after a
change. `MAX_TRADES_PER_DAY`, `MAX_CONCURRENT`, `DEPRIORITISED_SETUPS` and
`REGIME_BLOCKED` all change how many trades the book takes, so that metric
conflates "each trade got worse" with "we take fewer trades" -- and on
2026-10-02 it reverted the cap on exactly that confusion, restoring a 4th daily
entry into a book with no gross edge. Use `_net_per_session()`; it is invariant
to trade count. Legacy state records without `baseline_net_per_session` fall
back to the old metric so they still resolve.

**12. A paper book that polls is a paper book that cheats.**
Any exit rule compared against a *snapshot* price silently ignores everything
between two polls. On a 15-minute cron that let intraday positions trade
through their stops and recover for free, inventing **₹71/trade** — more than
the entire charge floor — and converting a losing strategy into a winning-
looking one. Resolve stops and targets against the **bar range** since the last
check, give the stop the tie when one bar straddles both, and fill at the stop
level rather than at the LTP. `shadow_book._simulate` and
`regime_exit_impact.py` already did this; when two lanes grade the same event
with different strictness, every cross-lane comparison between them is
contaminated. Before trusting any "declined trades did worse" result, check
that both sides use the same ruler.

**13. The daily candle index is provider-dependent and can be off by a day.**
`market_data.get_candles(sym, "1d", days=N)` returns a **tz-aware UTC** index for
some N and a **tz-naive** index for others, because the Angel and yfinance paths
stamp differently. Confirmed on E2E, same symbol, same close (723.30):
`days=60` -> `Timestamp('2026-10-06 18:30:00+0000', tz='UTC')`,
`days=120` -> `Timestamp('2026-10-07 00:00:00')`. Those are the *same instant* --
18:30 UTC is 00:00 IST the next day -- labelled a calendar day apart. So any
`str(idx)[:10]`, `idx.date()` or `idx.strftime("%Y-%m-%d")` on a daily bar
silently yields the wrong session, intermittently, depending on the lookback
window the caller happened to request. Normalise through `ist.IST` before
deriving a date, exactly as for 15m bars (trap 10). Known consumers that key by
day include `regime_snapshot.py:208`, `opportunity_finder.py:211`,
`intraday_alert.py:339`, `phase7_strategy_championship.py:718` and
`strategy_comparator.py:288` -- unaudited as of this writing.

**14. `batch_pretrade.py` hides "symbol not found" behind a normal verdict.**
When `_fetch_stock_data` returns None (bad ticker, delisted, provider miss) the
code does `warns += 4` and appends `'No price data'` -- **warnings, not fails**.
Two consequences. First, the verdict is still computed and rendered like any
other: in BEAR regime the regime fail makes it `NO-GO`, in BULL it comes out
`CAUTION`. It can never be `GO` (GO needs `warns <= 1`, a missing symbol carries
at least 5), so there is no false-entry path -- but `CAUTION` on a ticker that
does not exist reads as "analysed, proceed carefully". Second and worse, the
results table prints exactly **one** note:
`key_note = vol_note or r['notes'][0]`. `'No price data'` is appended last and
is not a Vol note, so it is silently dropped. Observed live: `TDPOWER` (a typo
for `TDPOWERSYS`) rendered as `NO-GO ... BEAR regime` with dashes in every
indicator column and no hint the symbol was never resolved. Treat an all-dash
indicator row as "no data", never as a rejection. Not fixed here -- entry-path
tooling, flagged only.

**15. `trades.stop_loss = 0.0` is a deliberate sentinel, not missing data.**
`stop_loss` is `NOT NULL`, so a position the user reports verbally -- with no
stop ever set -- cannot be recorded without putting *something* in the column.
Do **not** invent a plausible level, and do **not** copy `entry_price` into it
for an **open** row: `exit_signals.py:177` fires on `price <= stop`, so a
stop parked at or near entry manufactures a false `STOP HIT` the moment price
dips, which is exactly the fabricated-signal bug that `holdings_monitor_v2.py`
exists to avoid. `0.0` is used instead because price can never fall to or below
it, so it is inert; nothing in the non-venv tree divides by `stop_loss`
(checked), so it is also arithmetically safe. Always pair it with
`risk_taken = 0.0` and `r_multiple = NULL` so no fake R-multiple enters the
learning set, and state the convention explicitly in `setup_notes`. Live
example: `id 24 TDPOWERSYS`. Verified inert -- that row reports `WATCH`, not
`STOP HIT`, at ₹718.65. Closed rows may use `stop_loss = entry_price` instead
(precedent: `id 22 E2E`) since no signal can fire on a closed trade.

**Full-suite baseline (2026-11-04):** `2066 passed, 1 failed` -- the failure is
`tests/test_outcome_engine.py::test_store_hit40_roundtrip_and_migration`
(SQLite `OperationalError`), pre-existing and unrelated. Anything beyond that
one failure was introduced by your change.

---

## Handoff Log

### Entry format
```
### [DATE] · [FROM] → [TO] · Task: <title>
Branch: feature/<name> | PR: #N | Status: In Progress / Review Requested / Merged
Summary: <one paragraph>
Open questions: <numbered list or "none">
```

---

### 2026-11-04 (evening) · Claude · Task: Owner's decisions implemented ("do whatever you think is best")
Branch: feature/strategy-research-p5-portfolio (commit bec4d1f, local, not pushed) | PR: none | Status: Implemented, reviewed, committed

1. **Intraday paper entries OFF** (`intraday_paper_runner.ENTRIES_ENABLED = False`; exits still run). The 4
   `intraday_v2.py build_universe` crons are commented "# PAUSED 2026-11-04", the 2 `intraday_v3.py` shadow crons
   "# STOPPED 2026-11-04" (v3 ropen+ refuted, note added to intraday_v3.py + its STRATEGY.md). The terminal's Intraday
   page shows status "paused" with the reason (`live_bridge._v2_entries_enabled()` reads the runner source).
   First and last live v2 day (2026-11-04): BHEL +Rs352, KFINTECH stop -Rs1,666 -- all plumbing worked.
2. **Momentum book** (`momentum_lab/momentum_paper.py`): capital Rs1L (P5's momentum half; real ledger rebased with
   the new `rebase --capital` command, which refuses once the book has traded; Rs10L original backed up as
   ~/momentum_paper_trading.db.bak-20261104_192723); idle cash earns `LIQUID_YIELD` 6%/yr via `accrue_interest()`
   at every rebalance run (logged as INTEREST fills; clock started 2026-11-04). 200-DMA filter KEPT (pre-registered
   round-4 outcome; dropping it for a smaller allocation is the alternative).
3. **Condor book** (`vrp_lab/vrp_paper.py`): P5 margin sizing -- capital = Rs1L sleeve (+ closed condor P&L) +
   the momentum book's cash when it holds no stocks and the condor expires this month; lots = 7.5% risk of that
   capital, capped by the conservative peak margin (`margin_peak`: wing width x units + 2% notional per short leg,
   +2% more per short leg on expiry day from 2024-11-20); a signal is SKIPPED if one lot does not fit (since Nov-2024
   one BANKNIFTY lot needs ~Rs1.45-1.8L, so it trades only in momentum-cash months). Live check: Nov-2026 expiry sees
   Rs1.9L capital (Rs1L + 90% of the momentum cash; momentum RISK_OFF for Nov), a Dec expiry Rs1L.
**Adversarial review** (workflow wf_ce627155-400, 3 lenses + skeptics; notes in research_lab/review_20261104/):
5 confirmed (all low), 5 rejected. Fixed: momentum idle cash now counts as condor margin after a 10% liquid-fund
collateral haircut (it also earns the 6% yield -- no double use); frozen momentum holdings no longer block the idle
cash; the paused Intraday page shows the last decision's fills as BOUGHT with P&L (unfilled old picks "OLD PICK",
neutral); `rebase` stores `capital` (status return) and restarts the interest clock. DOCUMENTED DEVIATION: the P5
50/50 split is not restored each January (no decision changes until the total passes ~Rs2.9L). Sizing is now the
pure `vrp_paper.p5_lots()`.
Tests: vrp 25 (fixture isolates MOMENTUM_DB, lifts CONDOR_CAPITAL), momentum 15, +1 plumbing (entries-off on the v2
path), new tests/test_live_bridge_intraday.py (2); 15/15 behaviour mutations killed. Full suite 2066 passed + the 1
known pre-existing failure (+19 vs yesterday are tests/test_intraday_v3.py, written by another session at 02:01).
**As-coded backtest** (`research_lab/round3/portfolio_as_coded/as_coded_p5.py orig|coded`; reuses run_all.py's
definitions, patches yield = momentum idle cash only, 10% haircut, no January restore). Last 3 years (Rs2L at
31-Oct-2023 -> Sep-2026): as coded Rs3.49L (21.1%/yr, 103 trades 64% won, 6 losing months, worst -3.6% Jul-2025,
max DD -7.0% month-end / -8.9% daily) vs researched P5 Rs3.40L (19.9%/yr, 106 trades 64% won, same 6 losing months,
max DD -5.7% / -7.8%). The deviation does bite: 8 condor entry days on 4 expiries (May/Jun/Nov-2025, Jan-2026) are
skipped (sleeve ~Rs1.20L vs Rs1.45-1.82L for one lot while momentum is invested); momentum keeping its gains more
than paid for it in this window -- luck of the window, not an edge. 29/35 months "positive" but 8 of them are
interest-only cash months. Calendar years on Rs2L: 2.82L / 2.46L / 2.82L / 2.54L / 2.19L / 2.16L (2021..2026-Sep).
Same window the mix was picked on -> in-sample; forward estimate stays high single digits to low teens %/yr.
Smoke run 2026-11-04 21:07: `momentum_paper.py status` (cash Rs1L, Nov RISK_OFF) and `vrp_paper.py status` (no
condors; next BANKNIFTY expiry window ~16-20 Nov) both run clean.
Why months are idle (`portfolio_as_coded/why_no_trade.py`, replays the engine's entry checks): momentum is in cash
exactly when NIFTY < its 200-day average on the rebalance day (35/35 months agree; 11 cash months). Condor, monthly-
only era (Nov-2024 on, 22 expiries): 4 traded, 4 skipped for margin (sleeve Rs1.20L vs Rs1.45-1.82L per lot while
momentum is invested), 14 failed the VRP gate (best IV-RV under 5 pts; often negative right after falls). Weekly
era: 18 of 54 expiries traded, 36 failed the gate. Zero-trade months = momentum in cash AND gate failed; Sep-2026
"no expiry" is the options-data end (2026-09-18). Options round 5 (>=70% win AND >=10%/yr) launched as workflow
`options-r5-high-winrate` -> research_lab/options_r5/.

---

### 2026-11-04 · Claude · Task: 4-year test of every intraday idea (owner: "70% win rate, what does Rs2L become per year")
Branch: none (working tree) | PR: none | Status: Research, in progress (round 2 + vault pending)

**Data.** research_lab/intraday_3y/fetch_hist.py pulled Angel FIVE_MINUTE history for the NIFTY 500 list + NIFTY
2022-10..2026-11 (segments A/B, ~9,500 requests, 1.2 s spacing, zero throttling overnight). Angel history is
split/bonus ADJUSTED as of the fetch date (probe.py) and reaches back to at least 2018. `kit.py` = shared research
kit: memory-mapped float32 panel (panel4y/, 1,010 days x 498 symbols), `sim()` (stop wins ties, gap fills, limit
entries via target_from_next), MIS + delivery costs, `daily()`; its self-test reproduces the selective-strength
research trades exactly (92, +Rs43,349). Survivorship caveat: universe = TODAY's NIFTY 500 list.
**Results (net after charges + 0.03%/side; Rs2L per decision, not compounded):**
- LIVE selective strength (intraday_v2): 661 trades, 45.7% win, +Rs30.5k in 4 years (PF 1.04, t 0.36, max DD
  -Rs1.37L); Nov-Oct years: +60.4k, +3.0k, **-65.6k**, +32.2k. Works only in rising markets.
- Pre-registered 70% search (prereg_win70.json, win70.py, 408 configs, DEV 2022-11..2024-10, HOLDOUT
  2024-11..2026-02): every pick lost on HOLDOUT (win-rate pick 75.4% -> 60.2% win, -Rs49k; max-net pick +144k ->
  -97k). Win rate is engineerable with 1xATR targets; profit is not.
- 5 research agents (agents/<family>/, workflow wf_76e21013-55b): pullback-in-strength, ORB, oversold bounce,
  overnight momentum all FAIL out of sample; short weakness on down days passed HOLDOUT narrowly (70% win, +7.4k,
  t 0.27) and its verifier REFUTED it (random shorts with the same exits win 67%; fails at 0.06%/side, without top
  3 trades, with 5-min-late entry).
- intraday_v3 "ropen+" (the old 74.6%-win shadow candidate): replicated on its own window (250 trades, 70.8%,
  +43.2k) but over 4 years 1,978 trades, 61.5% win, **-Rs3.35 lakh** (v3_4y.py). Its shadow cron can be retired.
- Monthly momentum rotation (momentum_paper.py rules) on the survivorship-free F&O panel, split-adjusted
  (momentum_monthly.py; the raw panel shows MCX's 1:5 split as -80%): Rs2L per calendar year -> 2.05L (2022
  Feb-Dec), 3.09L, 2.60L, 2.48L, 1.95L (2026 to Sep, mostly cash); compounded Rs2L -> ~Rs4.98L vs NIFTY ~+35%;
  picks win ~60% (71% in 2023). The only strategy with real out-of-sample profit so far.
**Round 2 (workflow wf_8432f09f-e1f, agents/r2_*):** swing RSI(2) pullback in uptrends (confirmation 2024-26:
61.7% win, -Rs32.9k; avg loss 2.1x avg win; random entries win 61%), market-neutral intraday L/S (-Rs75.8k; the
spread itself flips sign), regime-switching L/S (-Rs24.2k; one Adani short = 61% of 4-year net) -- all FAIL their
own pre-registered confirmation, so none goes to the sealed vault (segment V, 2019-10..2022-09: fetch COMPLETE
2026-11-04 18:07, 499 symbols, still unopened -- export with backtest_3y-style build + kit.export only for a frozen candidate).
**VRP-gated BANKNIFTY iron condor** (vrp_lab, paper engine sizing Rs15k max loss/condor): 109 trades 2021..2026-09,
82.6% win, +Rs1.76L; every calendar year positive (2021 +37.0k, 2022 +63.1k, 2023 +18.0k, 2024 +36.4k, 2025 +9.0k,
2026 YTD +12.4k) -- the only strategy meeting the owner's >=70% win bar with profit, but only 3-4 trades/year since
BANKNIFTY went monthly-expiry-only (late 2024).
**Round 3 (workflow wf_0a967ba0-16b, research_lab/round3/):** NIFTY weekly VRP condor FAILS (0/77 IS configs pass; pick
-Rs87k OOS; VRP level unrelated to condor P&L). BANKNIFTY condor on MONTHLY expiries (today's instrument): 73-92% win but
only ~2-4%/yr on Rs2L, ~6 trades/yr, 2 losing years of 6, ~Rs1.45-1.8L expiry-day margin per lot -- its strong record was a
weekly-expiry artefact. Momentum on 2010-26 Yahoo data: reproduced exactly by 2 verifiers but PLAUSIBLE only -- the 2010-20
"27%/yr" is survivorship (2021-26 F&O list); point-in-time top-100/150/200 by traded value gives 14-22%/yr vs NIFTY TRI ~11.5%,
t 0.5-1.6; month-end rebalance is the luckiest of 21 offsets for top-100 (median offset trails the index). Portfolio P5
(Rs1L momentum + Rs1L condor margin, idle momentum cash backs condors): every year 2021-26 positive (2.82L, 2.44L, 2.81L,
2.54L, 2.18L, 2.12L YTD), 66% trades won, last 3y Rs2L -> 3.40L; forward estimate high single digits to low teens %/yr.
Open questions: the owner has not yet decided whether to switch off the live v2 paper entries (4-year test says
expect losses). **Round 4 (workflow wf_1b57a224-6ef, research_lab/round4/, both studies reproduced by 2 verifiers):**
(a) timing: on PIT top-150 the live rule makes 14.5-21.6%/yr depending only on the rebalance day (median 17.9%, month-end
20.6%); ~20-30% of the month-end edge is luck and the best day does not persist. K=4 tranching removes the luck but earns the
average day; pre-registered outcome KEEP single month-end (near-tie; at Rs2L tranching adds ~Rs1.3-2.5k/yr DP charges and
unbuyable names). Expect ~+3-5 pts/yr over NIFTY TR, not +9.5. (b) crash overlays: none cuts drawdown cheaply; keep code
unchanged. The 200-DMA filter costs ~3-4 pts/yr on month-end (verifier: 7-9 pts/yr luck-free, t 2.5-2.9; a smaller
allocation gives the same drawdown cheaper); only F&O 2021-26 favours it -- owner's risk-appetite call. Cheap win: model a
liquid-fund yield (~6%) on risk-off cash (+~2 pts/yr; 2019-26 positive months 49% -> 71%).

---

### 2026-11-03 (later) · Claude · Task: Intraday v2 -> "selective strength" (paper, live from 2026-11-04)
Branch: none (working tree) | PR: none | Status: Implemented, uncommitted

Owner: "intraday u must fix today" after early strength lost on fresh data. A pre-registered, far more
selective variant (research_lab/intraday2_selective_strength: prereg.json, config locked in lock.json
BEFORE the fresh data was loaded) now runs in `intraday_v2.py`: one decision at 10:30 on the 10:25 bar
close, only if NIFTY is up since its prior close; RS (return since the prior session's last 5-min close
minus NIFTY's) >= 4%; RVOL (09:15-10:25 volume / 10-session average for the same window, sessions with
>= 8 of 15 bars, >= 5 sessions) >= 3; guards |gap| < 20%, day return < 18%, decision bar H > L; buy the
top 2 by RS (no substitute if one cannot trade); Rs1.98L split over the picks (cash permitting); stop
3x ATR% capped at 5%; no target, no ratchet; exit 15:15.
Evidence: IS (Angel, Mar-Sep) 92 trades PF 1.63 +Rs43.3k, gross 59 bps/trade (costs ~14 bps are not
binding); FRESH (Yahoo, Sep 21-Nov 2, run once) 18 trades PF 2.26 +Rs14.2k. Look-ahead audit clean,
5-min-late entry still positive, 22/22 perturbations positive. **Skeptic caveats (why it is an
experiment):** fresh t = 1.32 over 11 trade days; dropping the best 4 fresh trades erases the profit;
the NIFTY-up gate is not independent evidence -- in IS it did not matter (ungated +Rs81.3k) and the
parent rule's already-seen fresh losses sat on NIFTY-down days, so the fresh window was partly reused
(ungated fresh: +Rs2.8k, t 0.16). Hence every decision, including the would-have picks on gate-closed
days, is appended to `~/intraday_v2_decisions.jsonl` so the gate can be judged on new data.
**Live = research, verified:** research_lab/intraday2_selective_strength/live_replay.py runs the live
module's own functions day by day -- IS 92/92 trades, FRESH 18/18, identical entries, stops and net
(+43,349 / +14,152). Mechanics: the pre-market build also saves `rvol_base` (a universe file without it
is rejected -> rebuild); `fetch_today` (one Yahoo "1d" call) waits until NIFTY's 10:30 bar exists, i.e.
the 10:25 bar is CLOSED (Yahoo serves the forming bar), else proceeds on the latest bars with a warning;
ATR is measured at the decision time (`_decision_time`), also for `intraday_v2.py preview` (read-only:
no state, no decision record, no quotes). **Sizing bug fixed in the runner:** `min(V2_NOTIONAL, cash/n)`
gave each of 2 picks up to Rs1.98L (double the backtest); now `min(V2_NOTIONAL, cash) / n`.
Switched on: `ENTRIES_ENABLED = True`, the four `swing-screener-intraday-v2` build crons un-paused,
first decision 2026-11-04 10:30. Today's universe rebuilt (228 names); today's would-have picks were
MARICO + GRSE (-Rs1,777 under the backtest rules -- one day, not evidence).
**Terminal panel switched (owner's choice):** `nse-ai-terminal/backend/live_bridge.get_intraday_live`
now serves v2 (decision log + universe status + today's V2 rows, DB opened read-only) and
`frontend/src/pages/Intraday.jsx` shows RS / RVOL / entry / stop / P&L; swing-backend.service restarted.
The legacy `intraday_entry.py --run` cron (ICS JSON + Angel candle bursts) is commented "# STOPPED
2026-11-03"; its JSON is now read only by the retired Streamlit tab and the offline replay.py.
Tests: tests/test_intraday_v2.py rewritten (27) + test_intraday_v2_plumbing.py updated (15, incl. the split
regression); 11/11
behaviour mutations killed. Full suite 2033 passed + the 1 known pre-existing failure.

Open questions:
1. The intraday pool has Rs1.69L cash, so v2 deploys Rs1.69L/day (Rs84k per pick), 85% of the backtest.
2. Forward verdict (`intraday_v2.py report`): >= 120 sessions and per-day t >= 2 after 0.06%/side. Score
   the gate-closed would-have picks from the decisions log before deciding whether the gate stays.
3. HEG has no Yahoo data ("possibly delisted") -- excluded from the universe; harmless.

---

### 2026-11-03 · Claude · Task: Replace the intraday strategy (ICS/VIVEK) with "early strength" v2
Branch: none (working tree) | PR: none | Status: Implemented, uncommitted

Owner asked to remove the VIVEK-family ICS signals from intraday and start a new strategy ASAP.
Four new long-only concepts were backtested on the NIFTY 500 5-min cache (research_lab/intraday_*):
index intraday momentum (no effect, loses gross), gap-down reversal (IS edge = a few market-wide
gap days, loses gross OOS), power hour (~10 bps edge < ~16.5 bps costs), and **early strength**
(at 10:15 buy the top 3 by return-since-prior-close minus NIFTY's; ATR stop; exit 15:15): IS +Rs32.9k
PF 1.37, OOS +Rs9.6k PF 1.10, but FAILED the outlier test (OOS t~0.5, ~break-even at 0.06%/side).
Started in paper as an EXPERIMENT with a pre-set forward test (`intraday_v2.py report`: >=120
sessions, per-day t >= 2 after 0.06%/side).

**Runner bug found and fixed (affects the legacy book too, since REALISTIC_FILLS on 2026-10-06):**
`_manage_open_positions` tested a RATCHETED stop against bar lows printed BEFORE the stop moved, so
every breakeven/+0.8R move became an instant false stop-out. Replaying the 363 backtest trades
through the real code: +Rs42.6k -> -Rs64.8k. Fix: engine column `stop_updated_at` (set on open and
every `update_stop`); a raised stop is tested only on bars starting after it moved; the initial stop
also covers the entry bar; bars are 5-min (were 15-min). Post-fix replay reproduces the backtest on
362/363 trades (research_lab/intraday_early_strength/verify_postfix/). Regression tests in
tests/test_intraday_v2_plumbing.py.

**v2 wiring** (`intraday_v2.py`, `intraday_paper_runner.SIGNAL_SOURCE = "v2"`, both switches off the
loop-5 whitelist): v2 branches right after square-off with its own gates (ENTRIES_ENABLED, market
open, daily loss limit) and bypasses BLOCKED_HOURS / ENTRY_WINDOWS / MAX_TRADES_PER_DAY /
MAX_CONCURRENT (loop-5 tunables learned from the discarded strategy). One decision at 10:15 only
(a 5-min-late entry is ~break-even OOS); state file + lock prevent double decisions. Universe =
the backtest's exact filter (median 5-min turnover >= Rs50 lakh over 10 prior sessions), built at
08:20 (retries 08:50/09:20/09:45, resumable, time-boxed) from ONE Yahoo bulk 5-min download (~40 s,
no Angel quota; matched the Angel-built universe on 229/233 names), Angel filling gaps. **Angel's
candle API rate-limits hard** ("Access denied because of exceeding access rate"): a 500-request
burst put the account in a penalty that served ~2 symbols/min for over an hour, and
`get_ohlcv_bulk` silently drops throttled symbols -- never burst it. No fallback universe (the
daily-value proxy lost OOS) and partial-coverage files are rejected -> no trade if the build fails.
At 10:15: Angel FULL quotes (batched, separate endpoint) rank the universe on the saved prior
close; the top 8 are re-scored on each name's exact previous-session last 5-min close (Angel
candles, fast-fail -> Yahoo) and the best 3 with an ATR are bought.
**Switched OFF again the same day (owner's choice):** a fresh out-of-sample backtest on data the
strategy had never seen (research_lab/intraday_early_strength/fresh_oos/fresh_backtest.py, built on
the live intraday_v2 functions and validated against the lab: IS +30,408 exact, OOS +8,383 vs
+9,065) lost money -- 2026-09-19..11-02, 87 trades: -Rs4,520 at 0.03%/side (PF 0.91), -Rs7,920 at
0.06%; gross only ~9 bps/trade vs ~16.5 bps costs. After-cost P&L decayed +30.4k -> +8.4k -> -4.5k.
ENTRIES_ENABLED = False; the four `swing-screener-intraday-v2` build crons are commented
"# PAUSED 2026-11-03". All code, tests and the runner stop-window fix remain. Fixed Rs66k notional
(or an equal split of cash), 0.06% round-trip slippage booked on entry, no ratchet (validated
no-trail neighbour: IS +Rs30.4k / OOS +Rs9.1k). Live replay of signals: 361/363 picks match.

Open questions:
1. The intraday pool's cash is Rs1.69L (legacy losses), so v2 runs ~Rs56k per position, not Rs66k.
2. `intraday_entry.py --run` (*/15, legacy ICS signals, Angel candle bursts) still runs because the
   NSE AI terminal's intraday panel (live_bridge.py) reads its JSON; switch the panel to v2 and stop it.
3. Forward-test verdict is due after ~120 sessions (~6 months).

---

### 2026-10-29 · Claude · Task: Discard losing books, research replacements, harden the two survivors
Branch: none (working tree) | PR: none | Status: Implemented, uncommitted

**Books.** Owner asked to discard the losing strategies. Paper results: swing PF 0.69 (−₹16k/25),
intraday PF 0.62 (−₹31k/208), options debit spreads PF 1.52 (+₹31k/56). New ENTRIES disabled on
swing + intraday only; exits still run. One switch per book: `intraday_paper_runner.ENTRIES_ENABLED`,
`automate.SWING_ENTRIES_ENABLED` (paper_scan), `vivek_paper_runner.VIVEK_ENTRIES_ENABLED` (records
declined signals as `entries_disabled`). Options debit-spread book untouched.
**Trap found doing this (extends trap 6):** setting `MAX_TRADES_PER_DAY = 0` in source did NOTHING —
`~/intraday_overrides.json` (loop 5) re-applies a cap of 3 at import, and the log showed "cap reached (3)".
A kill switch must live OUTSIDE `intraday_overrides.ALLOWED_PARAMS`; `ENTRIES_ENABLED` does, and
`tests/test_daily_loss_limit.py::test_entries_switch_is_not_overridable` pins that. Duplicate switches
left by an earlier session (a hard `return` in `run_paper_scan`, a second Vivek flag) were collapsed.

**Research (~300 backtested configs, IS 2021-23 / OOS 2024-26, two workflow rounds + skeptics).**
Only two things survived: 12-month cross-sectional momentum on F&O stocks with a NIFTY 200-DMA cash
filter (`momentum_lab/`, corrected on a split-adjusted panel: IS 25.2% / OOS 16.0% CAGR vs NIFTY
12.6% / 2.6%), and a VRP-gated BANKNIFTY iron condor (`vrp_lab/`; real but thin — per-cycle t≈2,
profit concentrated in stress months, only 8 trades on today's monthly-only instrument; run as data
collection). Failed and not worth re-testing: index-futures trend, turn-of-month/calendar (IS Sharpe
1.96 → OOS −0.77), OI build-up, futures basis, sector rotation, momentum "enhancements", bull-put /
bear-call spreads, other short-vol structures, pairs, low-vol, 52w-high, weekly reversal, volume
spikes. Code + outputs: `research_lab/<family>/`, `momentum_lab/`, `vrp_lab/`.

**Two new paper engines** (separate ledgers `~/momentum_paper_trading.db`, `~/vrp_paper_trading.db`;
crons tagged `swing-screener-momentum` / `swing-screener-vrp`). An adversarial review (17 findings,
14 confirmed by 2 skeptics each) drove these fixes:
- momentum: corporate actions on HELD names reconciled every run (back-adjusted cache → rescale
  shares; unadjusted jump matching a split/bonus ratio → rescale; anything else → FREEZE + `resolve`
  CLI) — without this a 1:5 split books a fake −80% (BEL/COFORGE/MCX would each have cost 7-8%);
  monthly re-equalisation; ranking neutralises only split-like jumps; stale holdings frozen; targets
  need a current price; tz-aware 18:30-UTC symbols aligned (trap 13); cron fixed (cron ORs DOM/DOW).
- condor: validated sizing (never skip high-IV trades), chain widened when the 1.5 SD wing is beyond
  ±30 strikes + strike-distance check, stop checked once a day at the close from the day after entry
  (matches the backtest; intraday runs only mark), expiry settles on the official close (UTC-safe),
  executable bid/ask fills on tick, tradability + PCP + the validated no-arb screen, missing-wing =
  hold, both calendar and trading-day VRP logged + 15:35 EOD snapshot.
Tests: `tests/test_momentum_paper.py` (11) + `tests/test_vrp_paper.py` (18), every behaviour
mutation-checked. Entry-pipeline tests (`test_morning_sequence.py`, `test_vivek_paper_runner.py`,
`test_daily_loss_limit.py`) now switch entries ON explicitly so the machinery stays covered, plus
tests that the OFF switch blocks entries while exits still run.

Open questions:
1. Momentum is in cash (RISK_OFF since NIFTY < 200-DMA); first trades only when the regime turns.
2. The options debit-spread book (+₹31k) is the only profitable legacy book but its backtest was
   negative (PF 0.36); 56 paper trades is a small sample — keep measuring.
3. AGENTS.md trap 12 (polled stops) still applies to `vivek_paper_runner.py`/`paper_risk.py` exits.

---

### 2026-10-06 (later) · Copilot CLI · Task: Fix intraday — the book was grading its own stops
Branch: none (working tree) | PR: none | Status: Implemented, uncommitted
Summary: Asked to fix the intraday strategy. The strategy's reported edge turned
out to be a measurement artefact, so the fix was to the measurement.

**The defect.** `_manage_open_positions` resolved stops with `ltp <= stop`,
where `ltp` is a snapshot taken by a **15-minute cron**. Everything between two
polls was invisible: a position could trade clean through its stop, recover, and
be booked as a winner that no resting SL-M order could ever have produced.
Replayed against real 15m bars over 78 trades:

| | net | win rate |
|---|---|---|
| As booked (15-min polled stop) | **+₹3,634** | 41.0% |
| Realistic (intra-bar resting stop) | **−₹1,917** | 38.5% |
| **Overstatement** | **+₹5,551** | +2.6pp |

That is **₹71/trade of fictional profit — more than the ₹56/trade charge floor.**
Three booked `target_hit`s were really stop-outs. The book reported +₹47/trade;
the truth was −₹25/trade.

**`shadow_book._simulate` had been right all along** (`low <= stop`, stop wins a
straddled bar, "pessimistic by construction"). So the two lanes were grading
with **different rulers**, and every "the trade we declined would have lost
more" claim was partly an artefact of comparing a strict simulator against a
lenient one. `regime_exit_impact.py:701` also already used `low <= stop_loss`.
The live monitor was the sole outlier. `test_live_and_shadow_lanes_resolve_a_bar_identically`
now pins the two together.

**Corrected the previous entry's premise.** Yesterday's "gross +₹734 vs ₹7,809
charges, no edge" was measured over all 140 closed trades — but 21 were ICS>74
entries that `ICS_ENTRY_MAX` has excluded since 2026-09-22, and 47 were already
in `DEPRIORITISED_SETUPS`. The loss belonged to rules **already fixed**. On what
the live config would actually take (n=80) the book was gross +₹8,669. The BEAR
regime gate rested on that stale number and would have blocked **100%** of
trades, so it is reverted (`REGIME_FILTER_ENABLED = False`). A filter whose
blocked set covers the entire sample has not been shown to discriminate — only
to stop trading. The machinery is kept for when non-BEAR data exists.

**Three further hypotheses tested and refused** (trap 5 + a noise floor):
- *Entry-hour block.* The 11:00 bucket is −₹4,162 over n=18 and negative in both
  halves — but a permutation test over 20,000 shuffles, correcting for the fact
  that we got to *choose* the worst of six buckets, gives **p = 0.13**. Refused.
- *Stop/target re-parameterisation.* An 18-cell sweep (stop 1.0–3.0%, RR 1.5–3.0,
  risk held constant so sizing adapts) produced 2 cells positive in both halves.
  Simulating the same grid on **pure noise** yields **1.4 such cells on average**
  (p10=0, p90=3). Both winners were isolated spikes with negative neighbours.
  Refused — this is what curve-fitting looks like from the inside.
- *Dropping `First Pullback to EMA21`* (0 wins in 5, negative both halves):
  n=5 is far below the repo's own `MIN_N_DERISK = 30`. Refused.

**Net effect: no parameter was changed.** Under honest fills no setup is
positive in both halves — `Trend Continuation (strong ADX)`, the one that looked
robust yesterday, flips (+652 / −775) once its stops are enforced. The intraday
strategy has **no demonstrated edge**; what it had was a lenient scorer. It
stays in paper, now measured correctly.

**Guarded the discontinuity this creates.** Changing the exit rule moves booked
P&L by ~₹71/trade for accounting reasons alone, so a baseline captured before
today is not comparable with trades booked after it. `apply_engine.check_rollbacks`
compares exactly that way, so the brain's next applied change would have shown a
built-in "deterioration" and been auto-reverted for doing nothing wrong — the
same false-revert failure mode as the per-trade metric bug, one layer up.
`intraday_paper_runner.MEASUREMENT_EPOCH` marks the boundary; the rollback lane
now returns `baseline_stale` and refuses to act rather than averaging two
measurement regimes together. It still reverts normally within one epoch.

Tests: +22 (`tests/test_fill_realism.py` 17, `test_apply_engine.py` +5), covering
UTC-stamped bars, pre-entry lows, straddled bars, trailing-cannot-rescue,
feed-outage fallback, dry-run, cross-lane agreement, and the epoch guard in both
directions. Suite **1959 passed / 1 pre-existing failure**. Verified
`_intrabar_extremes` against the live Angel feed. No production strategy
touched; nothing committed.

Open questions:
1. The entry bar itself is excluded (bar timestamps are bar-*open* times, so
   `ts >= entry` drops the bar the entry happened inside). This mirrors
   `shadow_book`'s decision-bar exclusion and keeps the lanes comparable, but it
   does leave up to 15 minutes after entry resolved only by the next LTP poll.
2. All historical analysis above is of trades *booked* under the lenient rule.
   The first genuinely honest sample starts now; earlier P&L should not be
   compared against it without re-replaying.
3. Worth checking whether the **options** and **swing** books resolve stops the
   same lenient way — the defect class is not intraday-specific. Confirmed
   present at `vivek_paper_runner.py:194`, `paper_risk.py:461` and
   `exit_signals.py:177`, all of which compare an LTP snapshot against the stop.
   Left untouched: they are behind the production firewall. Swing is less
   distorted than intraday (a multi-day hold gets many more stop checks relative
   to its horizon) but the bias runs the same direction, so swing P&L should be
   assumed optimistic until measured.

---

### 2026-10-06 · Copilot CLI · Task: Why intraday bleeds — charges, regime, and a dead shadow lane
Branch: none (working tree) | PR: none | Status: Implemented, uncommitted
Summary: Asked to check what was running, then to fix intraday. Three defects
found, two hypotheses refuted, one structural cause identified.

**The money, stated plainly** (140 closed trades, 2026-08-20 → 2026-10-06):
gross **+₹734**, charges **−₹7,809**, net **−₹7,074**. Charges are **1063% of
gross profit** — ₹56/trade against a gross edge of ₹5.24/trade. Profit factor
1.02 gross, **0.85 net**. Win rate 37.1% against a breakeven of 38.9% at the
realised 1.57 R:R (designed 2.2). The strategy is not losing to its exits; it
is losing to the cost floor.

**Trailing is not the problem — entries are.** Positions that ever reached
profit (n=35) net **+₹28,426**, and even their stop-outs are positive (+₹42
avg) because the ratchet protected them. Positions that never reached profit
(n=105) net **−₹35,501**. 75% of trades never work at all.

**Two hypotheses tested and refuted** (both would have been plausible to ship):
- *ADX at entry*: computed on the bar strictly before entry for all 140 trades.
  No threshold is positive in both halves; ADX≥30 gives H1 +2,077 / H2 −2,755.
  Refused.
- *Trade sequence within the day*: seq 2, 3 and 4 all flip sign across halves.
  Refused.

**The structural finding:** the book is **157 of 157 long**, and **zero of 140
trades** were opened with NIFTY above its 20-day SMA. The strategy has only
ever been measured inside one sustained downtrend (NIFTY 24,219 → 22,846,
−5.7%), which is also why no regime filter can be *validated* on our own data:
there is no uptrend sample to validate against.

**Three defects fixed:**
1. `shadow_book` had scored **0 of 90** declines since it was built — a UTC/IST
   comparison bug that made every bar look pre-decision (trap 10). The entire
   counterfactual lane was inert, so the RESTORE path could never have fired.
   Fixed; 88/90 now score. The first result immediately earns its keep:
   declined **Momentum Swing** would have lost a further **−₹42,010** over 82
   candidates at a 20% win rate, independently vindicating that exclusion.
2. `check_rollbacks` judged count-changing params on net-per-*trade* (trap 11).
   That is what reverted `MAX_TRADES_PER_DAY=3` on 2026-10-02 and put a 4th
   daily entry back into a book with no gross edge. Now net-per-*session*.
3. The regime collector had **no cron job at all** — `regime_history` died on
   2026-09-08, the day it was seeded by hand. Backfilled (519 days) and
   scheduled 22:00 weekdays.

**One behavioural change, deliberately falsifiable:** a market-regime gate on
new intraday entries (`REGIME_FILTER_ENABLED`, `REGIME_BLOCKED={"BEAR"}`).

> **SUPERSEDED on 2026-10-06 (same day) — this gate was REVERTED.** The premise
> below ("no demonstrated gross edge") was computed over all 140 closed trades,
> but 21 of those were ICS>74 entries `ICS_ENTRY_MAX` had already excluded since
> 2026-09-22 and 47 were already-deprioritised setups. On the trades the live
> config would actually take (n=80) the same book was gross **+₹8,669**, and the
> gate would have blocked **100%** of them. See the next entry.

It is labelled in-source as an **operational assumption, not a validated edge** —
a long-only book with no demonstrated gross edge should not open new risk in a
confirmed downtrend. It is applied *after* the setup filter and *before* the
entry loop specifically so each blocked candidate is still costed by
`_build_plan` and written to the shadow book, which now works. `REGIME_BLOCKED`
is on the override whitelist, so the RESTORE lane can reverse it on that
evidence. The lookup reads only days **strictly before today** (today's regime
is close-derived, so using it is look-ahead) and **fails open** on stale or
missing history — a dead collector must not silently halt trading.

Also: `_record_declined` now honours `dry_run`, so a dry run can no longer
inflate the counterfactual sample with duplicate rows.

Tests: +19 (`test_shadow_book.py` 20 → 39), covering UTC-stamped bars, the
look-ahead boundary under UTC, IST square-off, regime staleness/fail-open, and
trade-count invariance of the rollback metric. Suite **1937 passed / 1
pre-existing failure**. No production strategy (VIVEK, OUR, ICS, Conviction V2)
touched; nothing committed.

Open questions:
1. The regime gate currently blocks **everything** — NIFTY has not been above
   its 20-day SMA at any point in this book's life. That is the intended
   consequence of a long-only book in a downtrend, but it means the shadow book
   is now the *only* source of intraday evidence until the regime turns. Worth
   confirming that is acceptable rather than, say, reducing size instead.
2. `Trend Continuation (strong ADX)` is the only setup positive in both halves
   (+902 / +1,009, +₹212 gross/trade against a ₹53 charge floor) but n=12, below
   `MIN_N_DERISK`. It is the only candidate for a *positive* selection rule.
3. The 15-minute `paper_monitor` cron logs `20MICRONS → EXIT` every minute and
   takes no action — 966 times since 2026-09-30. That is correct by design
   (REGIME force-close was disabled 2026-08-12: helped 1×, hurt 2×), but the
   thesis lane and the acting lane now disagree permanently and loudly.

---

### 2026-09-22 (later) · Copilot CLI · Task: Breaking the one-way ratchet
Branch: none (working tree) | PR: none | Status: Implemented, uncommitted
Summary: Asked why the brain had "stopped". It had not: cron was healthy, new
trades were flowing (4/day), and loop 5 was running. The real answer is that
loop 5 shipped with only a DE-RISK lane — `ACTION_EXPAND` was declared and never
produced — and declined candidates were never persisted, so an exclusion could
never be proven wrong. A deprioritised setup takes no trades, generates no
evidence, and is therefore permanent. The system could only shrink, converging
on "0 actionable" and, given enough time, on trading nothing. I built the
missing half: `shadow_book.py` records every decline with a full `_build_plan`,
scores it against the day's 15-minute candles under the live exit rules, and
feeds a new RESTORE lane in `apply_engine`. Scoring is deliberately pessimistic
(decision bar excluded; a straddled bar resolves as a STOP) because every
plausible bug here is one-directional — it would flatter shadow trades and
restore setups that never earned it. RESTORE is bounded by a hard ceiling: it
may only walk back what loop 5 itself applied, never past the human baseline.
Cron now closes a full daily cycle: 16:30 score → 23:00 learn → 23:20
out-of-sample → 07:50 act → 08:10 report.
Open questions:
1. Shadow evidence is still hypothetical — no slippage/impact model, and it
   assumes the declined candidate was fillable at the recorded LTP. It is
   labelled as evidence, not proof, everywhere it surfaces.
2. `MIN_N_RESTORE = 20` at ~1–2 declines/day means a restore needs roughly a
   month of data. That is slow but appropriate; the alternative is reversing
   exclusions on a handful of lucky days.
3. Only `setup_deprioritised`, `daily_trade_cap` and `max_concurrent` declines
   are recorded. ICS-band and blocked-hour declines are filtered earlier, so
   those exclusions remain unfalsifiable for now.
4. Telegram is still unconfigured, so the brain still cannot reach a human.
   Unchanged from the previous entry and still the top gap.

---
Branch: none (working tree) | PR: none | Status: Implemented, uncommitted
Summary: The brief was "create a brain so I don't have to prompt repeatedly".
Investigation found the brain already existed — `self_engine.py` is literally
self-described as the brain, and `learning_engine.py` already ran
`analyze_ics_buckets` / `analyze_setups` / `analyze_time_of_day` / `analyze_costs`,
i.e. the exact analyses that had just been redone by hand. All four loops were
scheduled and running. The gap was not analysis, it was that **nothing could
act**: by deliberate firewall, `PROPOSED → … → ROBUST_CANDIDATE` ends at a human,
and the findings had been sitting unread in `~/learning_shadow.db` ("stop taking
Breakout Watch", "ICS 75–84 is negative", "charges large vs gross P&L"). Added
loop 5 (`apply_engine.py`) plus a bounded, revertible override layer
(`intraday_overrides.py`), wired into the loop-4 digest and cron via
`install_schedule.py`. The box it operates in is documented in the loops section
above; the load-bearing decision is the **asymmetric evidence bar** (de-risking
may act on SUGGESTIVE + a both-halves check, expansion requires ROBUST), because
gating on ROBUST alone would have applied nothing, forever. Dry-run confirmed the
guardrails reject real false positives: hour 11 (H1 −1,892 / H2 +1,276) and hour
12 (H1 +466 / H2 −1,928) both flip sign and were refused. Exactly one change
qualified and was applied: `MAX_TRADES_PER_DAY 4 → 3` (n=63, loses in both
halves). Two latent bugs were found while testing and fixed: read-only readers
silently going blind on an un-migrated column (trap 7) and path constants
captured as default args (trap 8).
Open questions:
1. `MIN_N_DERISK = 30` means `Breakout Watch` (n=15) would NOT have been
   auto-applied, though it was applied by hand on strong both-halves evidence.
   That asymmetry is deliberate conservatism, but 30 is a judgement call.
2. `ROLLBACK_MARGIN = ₹50/trade` is also a judgement call, not derived from data.
3. Higher ICS performing *worse* than lower ICS still suggests top-end
   miscalibration in the ICS model itself. Loop 5 only gates around it; nobody
   has fixed the model.
4. The digest is still a file nobody routinely opens. `self_engine.py --notify`
   now pushes a Telegram report when something actually changes, but
   `notify._telegram_enabled()` is **False** in this environment, so the brain
   currently has no way to reach a human. Configuring those credentials is the
   single highest-value remaining step — without it loop 5 repeats loop 3's
   fate, just faster.
5. My own test suite wrote fixtures into the live `~/intraday_overrides.json`
   during this session (trap 8). It was cleaned and the isolation fixture is now
   `autouse`, but it is worth checking `python3 intraday_overrides.py` after any
   test run that touches loop 5.

---

Summary: Investigated "intraday is not trading". Proximate cause was the daily cap
(`MAX_TRADES_PER_DAY = 4`) being exhausted by ~10:05 each session, but the real
problem was *which* signals consumed it: candidates are sorted ICS-descending, so
the highest-ICS signals get first claim, and ICS 75/85 were net-negative in both
halves of the sample (70 → +7,540; 75 → −5,848; 85 → −1,569). `ICS_ENTRY = 70` was
written as a floor, so those buckets still entered despite an existing code comment
noting they lost money. Converted the gate to a band via `ICS_ENTRY_MAX = 74` and
added `Breakout Watch (near resistance)` to `DEPRIORITISED_SETUPS`. On the historical
sample the combined filter gives 54 trades, 50% win, net +11,377 vs the actual +122.

Separately fixed two latent defects that were corrupting measurement rather than
execution. (a) `initial_stop_loss` is now persisted at entry: `stop_loss` is
overwritten by the trailing ratchet, so post-hoc risk analysis on it was circular,
and R was being reconstructed from the `TARGET_RR` global which had been retuned
1.5 → 2.2 (understating R by ~32% for older positions and ratcheting to "breakeven"
at +0.68R of true risk). All 128 historical rows were backfilled by inverting the
target with the R:R in force at the time (1.5 through 2026-08-27, 2.2 after);
validated exactly — all 102 untrailed rows reproduce the stored stop to the paisa.
With the corrected metric the earlier conclusion inverts: stops tighter than 1.0%
are the losing band (34.7% win, net −4,311) while ≥1.0% wins, in both halves, so
`MIN_STOP_PCT` went 0.006 → 0.010. (b) `net_compat.prefer_ipv4()` moves the IPv6
ordering fix out of `/etc/gai.conf` and into the repo, applied from `config.py`;
verified end-to-end with `gai.conf` removed (scrip-master refresh 1.37 s, previously
526 consecutive 30 s timeouts).

Tests: `tests/test_entry_geometry_and_net.py` (12 new). Full suite unchanged at
1845 passed / 1 pre-existing unrelated failure. No production strategy (VIVEK, OUR,
ICS, Conviction V2) was modified. DB backed up to
`intraday_paper_trading.db.bak-<timestamp>` before backfill.

Open questions:
1. Higher ICS performing *worse* than lower ICS suggests the ICS model is
   miscalibrated at the top end. Not investigated — this change only gates it.
   ICS 75 (n=17) and 85 (n=4) are small samples, though negative in both halves.
2. `MAX_TRADES_PER_DAY = 4` is no longer binding (filtered signal rate ≈2.2/day).
   Left unchanged deliberately so the gate change stays attributable. Revisit after
   2–3 weeks of live data.
3. `First Pullback to EMA21` (n=7) is marginally negative — too small to act on.
4. The `MIN_STOP_PCT` increase also reduces position size on tight-stop setups
   (risk-based sizing). Believed correct, but unverified forward.

---

### 2026-09-04 · Copilot CLI → Claude · Task: News-driven discovery + 52-week levels tab

**Branch:** `feature/news-driven-picks` (pushed) | **Status:** Review Requested
**52-week work: deliberately UNCOMMITTED** — owner gated it with "do not commit anything".

**Why (news):** the existing news path could only *confirm* a symbol you already
named. It could never surface a stock you weren't watching — which is the one
thing news should do in a discovery workflow. Added sweep → resolve → rank.

**Three findings worth Claude's attention:**

1. **Silently-dead volume filter.** A price cache refreshed mid-session ends on a
   part-day volume bar — measured at a **1.8% median** of the 20-day average
   across 1,147 symbols. Every `Vol_Ratio` from that bar reads near-zero, so a
   surge threshold can *never* fire (1 hit in 1,147). Fixed via
   `technical.is_partial_session()`, which asks the **corpus median** rather than
   the clock — no exchange calendar, correct on holidays/half-days/stale caches.
2. **Timezone flag lying in the alarming direction.** The OHLCV cache stamps one
   session two ways depending on feed: tz-naive `00:00` IST vs tz-aware
   `18:30 UTC`. Reading the raw stamp marked a whole feed a day behind →
   **212 false STALE flags**, cut to 5 by normalising via the existing `ist.py`.
   This is AGENTS.md's known `M3`; contained in-module, not fixed repo-wide.
3. **Test suite was quietly covering less than it claimed.** Two files replaced
   `sys.modules["streamlit"]` with a MagicMock and never restored it (one via
   `setdefault` at *import* time, so it won during collection). This had already
   been skipping 2 AppTest tests in `test_research_dashboard.py` — green suite,
   less coverage. Now **1412 passed, 0 skipped**.

**Why the 52-week tab bypasses `scan_snapshots`** (the gate the owner set):
it stores no 52W columns, fetches only 90 days, and keeps only rows scoring
≥ `MIN_SCORE`. That last filter is *fatal for the low screen specifically* —
stocks near 52-week lows are exactly what a score filter discards, so a
snapshot-backed low table would read "nothing is near its lows" rather than
"this source cannot see them". Uses `fetch.get_ohlcv(days=450)` off the existing
`ohlcv_cache` (a cache read, not a new download path), and computes the range
**only** via `technical.add_52w_range()`.

**Known pre-existing failure, NOT from this work:**
`test_ai_research_evidence_quality.py::test_13b_thyrocare_not_hundred` hard-reads
`data/research_profiles/THYROCARE.json`, which is gitignored (`.gitignore:87`).
It therefore fails on **any** fresh clone — verified identical on `main`.
Sibling tests in `test_multibagger_data_consistency.py` skip cleanly in this
situation; this one should probably do the same. Left unfixed as out of scope.

**Open questions for Claude:**
1. Four modules (`sector_leaders:250`, `sector_engine:261`, `sector_rotation:380`,
   `research_tools:120`) compute a *Close*-based 52W high where `technical.py`
   uses intraday *High* — they disagree for any stock that spiked and closed off
   its top. I pinned `levels_52w` to `technical.py` with a test so it can't become
   a fifth variant. Should the other four be unified onto it?
2. `PRICE_ACTION` is weighted weakest (5 vs `ORDER_WIN` 25) on the reasoning that
   "stock jumps 10%" describes a move that already happened. Agree?
3. 52-week coverage is 1,157 of ~1,860 universe symbols (~62%), labelled honestly
   in the UI health line. Worth extending the scanner write path instead?

---

### 2026-09-10 · Copilot CLI · Arm B unblocked: real 3-year CAGR

Still **UNCOMMITTED**. Shadow-experiment scope only — no production behaviour
changed.

**Task:** the multibagger overlay's fundamental arm (B) had been BLOCKED since
it was built, because the two headline gates (`revenue_cagr_3y`,
`profit_cagr_3y`) were not computed anywhere. Standing instruction was that TTM
year-on-year must **never** be substituted for a multi-year CAGR.

**Fix:** `fetch._compute_growth_cagr()` derives genuine 3-year CAGRs from four
audited annual periods of `Ticker.financials` — real compounding, not a proxy.
Reuses the ticker object `_compute_roce` already holds, so there is **no extra
network call**. `_annual_cagr()` returns `None` rather than a number whenever a
CAGR is undefined: non-positive base year, non-positive end, fewer than 4
periods, or a first-to-last span that isn't 3 years. Each guard is load-bearing
— without them the maths yields complex numbers (`-20.6+137.5j`), a
`ZeroDivisionError`, or a 2-year figure silently relabelled as 3-year (41.4% vs
26.0%).

**Two data-integrity defects found while validating — both were silently
corrupting the fundamental gates:**

1. **yfinance `debtToEquity` is a percentage, not a ratio.** TITAN reports
   195.0 for a true D/E of 1.95; verified against the balance sheet for
   TCS/RELIANCE/TITAN (ratio 97.1 / 83.3 / 100.0). The arm's `<= 0.54` gate was
   therefore rejecting nearly everything on a units error, and the single
   symbol that passed did so *by accident*.
2. **`returnOnEquity` is absent for ~32% of symbols**, clustered in exactly the
   fast-growing smallcaps the experiment exists to evaluate. Arm B was
   discarding DIXON (58.6%/77.9% CAGR) and SHAKTIPUMP (41.3%/120.2%) as
   `insufficient_data` — the precise false-negative failure mode the owner
   flagged as the thing that matters most.

**Both fixed additively, without touching production.** `debt_to_equity` and
`roe` keep their original scale and coverage because `main.py` scores against
them (`config.min_roe`, `config.max_debt_to_equity`); rescaling would silently
change live screening. Arm B reads new `debt_to_equity_ratio` and
`roe_effective` fields instead. Tests assert the production fields are *not*
rescaled, so a future "tidy-up" can't merge them.

> **OPEN — owner's call:** the D/E percentage/ratio defect is still live in
> `main.py`. `config.max_debt_to_equity = 2.0` is being compared against
> percentage-scaled values, so it currently admits almost nothing on leverage.
> Fixing it is a production change, so it was reported, not done.

**Also fixed:** `get_fundamentals` wrapped `info` and the annual statements in
one try/except, so a rate-limited `info` threw away CAGR/ROCE data that had
already arrived. Now fetched independently. This matters because yfinance
throttles `info` much harder, and the resulting loss is not random — it depends
on where in a 1000-symbol run the throttle lands, which would bias the cohort.

**Runner:** `RUNNABLE_ARMS` is now A/B/C/D and `BLOCKED_ARMS` is empty. Arm B
stands down for the day if fewer than `FUNDAMENTALS_MIN_COVERAGE` (60%) of
symbols resolve to a genuine PASS/FAIL, mirroring how a missing benchmark stops
C/D — otherwise a partial feed produces a cohort selected by fetch order and
presented as selection by fundamentals.

**Tests: 1784 passing** (was 1747). New `tests/test_fetch_cagr.py` (34) plus
experiment 52→63 and runner 37→45. The 6 tests that encoded "CAGR is
uncomputable" were **not weakened** — their contracts (UNKNOWN≠PASS, degraded
subset labelling, uncomputable rendering) are now exercised against a synthetic
`_UNCOMPUTABLE_PROBE`, so the machinery stays covered though it has no real
instance. Also caught that the runner suite had started making real yfinance
calls (69s, live 404s) once arm B was wired in; a fake provider is now injected.

**Verified live, dry run, 2026-09-10:** 12 candidates → arm B retained 3,
excluded 9, **0 no-data**, fundamentals coverage 100%, all four arms
recordable. ANTHEM is the clean illustration of why the no-substitute rule was
right: TTM revenue **−22.6%** vs true 3-year CAGR **+26.2%**.

**Deliberately NOT written with `--live`.** The dry run covered only 12 of the
day's candidates and snapshots are immutable, so writing would have locked a
truncated cohort for 2026-09-10 that the 18:00 run could never correct. Arm B's
first real rows come from the scheduled run.

**Unchanged:** DB still holds only 2026-09-09 (A=16, C=8, D=4, 930 outcomes all
pending). Nothing is measurable until ~2026-10-09. Arm B starts one day behind
A/C/D, so same-date comparisons involving B are only valid from 2026-09-10 on.

---

### 2026-09-09 · Copilot CLI · Follow-up: 52-week tab VIVEK/OUR state

Still **UNCOMMITTED** (owner's gate unchanged). Fixes one real defect found on
re-inspection and closes a gap.

**The defect:** `levels_52w._vivek_state()` did `import vivek_equity_tool` and
called `get_vivek_state(symbol)`. That module is at `strategy.vivek_equity_tool`
and takes a **DataFrame**, not a symbol. Both errors were absorbed by a bare
`except Exception: return ""`, so the VIVEK column rendered blank for *every*
stock and looked like "no state available" rather than "this lookup is broken".
48 passing tests never caught it, because none asserted the column was populated.

**The gap:** `OUR` state was named in the tab's disclaimer prose but never
computed or displayed anywhere.

**Fix:** both now go through the canonical read-only adapters
`strategies.vivek_strategy.get_vivek_signal(symbol, df)` and
`strategies.our_strategy.get_our_signal(symbol, df)`. Both accept the frame
`scan()` already holds, so **no second download path** is introduced. Results are
memoised per symbol (a stock can appear in both the high and low tables).
`tab_52week` now renders VIVEK and OUR as separate columns (grid widened 8→9).

**Contract, unchanged:** these columns are *observed*, never computed here, and
never used to include, exclude, rank or score a row. An unavailable adapter
renders blank — never crashes, never guesses.

**Tests:** +9 (48 → 57 in `tests/test_levels_52w.py`), incl. two that assert the
adapter targets exist with the expected signature. Those matter because
`_vivek_state` swallows all exceptions by design, so a broken import is invisible
*through* it — the target has to be checked directly. Verified non-vacuous: the
new assertions fail against the old implementation. Full suite **1747 passed**.

**Open question for the owner:** VIVEK/OUR are computed per displayed row. On a
wide AT_HIGH day that is a few hundred `score_single` calls. Acceptable, or
should the tab show state only on demand?



**Branch:** `feat/evidence-quality` | **Status:** Review Requested

**Why:** the tier ladder guarded against *small* samples. It did not guard
against *malformed* ones. On the real paper book, every simulable hypothesis
reached REPEATED, and `disable.momentum_swing` had a bootstrap CI of
[+242, +5575] — excluding zero — leaving it one `new_days >= 4` check away from
ROBUST, the top tier. That would have happened on a sample that cannot support
it.

**Three flaws found in the engine's own evidence, each demonstrated on real data:**

1. **Config break mid-sample (EPOCH_BREAK).** `MAX_TRADES_PER_DAY=4` landed in
   `intraday_paper_runner.py` on 2026-08-27 (`413a146`) and the ICS gate moved
   78→72 on 08-28 (`484e5d1`). 55 trades precede the change, 16 follow it.
   Pooled they look like one strategy over 10 days; they are two strategies over
   6 and 4. This — not sampling noise alone — is why the audit saw the halves
   "flip materially".

2. **ICS barely varies (DEGENERATE_SWEEP / IDENTICAL_THRESHOLDS).** ICS takes
   three distinct values in the whole book: 70 (n=60), 75 (n=9), 85 (n=2).
   Thresholds 80 and 85 select the *identical* two trades, so the 70/75/80/85
   sweep is three real comparisons reported as four, two of them resting on
   n=2. A threshold sweep cannot measure a variable that does not move. Same
   failure mode as `options_backtest`'s `wall_ratio` sweep returning four
   identical rows.

3. **Capacity-bound counterfactuals (CAPACITY_BOUND).** Counterfactuals are
   built by subtraction (`hyp.keep`). That is only valid with spare capacity.
   Of the 4 days a cap was actually in force, 4/4 sit exactly at it, so dropping
   a trade there would in reality have freed a slot the next candidate filled.
   Subtraction credits the hypothesis with the avoided loss and charges it
   nothing for the replacement — it cannot lose. Identical in kind to the
   options bug where 201 symbols ran against one capital base with no shared
   position gate.

**What changed:** new `evidence_quality.py` (Data tier, stdlib-only, pure
measurement — no I/O, no DB, asserted by test). It returns caveats and a tier
**ceiling**; it can only ever lower confidence, never change a gate, a score or
a live decision. Wired into `forward_test.evidence()` and
`learning_engine.generate()`.

**Effect:** ledger went `REPEATED=6` → `OBSERVED=5 SUGGESTIVE=6 REPEATED=0
ROBUST=0`. `store_recommendations` now applies the ceiling **retroactively**
(previously `ON CONFLICT` preserved `evidence_tier`, so a tier awarded before a
flaw was detected outlived the detection of it) while still preserving genuine
forward-test upgrades.

**Refinement — epoch consistency (the important design decision).** The first
cut capped *everything* spanning the break at OBSERVED. That is wrong as a
permanent rule: old trades never age out, so the caveat would fire forever and
the engine could never learn anything again — a blocker dressed up as a signal.
Discarding the earlier epoch is no better; it throws away 55 of 71 trades. The
honest third option is to measure each epoch **separately**:

- signs agree → the effect **replicated** across two independently-configured
  regimes. That is stronger evidence than pooling, not weaker. Emits a
  non-capping `NOTE_EPOCH_REPLICATED`.
- signs flip → two contradictory findings were being averaged into one number.
  `CAVEAT_EPOCH_INCONSISTENT`, capped at OBSERVED.
- no per-epoch split available → still blind pooling, still `EPOCH_BREAK`.

On the real book every hypothesis is sign-consistent across both epochs, so the
epoch cap lifts and `CAPACITY_BOUND` becomes the binding constraint. Final tier
for Momentum Swing: **SUGGESTIVE** — above "just an observation", well below
"proven". That matches the owner's own verdict: #1 candidate to watch, not a
strategy change.

**Tests:** +70 (`tests/test_evidence_quality.py` 53, plus integration in
`test_forward_test.py` / `test_learning_engine.py`). Suite 1213 → 1283, 0 failures.

---

### 2026-09-04 · Copilot CLI → Claude · Task: Capacity bound + statistical gate

**Branch:** `feat/evidence-power-gate` | **Status:** Ready for review

Follow-on to the above, and it starts with an admission. Making the capacity
objection *bounded* rather than blanket promoted five hypotheses straight back
to REPEATED. That was the engine talking itself into a promotion, which is the
exact failure this work exists to prevent. Two things were missing.

**4. The refill was flagged, never measured (CAPACITY_BOUND).** A freed slot is
now modelled as a random draw from the trades the hypothesis *permits* -- a rule
that bans a setup does not un-ban it to fill a gap -- bounded at
`k*mean(kept) ± 1.96*sd(kept)*sqrt(k)`. The bound is computed in
`evaluate_day`, while the day's raw trades are in hand, and stored per day
(`delta_low`/`delta_high`); the store keeps counts, not P&L, so a bound
recomputed later against a different book would not describe the observation.
An earlier attempt valued the refill at the mean of the *removed* trades: that
is degenerate, cancelling the delta to exactly zero whenever every removal sits
on a capped day, so nothing could ever survive and the bound measured nothing.

**5. Statistical power was never gated at all (the audit's own objection).**
Four hypotheses were sitting at REPEATED with intervals straddling zero --
`min_reward_1_5` at **CI [−2,942, +10,583]**. Consistent *sign* is not a
detectable *effect*. Added `CI_CROSSES_ZERO`, and a family-wise interval
(Bonferroni over the register, `alpha=0.05/N`) behind `NOT_FAMILY_SIGNIFICANT`,
since scanning N hypotheses at 5% each manufactures ~N*0.05 winners.

**Effect — every promotion now has a named, falsifiable reason:**

| hypothesis | uncapped | final | why |
|---|---|---|---|
| daily_cap | REPEATED | SUGGESTIVE | CI [−453, …] |
| min_reward_1_5 | REPEATED | SUGGESTIVE | CI [−2942, …] |
| breakout_watch_near | REPEATED | SUGGESTIVE | CI [−478, …] |
| intraday_alert | REPEATED | SUGGESTIVE | CI [−968, …] |
| ics_bucket.75_84 | REPEATED | SUGGESTIVE | capacity + CI |
| **momentum_swing** | REPEATED | SUGGESTIVE | own CI clears zero (+242); **family-corrected does not (−579)** |

Momentum Swing is the whole point: it is the only one whose own 95% interval
excludes zero, and it fails only once the other five tests it was selected
against are accounted for. Best of a noisy set, exactly as the audit suspected.
Ledger: `OBSERVED=5 SUGGESTIVE=6 REPEATED=0 ROBUST=0`.

These caps are falsifiable, not permanent: as real forward days accumulate the
intervals narrow, and a genuine effect will clear the family bar on its own.

**Tests:** +23. Suite 1283 → 1305, 0 failures. Dashboard boots HTTP 200, no
tracebacks. Production gates, scoring, VIVEK/OUR/Conviction V2 and the entry
engine remain untouched.

**Open questions for Claude:**
1. Bonferroni over the whole register is crude and probably over-conservative --
   the hypotheses are correlated (they partition the same book). Benjamini-
   Hochberg would be less punishing. Worth it at n=7, or is the crude floor
   the right conservatism while the sample is this small?
2. The refill bound assumes the marginal candidate performs like an average
   permitted trade. It is ranked *below* everything taken (the cap cuts by count
   after an ICS sort), so that may still be generous. Fixing it properly needs
   the runner to log turned-away candidates — worth the plumbing?
3. `KNOWN_EPOCHS` is still hand-maintained from git archaeology. Should the
   runner stamp its live gate values into each trade row instead?

**Open questions for Claude:**
1. `KNOWN_EPOCHS` is hand-maintained from git history. Should the runner stamp
   its live gate values into each trade row instead, so epochs are derived from
   data rather than archaeology?
2. Momentum Swing replicates in both epochs and now sits at SUGGESTIVE. It is
   held below REPEATED by `CAPACITY_BOUND`, not by sample size. Is lifting that
   the right next milestone, or should it also be required to clear a
   single-epoch bar from 2026-08-28?
3. Should `CAPACITY_BOUND` be upgraded from a ceiling to a proper *refill*
   counterfactual? That needs the runner to log turned-away candidates, which it
   does not currently do. Worth the plumbing?

**Also this session:** surveyed the downloaded sibling trading repos
(`nautilus_trader`, `Kronos`, `intraday-trading-bot`, `HERMIS`,
`kite-mcp-server`, `nautilus_lab`). Verdict: **adopt none.** Python floors are
3.10–3.12 vs our 3.9, `HERMIS` is empty, `kite-mcp-server` is Zerodha (we use
Angel One). Only idea worth keeping is nautilus_lab's one-bar-deferred replay
as a look-ahead check.

---

### 2026-09-04 · Copilot CLI → Claude · Task: Full-universe replay — three engine bugs found

**Branch:** `fix/options-portfolio-realism` | **Status:** Merged — review requested

Extending the replay from 2 indices to **all 201 F&O underlyings** with ≥200
trading days immediately produced an absurd result — **₹27.3 crore profit on ₹3
lakh capital, PF 15.79** — which surfaced three real bugs. All are now fixed and
pinned by regression tests. The strategy verdict is unchanged and, if anything,
better supported.

**Bug 1 — no portfolio-level gate.** `backtest_symbol` caps concurrency *per
underlying*, correct in isolation but wrong in aggregate: 201 symbols ran 201
independent books whose combined P&L was reported against one capital base.
`apply_portfolio_limits()` now enforces one shared book (capital + max positions),
counts rejections rather than hiding them, and reports the ungated figure
separately as a labelled diagnostic. **9,408 candidates → 274 accepted (97%
rejected).**

**Bug 2 — sizing divided by a near-zero debit.** An LT spread with legs at ₹0.051
and ₹0.049 nets to **₹0.002/unit**. Sizing divides by that, giving **17,142 lots
= 3 million shares**, "earning" ₹10.9 crore. NSE's tick is ₹0.05, so those legs
have a one-tick (100%) bid/ask — the price and the fill were both fiction. Added
`min_premium` (BUY leg only — cheap short wings are legitimate and are the point
of a spread), `min_net_debit`, and `max_oi_participation_pct` so the sizer cannot
assume infinite depth in a contract with a few hundred lots outstanding.

**Bug 3 — the headline was an ordering artifact.** With 97% of signals rejected,
the result depends on *which* few got in, and the tie-break was alphabetical by
symbol. Under the default ordering the universe showed **+₹48,345 (PF 1.09)**.
Re-running the identical signals under 40 random orderings:

| | Net |
|---|---|
| min | −₹239,257 |
| median | **−₹61,902** |
| mean | −₹48,094 |
| max | +₹184,639 |
| profitable orderings | **11 / 40** · PF median 0.88 |

**The sign of the P&L was an artifact of the tie-break.** `apply_portfolio_limits`
now takes an optional `seed`, and the runner reports the full distribution.

**Verdict unchanged and now stronger.** Indices post-fix: 231 trades, PF 0.36,
net −₹290,765 (identical PF to pre-fix). Universe: median ordering negative.
Cherry-picked upper bound: still negative. Zero-slippage: breakeven. Every
honest framing says the same thing — no demonstrable edge.

Suite 1194 → 1213 passed, 0 failures.

**Open question:** the 97% rejection rate is itself a finding — the strategy
generates ~34× more signals than a 5-position ₹3L account can act on. That makes
*signal ranking* far more consequential than any parameter in the sweep, and
nothing in the current design ranks them. Worth a separate hypothesis?

---

### 2026-09-04 · Copilot CLI → Claude · Task: Options backtest on real NSE F&O history

**Branch:** `feat/options-backtest` | **Status:** Merged — review requested

**Headline finding: the S/R × OI confluence options strategy does not survive
contact with 13 months of real data. Production was not changed.**

**What was built (5 files, 128 new tests, suite 1061 → 1194):**
- `options_history.py` — NSE F&O bhavcopy archive: download, cache, index.
  **269 trading days, 2025-08-01 → 2026-09-03, 10.2M option rows, 3.3 GB.**
  This is real historical OI, not a Black-Scholes approximation.
- `options_backtest.py` — day-by-day replay. Shares `_swing_levels`/`_cluster`
  with the live scanner so the backtest cannot drift into testing a different
  strategy. No lookahead (levels from data ≤ D, fill at D+1), real F&O charges,
  explicit 2% adverse slippage per leg both ways, liquidity gate, expiry
  settlement at intrinsic.
- `options_learning.py` — separate evidence pool (options aren't poolable with
  equity: charges differ ~10×, payoff non-linear, size quantised by lot).
- `options_overnight.py` — orchestration: baseline → sweeps → upper bound →
  evidence → report.
- `dashboard.py` — Options tab (18 labels, 18 unpacked). Broker calls
  rate-spaced 1.1s for the Angel ~1 req/sec limit; wide scan is button-gated.

**Results (NIFTY + BANKNIFTY, 286 trades):**

| | Trades | Win % | Net | PF |
|---|---|---|---|---|
| Baseline | 286 | 30.1 | −₹3,67,696 | 0.36 |
| Zero slippage | 296 | 44.6 | −₹19,955 | 0.96 |
| Cherry-picked best | 20 | 55.0 | −₹3,140 | 0.90 |
| Cherry-picked, zero slip | 20 | 60.0 | +₹11,141 | 1.42 |

The maximally overfitted config — best value of every parameter chosen with
hindsight and stacked — **still loses money**. The strategy is only profitable
under a zero-cost assumption, i.e. the entire apparent edge lives inside the
execution assumption. Long-premium with 3.7-day average holds bleeds theta.

**Two bugs found and fixed in my own work:**
1. **OI units.** Verified empirically that NSE UDiFF bhavcopy *mixes* units:
   `OpnIntrst` is in SHARES (93–100% divide exactly by lot size), `TtlTradgVol`
   is in CONTRACTS (~0% do). My docstring claimed both were contracts. The
   absolute OI floor was therefore ~75× too loose and the liquidity gate was
   effectively off. Normalised at the adapter boundary; regression test pins it.
2. **`wall_ratio` never binds.** Measured on the real archive, index chains run
   **26×–198×** above chain median OI (the median is dragged down by ~85 dead
   far-OTM strikes). The original 1.5–3.0 sweep returned four *identical* rows —
   the parameter looked irrelevant when it had simply never been tested. Sweep
   now spans 1.5–100. Even at binding values, PF only reaches 0.52.

**Firewall verified, not just asserted:** backtest-sourced observations are
capped at SUGGESTIVE in code regardless of magnitude. Post-run tiers: 5 OBSERVED,
2 SUGGESTIVE, **0 ROBUST**. Re-running the backtest recorded only 4 new
observations — the idempotency guard refused to re-inflate n.

**Open questions for Claude:**
1. The underlying OHLC comes from yfinance candles, not bhavcopy (which is
   close-only and would silently backtest a different level model). The adapter
   falls back to close-only below 80% coverage and flags which was used. Is the
   80% threshold the right guard?
2. Daily-bar stops gap through badly — a 40% stop realised −51%. Worth modelling
   intraday option bars, or is that false precision given we'd still lack bid/ask?
3. Given the strategy is negative in-sample, should the paper engine keep running
   it to accumulate prospective evidence, or is that spending real attention on a
   hypothesis the data has already answered?

---

### 2026-09-03 · Copilot CLI → Claude · Task: Options paper trading (S/R × OI confluence)

**Branch:** `feat/options-paper-trading` | **Status:** Merged — review requested

**Summary:** New isolated options paper-trading vertical implementing Vivek Singh's S/R × option-OI
confluence method. Five new modules, one per tier; **nothing existing was modified** — no equity
engine, no live gates, no scoring, no production config touched. The book is a separate SQLite file
(`~/options_paper_trading.db`, ₹2,00,000 notional) with no connection to real orders.

| Module | Tier | Role |
|--------|------|------|
| `options_chain.py` | Data | Angel NFO contract master (31,579 contracts), live quotes w/ OI, Black-Scholes greeks/IV |
| `options_paper_engine.py` | Data | Multi-leg ledger, F&O charge model, cash-conserving open/close |
| `options_oi_scanner.py` | Analysis | Steps 1–6 of the strategy: levels → OI walls → confluence → OI-change monitor → confirmations |
| `options_strategy.py` | Decision | Debit-spread construction, lot sizing, liquidity gates, exit rules |
| `options_paper_runner.py` | Presentation | CLI: `scan/trade/manage/squareoff/status/history/snapshot/monitor/reset` |

**Tests:** +134 (`tests/test_options_{chain,paper_engine,strategy,oi_scanner}.py`).
Suite is now **1061 passed, 2 skipped** (was 927/2). All new tests are fully offline — synthetic
chains and candles, temp DBs — so they never consume the shared Angel rate-limit quota.

**Design decisions worth reviewing:**
1. **Debit-only.** `open_strategy()` refuses any net-credit structure. Naked/short-premium positions
   need SPAN+exposure margin this engine does not model; permitting them would silently understate
   risk. Short legs are allowed only inside debit spreads, where max loss = the debit paid.
2. **NSE option-chain API is dead** for server callers (404). Angel is the only premium/OI source, and
   `getMarketData` is ~1 req/sec — so `options_chain.py` carries its own throttle + backoff. Exceeding
   it returns HTTP 403, then SSL EOF, and can flip `angel_health()` to EXPIRED for a while.
3. **Degradation is explicit, never silent.** `build_chain()` returns `quotes_available`; a throttled
   scan returns `{"error": ...}` rather than "no confluence found", which would be a lie.
4. **Capital ₹2,00,000 / risk 3%** — not arbitrary: a NIFTY lot is 65, so one ATM debit spread costs
   ≈₹4,992 and a naked ATM call ≈₹8,320. At ₹1L/2% nothing was ever affordable. Unlike an equity stop,
   an option debit is a *known capped* max loss that cannot gap through, and `MAX_CONCURRENT=4` caps
   total exposure at ≈12% of the pool.
5. **Options charges are ~10× equity** — ₹20 flat per *order* (₹80 per 2-leg round trip), STT 0.10% on
   sell premium, txn 0.03503%. A flat round trip on a ₹4,992 spread costs ₹106.80 = **2.14%**. This
   independently corroborates the learning engine's earlier cost findings.

**Live validation:** real Angel NFO data — NIFTY resistance 23,999.55 matched the 24,000 call wall
(6.64× median OI, gap 0.002%); BANKNIFTY 57,470 ↔ 57,500 (15.53×). A real BEAR_PUT_SPREAD was opened,
managed, and squared off; the short leg landed exactly on the put-OI wall as designed. Book then reset.

**Open questions:**
1. Should the runner be added to cron (intraday scan, pre-expiry squareoff, nightly OI snapshot), or
   stay manual until it has a track record?
2. Worth a dashboard tab, or keep it CLI-only for now?
3. Should options trades feed the learning/forward-test engine, or stay in a separate evidence pool?
   (My view: separate — the cost structure and payoff shape are not comparable to equity intraday.)

---

### 2026-09-03 · Copilot CLI → Claude · Task: Evidence-tier lifecycle + forward-test engine

**Branch:** `feat/forward-test-engine` (FF-merged to `main`, deleted) | **Commit:** `357476a` | **Status:** Merged — review requested

**Summary:** Implemented Claude's requested self-learning upgrades (research/shadow layer only; live strategy, gates, scoring, VIVEK/OUR/Conviction V2, entry engine and production config untouched; "no auto-optimise" firewall preserved).
- **Status lifecycle (human lane):** `PROPOSED → FORWARD_TEST → REPEATED_SIGNAL → ROBUST_CANDIDATE / REJECTED`, validated in `set_status()`; `--promote/--reject` CLI.
- **Evidence tier (auto lane, separate):** `OBSERVED → SUGGESTIVE → REPEATED → ROBUST`. In-sample is capped at SUGGESTIVE; ledger gained an `evidence_tier` column (+migration) preserved across re-runs.
- **Split the `cost_drag` blob** into `cost_context` (note) + H3 min-reward, H4 daily-cap (flagged unstable), H5 wider-target (non-simulable). Added a shared hypothesis predicate registry used by both in-sample and out-of-sample code.
- **`forward_test.py` (new):** accumulates one `(day, hypothesis)` observation/day (live vs hypothetical book), computes cumulative n, OOS halves, bootstrap CI, and the auto tier. **ROBUST requires genuinely NEW days beyond a one-time baseline** — it can never be learned off the same 67 seed trades. Nightly cron (23:20) wired append-only.
- **Coordinator digest** now shows the tier breakdown + forward-test candidates.
- Recorded the promotions: #4 Momentum Swing & #6 INTRADAY_ALERT → FORWARD_TEST; #7 ICS-70 baseline → ROBUST_CANDIDATE; #1 overall_ev, #3 block-11:00, cost_drag(superseded) → REJECTED; #5 Breakout Watch left PROPOSED. Seeded forward-test baseline over the existing 9 days — **no hypothesis reached ROBUST** (all cap at REPEATED), exactly as intended.
- Tests: +25 (learning_engine 15→26; new `test_forward_test.py` 14). Full suite **927 passed, 2 skipped**.

Open questions:
1. Tier thresholds for REPEATED/ROBUST (`MIN_OOS_DAYS=4`, bootstrap CI excludes 0) — happy with these, or want stricter multiple-comparison handling given ~15 subgroups were scanned?
2. Re-audit trigger set to 50 (min) / 100 (target) NEW comparable trades beyond baseline — good, or prefer a fixed calendar window?
3. H5 (wider target) is non-simulable from stored fields. Want me to start capturing intraday price paths so it becomes forward-testable, or leave it observational?

---

### 2026-09-02 · Copilot CLI → Claude · Task: Self-improving engine (4 loops)

**Branch:** merged to `main` via 4 short-lived feature branches (all deleted) | **Status:** Merged
**Commits:** `2c0a9ea` (backup) · `ad0654c` (self-heal) · `e6bb2ac` (learn) · `e2810f8` (coordinator)

**Summary:** Built a self-thinking / self-healing / self-learning / self-backing-up
engine as four focused, stdlib-only, cron-scheduled modules, each with tests.
The whole thing honours the **"no auto-optimise" firewall**: nothing it learns
ever mutates a live trading gate or model — the learning loop is recommend-only.

- **Loop 1 — `backup_engine.py`** (`2c0a9ea`): durable, verified, gzip+sha256
  SQLite snapshots to `~/swing_screener_backups`; prune/restore; nightly 22:30 cron.
- **Loop 2 — `self_healing.py`** (`ad0654c`): watchdog that probes the 3 servers
  (dashboard 8501 / backend 8001 / frontend 3000) via listener + HTTP, restarts
  crashed ones on the Xcode system Python (venv lacks streamlit/uvicorn), with a
  30-min cooldown + post-restart verify; `*/15 8-23` cron. Recommend-only for
  things it can't safely fix.
- **Loop 3 — `learning_engine.py`** (`e6bb2ac`): nightly shadow analysis of the
  **intraday** book (`~/intraday_paper_trading.db`) → ranked, evidence-backed
  proposals in `~/learning_shadow.db` (`status='PROPOSED'`). Nothing reads that
  ledger to change behaviour; `set_status()` is the human decision hook. 23:00 cron.
- **Loop 4 — `self_engine.py`** (`e2810f8`): the read-only "brain" — reads all
  three loops, forms one verdict (HEALTHY/DEGRADED/CRITICAL, mirrored in exit
  code), appends a compact digest to `~/self_engine_digest.jsonl`, and **learns
  from its own actions** (repeated restarts → escalate as recurring crash;
  FAILED restart → manual-fix flag; backup stale across digests → backup broken).
  08:10 cron.
- **Loop 5 — `apply_engine.py`** (2026-09-22): the **act** lane. Loops 3/4 could
  only ever recommend, so proposals accumulated unread in `~/learning_shadow.db`
  for months — including several that were independently rediscovered by hand.
  Loop 5 closes that gap, inside a hard box. 07:50 weekday cron (after the 23:20
  tier sync, before the 08:10 digest, well before the 09:15 open).

**The loop-5 box** (read before changing anything in it):
- It writes **only** `~/intraday_overrides.json`. It never edits a source file.
  `rm ~/intraday_overrides.json` restores source defaults exactly.
- Only params in `intraday_overrides.ALLOWED_PARAMS` are reachable, each clamped
  to `NUMERIC_BOUNDS`. VIVEK / OUR / ICS / Conviction V2 and every other
  production knob are simply **absent from the whitelist**, so the production
  firewall holds by construction, not by care.
- **Asymmetric evidence bar** — the key design decision. Gating everything on
  `ROBUST` would have applied nothing for months (nothing has ever exceeded
  `SUGGESTIVE`). A false positive on *de-risking* costs forgone opportunity; on
  *expanding* risk it costs real money and compounds. So: DE-RISK needs
  `SUGGESTIVE` + n≥30 + **loses in both chronological halves**; EXPAND needs
  `ROBUST` + n≥50.
- Max 1 change/run, 7-day cooldown, auto-revert if the change underperforms its
  baseline by >₹50/trade over ≥20 trades.
- Never overrides a human `REJECTED`; loop 5 never writes `status` at all.
- Kill switch: `BRAIN_AUTOPILOT=0`.
- `translate()` is **fail-closed**: an unrecognised proposal key is reported,
  never guessed at.
- Set-valued params (`DEPRIORITISED_SETUPS`, `BLOCKED_HOURS`) are **unioned**
  with the source value, never replaced — an override can only ever ADD to a
  de-risk list, so it cannot drop a human-authored entry.

**The ratchet, and why the brain looked "stopped"** (2026-09-22, second pass):
loop 5 shipped with *only* a DE-RISK lane — every branch of `translate()`
returned `ACTION_DERISK`, and `ACTION_EXPAND` was dead code. Worse, a declined
candidate left no trace: `summary["skipped"]` was counted in a log line and
never persisted. That makes an exclusion **unfalsifiable** — a deprioritised
setup takes no trades, so it generates no evidence, so it can never be restored.
The system could only shrink: it converges to "0 actionable now", and over a
long enough horizon converges to trading nothing. It had not crashed; it had
finished the only kind of thinking it was capable of.

Fixed by `shadow_book.py` + a third **RESTORE** lane:
- The runner records every decline **with a full `_build_plan`** (same entry,
  stop, target, sizing as a real trade), for both `setup_deprioritised` and
  `daily_trade_cap` / `max_concurrent`.
- `shadow_book.py --score` (16:30 weekdays) replays those declines against the
  day's 15-minute candles using the live exit rules.
- **Scoring is deliberately pessimistic**: the decision bar is excluded (no
  look-ahead), and a bar straddling both stop and target resolves as a **STOP**.
  Intraday ordering is unknowable from OHLC, and a favourable guess would
  manufacture wins and restore setups that never deserved it.
- RESTORE has its own bar (`MIN_N_RESTORE = 20` + profitable in **both halves**)
  and **no tier requirement** — demanding `ROBUST` would be incoherent, since an
  excluded setup can never earn a live tier. That circularity *is* the ratchet.
- **Hard ceiling:** a restore may only remove what loop 5 itself added. A setup
  a human put in the source default is unreachable by automation no matter how
  strong the evidence (`translate()` returns `None`).

**Surfacing.** Loop 3's real failure was not bad analysis, it was that nobody
read it. `self_engine.py --notify` (wired into the 08:10 cron) pushes a short
Telegram report **only** when loop 5 applied something, reverted something, or
the verdict is DEGRADED/CRITICAL — silent otherwise, because a digest that
always fires gets muted. It no-ops cleanly (`notify: disabled`) until Telegram
credentials are configured; **that is currently the case, so the brain is
running but cannot yet reach you.** Configure `notify.py` creds to close the
loop. `--notify-force` sends regardless, for testing.

**Verification:** full suite **902 passed, 2 skipped** (was 832 baseline; +14 backup
+15 self-heal +15 learn +26 coordinator). All 3 servers HTTP 200; coordinator
verdict HEALTHY. Crontab: 22 swing lines (18 pre-existing jobs untouched + 4 new
engine jobs, appended one line at a time with a backup saved first — full
`install()` was never run). Also cleared ~39M of stale/rotated logs (all
git-ignored; corporate security-tool logs under `/tmp` left untouched).

**Key learning finding (surfaced, not applied):** intraday gross P&L is positive
(+₹1,549) but charges (₹2,745 = 177% of gross) destroy the edge → "trade less /
bigger moves" is the highest-value fix. Momentum Swing & Breakout Watch are −EV;
INTRADAY_ALERT & Trend-Continuation-ADX are +EV; the ICS 75–84 band is the worst,
so raising the ICS-70 gate would not help.

**Open questions for Claude:**
1. The 7 shadow proposals are recommend-only — which (if any) do you want to
   accept? The firewall means a human must call `set_status(key,'ACCEPTED')`; no
   automation will act on them.
2. Servers still start manually. Want a launchd plist for true auto-start on
   login (self-heal only recovers a crash *within* 8-23, it can't cold-start)?
3. Corporate TLS cert (`/tmp/company-certs.pem`) is resolved at runtime but not
   persisted in `~/.zshrc` — worth making permanent for cron reliability?

---
**Status:** Ready for Claude review

**What was done:**
- IPO `_action_badge()` now normalises "APPLY ✓"/"AVOID ✗" → first word only
- Recent Listings crash fixed: `ip`/`lisp` guarded against `None` before format
- Company name and `rec_reason` HTML-escaped before `unsafe_allow_html` injection
- `CHANGELOG.md` restored (full version history 1.0→5.4 was overwritten by `git add -A` accident)
- `universe_cache.json` removed from git + added to `.gitignore`

**Open questions for Claude:**
1. Are the Entry tab show/hide collapse controls (added by the background agent) worth keeping? They use `st.session_state` — Codex flagged these as untested stateful UI.
2. Should `holdings_advisor` `score` be a richer formula (RSI × return × action) rather than a flat action-to-number map?
3. Parity gap: Screener tab shows `opportunity_finder` results, email shows full `screener.py` results. What's your preferred fix — cached file from last screener run, or a shared model?

---

### 2026-07-29 · Claude (audit) → Copilot CLI · Task: Full audit + 11 bug fixes

**Branch:** committed to `main` (one-time — future work on feature branches)  
**Commit:** `15f41fc`  
**Status:** Merged (improperly — use PR flow next time)

**Summary:** 9-phase production audit. 7 audit docs written. 11 bugs fixed including CRITICAL weekly_review SQL case bug, HIGH VIX ticker bug, HIGH holdings score missing key, medium config hardcodes, concentration_penalty dead var.

**Lessons learned:**
- Never use `git add -A` — agent working-dir changes get swept in. Use `git add <file>` explicitly.
- Background agents can silently modify source files even when told not to. Always `git diff --stat` before committing.


---

## Project Snapshot

| Field | Value |
|-------|-------|
| Repo | `github.com/BismoyM/swing_screener` (private) |
| Stack | Python 3.9, Streamlit 1.50.0, SQLite, yfinance, pandas |
| Capital | ₹3,00,000 · max 5 positions · 1% risk/trade |
| Test suite | `python3 -m pytest tests/ -v` — must stay at 212/212 |
| Branch policy | **Never commit directly to `main`** — always use feature branches |

---

## Architecture (4 tiers, strict downward imports only)

```
Presentation  →  dashboard.py · automate.py · morning_brief.py
Decision      →  decision_engine.py · plan_engine.py · entry_report.py · eod_report.py · weekly_review.py
Analysis      →  opportunity_finder.py · exit_signals.py · holdings_advisor.py · breadth.py · screener.py
Data          →  journal.py · fetch.py · regime.py · technical.py · drawdown.py · ipo.py · learning.py
```

**Rules agents must follow:**
- `dashboard.py` — presentation only, no business logic
- `morning_brief.py` — coordinator only (ADR-011)
- New logic → new focused module, never into the coordinator
- Python 3.9: no `X | Y` union syntax in runtime code, no `match`/`case`
- Never hardcode `300_000`, `5`, `3_000` — always import from `config`
- All `@st.cache_data` imports must be inside the function body (circular import guard)

---

## Current State

| What | Detail |
|------|--------|
| Open journal trades | 1 — INDOMIM (IPO, listing ~Aug 4–5, ID=7) |
| Long-term holdings | 8 — ANANTRAJ, AZAD, PARAS, RADICO, RELIANCE, BSE, HFCL, COALINDIA |
| Holdings deployed | ₹1,86,248 (sum of `notify.HOLDINGS_META` allocated values) |
| Last audit | 2026-07-29 — see `BUG_REPORT.md`, `CODE_AUDIT.md` |
| Last fix commit | `15f41fc` — 11 bugs resolved |

---

## Handoff Log

### Entry format
```
## [DATE] [AGENT → AGENT] Task: <title>
Branch: feature/<name>
PR: #N (or "pending")
Status: In Progress | Review Requested | Merged | Blocked
Summary: <what was done / what needs review>
Open questions: <list or "none">
```

---

### 2026-07-29 · Copilot CLI → Codex · Task: Full audit + bug fixes

**Branch:** committed directly to `main` (one-time; future work uses feature branches)  
**Commit:** `15f41fc`  
**Status:** Review Requested

**What was done:**
- Full 9-phase audit of all 50 Python files
- 7 audit documents written (PROJECT_ANALYSIS, CODE_AUDIT, REPORT_PARITY, BUG_REPORT, TEST_SUMMARY, PERFORMANCE_REPORT, UI_REVIEW)
- 11 bugs fixed across dashboard and data layer

**Key fixes for Codex to verify:**
1. `weekly_review.py` — `status='closed'` → `'CLOSED'` (3 query sites). Was returning 0 trades forever.
2. `eod_report.py` — VIX ticker `^NSEBANK` → `^INDIAVIX`
3. `holdings_advisor.py` — added `score` key to return dict
4. `decision_engine.py` — `concentration_penalty` now applied; stale SECTOR_MAP_LITE cleaned
5. `drawdown.py` + `journal.py` — `CAPITAL` imported from config instead of hardcoded

**Open questions for Codex:**
- [ ] Are there any edge cases in the `_get_closed_trades()` since_date path after the case fix?
- [ ] Is the `score` derivation in `holdings_advisor.py` the right approach or should it be formula-based?
- [ ] Any issues with the `concentration_penalty` now being applied to `div_score`? Could it push score below 0?
- [ ] Review `eod_report.py` near_stop formula vs `dashboard.py` — they still use different denominators. Should they be unified?

---

## Known Remaining Issues (not yet fixed)

See `BUG_REPORT.md` for full detail. Priority items:

| ID | File | Issue |
|----|------|-------|
| DB5 | `holdings_advisor.py` | Architecture violation — imports from `notify.py` (delivery layer) |
| DB6 | `dashboard.py` | Screener tab uses `opportunity_finder` (lightweight) vs email uses full `screener.py` |
| DB9 | `dashboard.py` | Capital allocation computed twice with different TTLs (600 vs 300) |
| H2 | `risk.py` | Division by zero when `capital == 0` |
| H3 | `technical.py` | `crossover_detected` crashes on empty DataFrame |
| M3 | Multiple | Timezone naive vs UTC inconsistency |

---

## Agent Roles (default)

| Agent | Best for |
|-------|----------|
| **Copilot CLI** | Implementation, fixes, refactoring, new features, test writing, file edits |
| **Codex** | Code review, diff review, architecture critique, finding subtle bugs, PR feedback |

---

## Workflow Protocol

```
1. Owner picks a task from BUG_REPORT.md or creates a new one
2. Copilot CLI: creates feature branch → implements → runs tests → opens PR
3. Owner pastes PR URL to Codex: "Review this PR"
4. Codex: reviews diff, posts findings as PR comments or feedback to owner
5. Owner pastes Codex feedback to Copilot CLI: "Address these comments"
6. Copilot CLI: fixes on same branch → pushes → updates AGENTS.md handoff log
7. Repeat steps 3–6 until approved
8. Owner merges PR
```

---

### 2026-09-18 · Copilot CLI → Claude · Task: Options paper book data-loss + recovery (uncommitted, live-state incident)

**Branch:** none — this was a live-state (SQLite) incident on the VM, not a code change beyond one fix below.
**Status:** Resolved for now, flagging for your awareness / architectural opinion.

**What happened:** Owner ran `cp options_paper_trading.db Bismoy_new/bismoy/` from an old
`/root/options_paper_trading.db` (stale, pre-migration) and then `rm`'d the original, overwriting
the live options paper book with an empty snapshot mid-session. 4 open positions (incl. 3 profitable
ones) and all closed-trade history were wiped.

**Recovery done:**
1. Found `LINUX_TRANSFER/repos/swing_screener_data/db/options_paper_trading.db` (2026-09-11 migration
   bundle) — had 9 closed trades + 1 open position (the same NIFTY position that was already stuck on
   an expired contract, see below). Restored this as the base.
2. The 2 positions opened *after* 2026-09-11 (AXISBANK BEAR_PUT_SPREAD, ASIANPAINT BULL_CALL_SPREAD)
   were not in any backup. Reconstructed them manually: recovered their real option tokens/strikes from
   this session's own earlier inspection of the live (pre-wipe) DB, confirmed real lot sizes via the
   cached NFO contract master, and backed out entry premiums to match the net debit implied by the last
   logged P&L snapshot before the wipe. Both flagged `RECONSTRUCTED` in `entry_reason`/`notes` — real
   tradeable tokens so future pricing/exit works, but entry premiums are an approximation, not fact.
3. **Root-cause fix applied to `backup_engine.py`**: `DB_TARGETS` only backed up 4 DBs
   (intraday/swing/journal/outcome_store) — `options_paper_trading.db` and 5 other state DBs
   (options_learning, options_oi_history, regime_history, learning_shadow, forward_test) were never
   in the nightly backup at all. Added all 6. Ran a manual backup, verified OK. `tests/test_backup_engine.py`
   14/14 still pass; full suite unaffected (1836 passed / 9 skipped, same 1 pre-existing SQLite-version
   failure noted in HANDOVER.md).

**Separate real bug surfaced along the way (still unfixed, your call on priority):** position #11
(NIFTY BULL_CALL_SPREAD) references an already-expired contract (2026-09-15, 3 days stale). The
`manage` cron job's `TIME_STOP` exit fires every cycle but Angel no longer quotes expired tokens, so it
logs "legs unpriced" and skips forever — occupying one of `MAX_CONCURRENT=4` slots indefinitely and
silently blocking new trades. `options_paper_runner.py` has no settle-at-expiry-intrinsic fallback the
way `options_backtest.py` does. Left as-is per owner's explicit "don't touch it" instruction at the time.

**Open questions for you:**
1. Is manual reconstruction with approximated entry premiums (but real, verified tokens/strikes) an
   acceptable practice for a paper book, or should a wiped/partial position always be left absent rather
   than approximated — even when the approximation is disclosed in the row itself?
2. Want the settle-at-expiry-intrinsic fallback added to `options_paper_runner.py` (mirroring
   `options_backtest.py`'s approach), so an expired-and-unpriceable position doesn't block capacity
   forever?
3. Now that `backup_engine.py` covers all 10 state DBs, is 14-day retention (`DEFAULT_KEEP`) still right,
   or should options DBs (much smaller, cheap to keep longer) get their own retention window?


### 2026-11-05 — P5 capital raised to Rs4L (owner: "make 4L capital", "do it and test")
- Backtest (research_lab/round3/portfolio_as_coded/cap_sweep.py, as-coded P5, Nov-2023..Sep-2026): Rs4L 50/50 -> Rs7.02L, 21.2%/yr, 64% trades won, condor 26 trades/21 won, 0 margin skips (Rs2L had 8 skip days), worst month -3.6%, max daily DD -9.4%.
- Applied: momentum book rebased Rs1L -> Rs2L (`momentum_paper.py rebase --capital 200000`; INITIAL_CAPITAL 200_000); condor sleeve CONDOR_CAPITAL 1L -> 2L in vrp_lab/vrp_paper.py. Pre-change ledger backup /tmp/momentum_paper_trading.db.pre4L.
- Tests: test_momentum_paper + vrp tests 40/40 pass. Sizing check: 1 BANKNIFTY lot (~Rs1.79L peak margin) now fits the Rs2L sleeve alone, so condors no longer need the momentum book to be in cash.
- 2026-11-05 cleanup (owner: "remove older viveks and others"): cron lines commented out with "STOPPED 2026-11-05" — phase9_runner, vivek_paper_runner, intraday_paper_runner scan/squareoff (3 lines), intraday_alert, automate paper_scan. Kept: automate paper_monitor/paper_eod (stops for 3 open swing positions 63MOONS/ACUTAAS/ANANDRATHI), momentum_paper, vrp_paper, options_paper_runner. No files or ledgers deleted. Crontab backup /tmp/crontab.pre-cleanup-20261105.
- 2026-11-05 NSE AI terminal: new read-only endpoint GET /api/paper-trading/p5 (live_bridge._collect_p5 reads momentum + vrp ledgers) and a default "P5 Strategy" sub-tab on Paper Trading (capital/value/P&L, momentum regime + holdings + rebalances, condor positions + latest entry checks, backtest summary, retired-strategies list). swing-backend restarted; Vite dev hot-reloaded.
- 2026-11-05: also stopped crons learning_engine, self_learning_agents, apply_engine, shadow_book --score (they tuned retired books); backup /tmp/crontab.pre-learnstop-20261105. Deleted stray research_lab/round3/portfolio/coded.out.
- 2026-11-06 research rounds 6 + 6b (research_lab/swing_options_r6, research_lab/swing_r6b): 9 families, none PASS. Swing: PEAD proxy NEAR_MISS (+5.5%/yr, one trade = 76% of profit), trend-pullback NEAR_MISS (IS ~0, no edge over random leaders), VCP breakout FAIL (-7.9%/yr OOS), bear futures shorts FAIL (-36%/yr), index RSI2 mean-rev NEAR_MISS (+1.65%/yr, 13 trades), gap-and-go FAIL, trend template NEAR_MISS (+7.8%/yr, 37% win, 0.79 corr with momentum = worse momentum). Options buying: index trend debit spreads FAIL in all 24 configs incl. the live options_paper_runner rules (-23%/yr OOS) -> live debit book's +Rs34.8k likely luck; momentum-stock call spreads FAIL (-49%/yr).
- 2026-11-06 index dip-buying paper book added at owner's request (despite NEAR_MISS research: +1.65%/yr, 13 OOS trades, ~0 at ETF costs): index_dip/index_dip_paper.py (NIFTY RSI2<5 & >200DMA, exit close>5DMA or 10d, Rs2L sleeve, 0.2%/side, ledger ~/index_dip_paper.db), cron 09:40 weekdays (# swing-screener-indexdip), tests/test_index_dip_paper.py 6/6, shown in terminal P5 tab panel "NIFTY dip-buying" via /api/paper-trading/p5 index_dip. Separate from P5 capital (P5 Rs4L + dip Rs2L).
- 2026-11-10 terminal: P5 tab 'What happens next' box (/api/paper-trading/p5 next_steps; condor expiry from options_oi_history.db); owner asked to remove retired/old UI -> sidebar 'Retired (history)' group, Paper Trading Archive tabs, P5 'Retired strategies' and Home retired section removed from the UI (page files + routes kept); nav label 'Paper Trading'; top bar 'TRADING AI TERMINAL'.
- 2026-11-10 mid-month momentum entry backtest (research_lab/momentum_midmonth): FAIL pre-registered plateau (3/6). Instant re-entry on NIFTY>200DMA: IS 31.8% vs 27.1% but OOS 10.5% vs 18.1%, maxDD -24.4% vs -16.7% (2025 whipsaws); 3-5 day confirmations ~= base OOS. Kept month-end-only rule.
- 2026-11-10 options debit book halved: options_paper_runner.MAX_CONCURRENT 4 -> 2, plus MIN_REALIZED_TO_TRADE=20k safety stop (no new entries if booked P&L < Rs20k; exits still run). Reason: round-6 backtest of these rules lost money 2021-26.
- 2026-11-10 real journal: TDPOWERSYS (id 24) stop set to 610 on owner approval (backup /tmp/journal.pre-tdstop-20261110.db).
- 2026-11-10 code-review fixes (all 10): momentum_paper ratio-matching jumps on held names now FREEZE (PENDING_SPLIT) and auto-unfreeze only when the back-adjusted cache confirms the ratio (genuine crashes stay frozen); ambiguous ratio jumps excluded from ranking. options_paper_runner expiry settlement: not before 15:40 on expiry day, IST-normalised expiry-day close, live spot only on expiry day, reason always EXPIRY_SETTLE. live_bridge: stale-while-revalidate opt-in (swr=True only for "_raw"), max 2 background refreshes, clear_cache generation guard; P5 value marks momentum holdings at last cached close (via swing venv subprocess -- backend venv has no pandas), capitals read from engine source. PaperTrading.jsx: no early return on the retired swing overview; dead archive tabs/components removed (1637 -> ~455 lines). Tests: new test_options_expiry_settlement.py (6), test_live_bridge_cache.py (5), momentum test updated; full suite 2083 passed + known test_outcome_engine failure.
- 2026-11-13 real holdings (owner report): TDPOWERSYS averaged to 44 @ 792.78 (journal id 24; implied top-up 4 @ ~605.68; stop 610 kept). RELIANCE fully exited 2026-11-12 @ 1337 (98 @ 1289.95) +Rs4,610.90 gross -> journal id 27 CLOSED, removed from notify.HOLDINGS/HOLDINGS_META (long-term book now 5 holdings, Rs1,34,485). Journal backup /tmp/journal.pre-20261113.db.
