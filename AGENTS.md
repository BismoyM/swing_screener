# AGENTS.md — Shared Context for AI Agents

This file is the handoff protocol between **GitHub Copilot CLI** and **Codex**.
Both agents read this before starting any task.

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
