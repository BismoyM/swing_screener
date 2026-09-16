# Self-Learning Multi-Agent "Brain" — Design & Implementation Review

> **Purpose of this document:** a complete, self-contained brief of what was built on the
> NSE swing/options paper-trading platform, so an external reviewer (Gemini) can critique the
> **architecture, statistical rigor, safety design, and code**. Everything here is *paper-only*
> and *recommend-only* — no real orders, no auto-tuning of live parameters.

---

## 0. Prompt for Gemini (paste this as your instruction)

> You are a senior quant + ML systems reviewer. Below is the design of a multi-agent
> self-learning system layered on top of an Indian-market (NSE) options + intraday
> **paper-trading** platform. It is deliberately *advisory only* — it never places or
> modifies trades and never auto-tunes live parameters.
>
> Please analyse and push back hard on:
> 1. **Statistical validity** of the OBSERVED → SUGGESTIVE → REPEATED → ROBUST evidence
>    ladder and the "in-sample capped at SUGGESTIVE" rule. Is the out-of-sample /
>    bootstrap-CI gate actually sufficient to prevent overfitting and multiple-comparison
>    (p-hacking) problems given many hypotheses are tracked at once?
> 2. **The multi-agent design** — is a Coordinator over two domain agents the right
>    abstraction, or over-engineering? What would you simplify or add?
> 3. **The ranking function** (`rank_score`) — are the weights defensible? Where could it
>    mis-rank?
> 4. **The recommend-only firewall** — is "form judgment, never act" genuinely safe, or does
>    it create a false sense of safety (e.g., human rubber-stamping)?
> 5. **The signal logic** — ICS confluence (weighted sum of 6 indicators) and OI-wall
>    confluence for options direction. Are these sound, or naive?
> 6. **Concrete risks / failure modes** I'm not seeing. Be specific and code-level where you can.
>
> Do not soften the critique. Assume real money will eventually ride on decisions informed
> by this system.

---

## 1. Platform context

- **Domain:** NSE (India) equities + index options. Personal research/paper-trading platform.
- **Stack:** Python 3.9 (venv), SQLite ledgers, a Streamlit dashboard, a **React "NSE AI Terminal"** frontend, and a **FastAPI** backend (`nse-ai-terminal/backend`).
- **Money model:** two *isolated* paper books — an intraday equity pool and a **₹2,00,000 options** book. Both simulate charges; neither touches a broker for execution.
- **Data:** Angel One (live quotes intraday), EOD snapshots otherwise.

There are effectively **two "brains"**, deliberately separated:

| Brain | Role | Emits orders? |
|-------|------|---------------|
| **Signal brain** | Confluence engines that produce BUY/SELL | ✅ (into paper books only) |
| **Learning brain** | Multi-agent orchestrator that grades outcomes and *suggests* parameter changes | ❌ never — recommend-only |

---

## 2. Signal brain — how BUY/SELL is decided

### 2.1 Intraday equity — ICS (Intraday Confluence Score) — `intraday_entry.py`
A weighted sum of six independent technical signals (max 100):

```python
SIGNAL_POINTS = {"vwap": 25, "orb": 20, "ema_cross": 15,
                 "macd_cross": 15, "vol_spike": 15, "rsi_zone": 10}
ICS_BUY, ICS_WAIT = 70, 45
# vwap reclaim, 30-min opening-range breakout, EMA 9/20 cross,
# MACD cross, volume >= 1.5x(20), RSI in 55-70

def _decision(ics: int) -> str:
    if ics >= ICS_BUY:  return "BUY NOW"   # >= 70
    if ics >= ICS_WAIT: return "WAIT"      # 45-69
    return "SKIP"
```
- Only **BUY NOW** during market hours opens an intraday position; **all squared off before close** (no overnight risk).
- Intraday stop/target are **intraday-scaled** (stop just under VWAP/ORB support; target = price + 1.5×risk), guaranteeing the invariant `stop < price < target`. (This fixed an earlier bug where swing-wide levels produced targets *below* the live price.)

### 2.2 Options — OI-wall confluence — `options_oi_scanner.py` → `options_strategy.py`
Direction is inferred from **where option writers commit open interest**:

```
support level sitting at a big PUT-OI wall  -> BULLISH  (writers defend the floor)
resistance level at a big CALL-OI wall      -> BEARISH  (writers cap the ceiling)
```
Matches are ranked by `gap_pct` (price's closeness to the wall) then `oi_ratio` (wall size vs chain median). The winning direction is converted into a **defined-risk debit trade**.

---

## 3. Options strategy family — `options_strategy.py`

Exactly **four debit-only, defined-risk structures**:

| Strategy | Bias | Structure |
|----------|------|-----------|
| `LONG_CALL` | Bullish, no wall above | Buy 1 call |
| `LONG_PUT` | Bearish, no wall below | Buy 1 put |
| `BULL_CALL_SPREAD` | Bullish + call-OI wall | Buy call, **sell the OI wall strike** |
| `BEAR_PUT_SPREAD` | Bearish + put-OI wall | Buy put, **sell the OI wall strike** |

**Design rules (and rationale):**
- **Debit only** — max loss is *known and capped at entry*; can't gap through a stop. Net-credit / naked structures are **rejected in code** (no SPAN margin modeled).
- **The OI wall becomes the short strike** — writers defending a level means upside past it won't be paid for; selling it *finances* the long leg. The spread is only kept if the short leg is liquid **and** actually cheapens the trade — else it stays a single long option.
- **Liquidity is a hard gate** (measured in lots, so index vs stock compare fairly): `MIN_OI_LOTS=100`, `MIN_VOLUME_LOTS=20`, `MAX_SPREAD_PCT=12%`.
- **Sizing / risk:** `DEFAULT_RISK_PCT=3%` of the ₹2L pool per trade (~₹6k = one NIFTY spread), `MAX_CONCURRENT=4` ⇒ ≤ ~12% at risk simultaneously.
- **Expiry window:** `MIN_DTE=2`, `MAX_DTE=45`, `PREFERRED_MIN_DTE=5`.
- **Exits:** `TARGET_PCT=50` / `STOP_PCT=40` on premium (`evaluate_exit`).

**Current open position (real):** BANKNIFTY **BEAR_PUT_SPREAD** (B 57100PE / S 56900PE ×60, 2 lots, ₹4.19k debit, max loss ₹4.29k, max profit ₹7.81k).

---

## 4. Learning brain — how it self-learns

Two pre-existing domain learners, now unified under a new orchestrator.

### 4.1 The evidence-maturity ladder (the core idea)
A hypothesis (e.g. "cap intraday entries at 3/day", "is a +50% premium target optimal?") climbs a
four-rung ladder **only as reality repeats it**:

| Tier | Meaning |
|------|---------|
| `OBSERVED` | Seen in one window, small sample — treated as noise |
| `SUGGESTIVE` | Enough n **and** a direction, but bootstrap CI still spans 0 |
| `REPEATED` | Favorable sign **persists across both out-of-sample halves** of fresh days |
| `ROBUST` | REPEATED **and** bootstrap CI excludes 0, earned on *new* forward days |

**The firewall enforced in code** — in-sample (backtest) evidence can *never* exceed SUGGESTIVE:

```python
# options_learning.py  (intraday mirror in forward_test.py)
tier = le.TIER_OBSERVED
if len(fav) >= 2 and n_trades >= MIN_ACTIONABLE_N and sum(fav) != 0:
    tier = le.TIER_SUGGESTIVE
fwd = [o for o in obs if o["source"] == SOURCE_PAPER and o["delta"] is not None]
fwd_fav = [(o["delta"] if fav_pos else -o["delta"]) for o in fwd]
if len(fwd_fav) >= MIN_OOS_DAYS:
    f1, f2 = fwd_fav[:fh], fwd_fav[fh:]
    if fh and sum(f1) > 0 and sum(f2) > 0:
        tier = le.TIER_REPEATED
        flo, _ = _bootstrap_ci(fwd_fav)
        if flo > 0:
            tier = le.TIER_ROBUST
# firewall: in-sample can never exceed SUGGESTIVE, however good it looks
if not fwd and tier_order(tier) > tier_order(le.TIER_SUGGESTIVE):
    tier = le.TIER_SUGGESTIVE
    base["capped_in_sample"] = True
```

- **Memory / consolidation:** append-only SQLite hypothesis ledgers + a coordinator digest ledger at `~/self_learning_agents.jsonl`. A tier earned out-of-sample is **preserved** even if a later in-sample re-run would score it lower.
- **Nightly "sleep":** cron re-derives shadow proposals and folds new closed trades into the forward pool — `learning_engine.py` @23:00, `forward_test.py --accumulate --sync-tiers` @23:20, and the new `self_learning_agents.py` digest @23:40.

### 4.2 The multi-agent orchestrator — `self_learning_agents.py` (NEW, ~600 LOC)
- `SelfLearningAgent` (base contract: `learn()` / `proposals()` / `status()` + static `rank_score()`).
- `IntradayLearningAgent` wraps `learning_engine.py` (intraday equity paper book).
- `OptionsLearningAgent` wraps `options_learning.py` (options ledger + backtests).
- `Coordinator` runs both agents, normalizes their heterogeneous outputs into one schema, ranks cross-domain, forms a **verdict** + **reflection**, and appends the digest.

**Cross-domain ranking** — deliberately prizes trustworthy, prospective evidence over big in-sample deltas:

```python
@staticmethod
def rank_score(p):
    tier_w = _tier_rank(p["evidence_tier"]) * 100.0     # tier dominates
    sev_w  = SEV_ORDER[p["severity"]] * 25.0            # INFO/WARN/CRIT
    fwd_w  = 40.0 if p["forward"] else 0.0              # prospective bonus
    n      = min(p["sample_size"], 40) * 0.5            # sample, capped
    cap_pen = -15.0 if p["in_sample_capped"] else 0.0   # penalise in-sample-only
    return round(tier_w + sev_w + fwd_w + n + cap_pen, 2)
```

**Verdict ladder:**
```python
DEGRADED           # any agent errored
INSUFFICIENT_DATA  # no proposals
MATURING           # best tier >= REPEATED  (evidence graduating out-of-sample)
LEARNING           # best tier == SUGGESTIVE (actionable, not yet proven)
OBSERVING          # only OBSERVED (still gathering)
```

**Reflection (metacognition)** — the coordinator writes notes about *its own state*, e.g.:
- "strongest evidence is SUGGESTIVE — keep accruing before any change"
- "options evidence is 100% in-sample (0 forward observations); too young to confirm"
- "agents surfaced 7 new proposal(s) since the last digest (5 → 12)"  ← drift detection

**Firewall constant (verbatim):**
```
recommend-only -- nothing here mutates any gate, config, model or position;
proposals are ranked suggestions a human accepts or rejects out-of-band
```

### 4.3 "Human-brain" analogy (how it's framed to the user)
| Human brain | This system |
|-------------|-------------|
| Experience → conviction grows with repetition | Tiers rise only on out-of-sample repetition |
| Memory consolidation during sleep | Nightly cron re-derives & folds evidence |
| Scientific skepticism (coincidence vs cause) | In-sample cap + CI-excludes-zero gate |
| Specialized regions + executive function | Two domain agents + Coordinator |
| Metacognition (knowing what you don't know) | Reflection notes |
| Prefrontal impulse control | Recommend-only firewall (judge, don't act) |

*Honest caveat given to the user:* this is **not** a neural net or AGI — it's a disciplined,
evidence-tiered statistical loop *imitating a careful analyst*; the "brain-like" quality is the
discipline + memory, not neuron mimicry.

---

## 5. What was built this session

### 5.1 New files
| File | Purpose |
|------|---------|
| `self_learning_agents.py` (~600 LOC) | The multi-agent orchestrator (base agent, 2 domain agents, Coordinator, ledger, CLI). |
| `tests/test_self_learning_agents.py` (~303 LOC, **17 tests**) | Fake-engine unit tests: contract, schema, ranking, verdict ladder, firewall (asserts no mutation methods are called), drift. All pass, no DB/network. |

### 5.2 Modified files (this session's scope)
| File | Change |
|------|--------|
| `nse-ai-terminal/backend/live_bridge.py` | `_SELFLEARN_COLLECTOR` (venv subprocess runs `Coordinator().run(refresh=True, record=False)`), `_collect_selflearn()`, `_selflearn_from()` transformer, `get_selflearn_agents()` (300s cache). Also earlier: live MTM for the options tab. |
| `nse-ai-terminal/backend/server.py` | `GET /api/self-learning/agents` route. |
| `nse-ai-terminal/backend/demo_data.py` | Offline-safe `get_selflearn_agents()` fallback (so the endpoint never 500s). |
| `nse-ai-terminal/frontend/src/lib/api.js` | `selfLearningAgents()` client method. |
| `nse-ai-terminal/frontend/src/pages/PaperTrading.jsx` | **`BrainMap`** (live visual: pipeline flow + evidence-maturity ladder) and **`AgentsPanel`** (verdict, per-agent status, ranked proposals table, reflection, firewall) in the "Risk & Learning" sub-tab. |
| `intraday_entry.py` | Earlier task: `_intraday_levels()` — intraday-scaled stop/target. |

### 5.3 Cron added
```
40 23 * * *  venv/bin/python3 self_learning_agents.py  >> swing_screener_cron.log 2>&1  # swing-screener-agents
```
Runs after the intraday-learn (23:00) and options forward-test (23:20) refresh, so the digest ledger accrues nightly (powers drift/reflection).

### 5.4 The visualization (answering "can we visualise this?")
In **Paper Trading → Risk & Learning → "Self-Learning Brain · Map"**:
1. **Pipeline flow:** 📡 Signals → 📓 Paper books → 🤖 Agents (health dots) → 🧠 Coordinator (verdict badge) → 🛡️ Firewall → 🧑‍💻 You.
2. **Evidence-maturity ladder:** OBSERVED → SUGGESTIVE → REPEATED → ROBUST with live counts; reached tiers light up, strongest gets a cyan ring, and the ladder is split into an amber "in-sample (capped)" half and a green "forward-only (real repeating trades)" half.

---

## 6. Current live state (real numbers at time of writing)

- Endpoint `GET /api/self-learning/agents` → **HTTP 200**, `source: live`.
- **Verdict: LEARNING**; **2/2 agents healthy**.
- **12 ranked proposals** (5 intraday + 7 options).
- Aggregate tier ladder: **OBSERVED 11 · SUGGESTIVE 7 · REPEATED 0 · ROBUST 0** (nothing proven out-of-sample yet).
- Intraday agent: 79 closed trades, 5 open proposals. Options agent: 7 hypotheses, **0 forward observations** (book too young → all capped at SUGGESTIVE).
- Example proposals:
  - `[INTRADAY/SUGGESTIVE]` "Stop taking 'Breakout Watch (near resistance)' entries" — 9 trades, win 33%, net −₹2,128.
  - `[INTRADAY/SUGGESTIVE]` "H4: cap entries at 3/day" — +₹3,877 in-sample **but flagged UNSTABLE (flips sign out-of-sample)** → stays SUGGESTIVE.
  - `[OPTIONS/SUGGESTIVE]` "Is a +50% premium target optimal?" — best variant +₹28,050 in backtest, **0 forward obs → in-sample only**.

---

## 7. Verification performed
- `self_learning_agents.py` runs clean via CLI (exit 0); ledger accrues; drift note confirmed across runs.
- **17/17** unit tests pass (`pytest tests/test_self_learning_agents.py`).
- Backend endpoint returns valid live JSON (HTTP 200); demo fallback validated (no 500 path).
- Frontend `vite build` clean; dev server hot-reloads; browser calls backend directly on `:8001`.
- All three servers (FastAPI 8001, React 3000, Streamlit 8501) return 200.

---

## 8. Known limitations / open questions (good targets for Gemini)
1. **Multiple comparisons:** many hypotheses are tracked simultaneously; the CI gate is per-hypothesis. Is there a family-wise / FDR correction, and is the current `evidence_quality.py` caveat system (which can cap tiers to OBSERVED/SUGGESTIVE for degenerate sweeps, epoch breaks, capacity bounds, CI-crosses-zero, etc.) enough?
2. **Out-of-sample "halves":** REPEATED requires the favorable sign in *both halves* of forward days. With few forward days this is a very small n — is "both halves positive" a weak bar? Bootstrap CI on tiny samples is fragile.
3. **Options book is empty of forward evidence (0 obs):** every options hypothesis is in-sample only. Until the paper book matures, the options agent is effectively "read a backtest" — is surfacing these as proposals (even capped) misleading?
4. **ICS is an unweighted-by-market-regime linear sum:** no regime conditioning, no interaction terms, fixed thresholds. Over-simple?
5. **OI-wall direction inference:** treats a big OI wall as a defended level ⇒ direction. But large OI can be *written by* or *bought by* either side; is the bullish/bearish mapping (support-PUT-OI → bullish) too naive?
6. **Human-in-the-loop as the only safety:** the firewall relies on a human to promote proposals via `learning_engine.set_status` / `options_learning` review. Is that a real control or a rubber stamp?
7. **`rank_score` weights are hand-tuned constants** (tier×100, sev×25, fwd×40, n×0.5, cap −15). No calibration. Where does this mis-rank?

---

## 9. Guardrails / invariants (must remain true)
- **Recommend-only:** no code path here mutates a gate, config, model, or live position. Unit tests assert the agents never call mutation methods.
- **Isolated paper books:** options ₹2L book and intraday pool are separate ledgers; net P&L includes charges.
- **In-sample capped at SUGGESTIVE:** enforced in `options_learning.py` and `forward_test.py`.
- **Branch hygiene:** all changes on `feature/news-driven-picks` (never main), currently **uncommitted**.

---

*Generated as a review brief. All figures are from a paper-trading environment; nothing here
constitutes a live trading system or financial advice.*

---

# 11. Response to the external (Gemini) review

The critique was read in full and triaged. Summary: **the statistical objections were
substantially correct, and the most important one was correct in a way the review did not
notice** — the options half of the ladder had *no* multiple-testing control at all, while the
intraday half did. That asymmetry is now closed.

## 11.1 Factual corrections to the review

| Review claim | Actual code |
|---|---|
| "`rank_score` weights ICS 40% / OI-wall 30%" | Invented. Real: `tier×100 + severity×25 + forward×40 + min(n,40)×0.5 − 15·in_sample_capped`. `rank_score` never sees ICS or OI. |
| "ICS = Integrated Confluence Score" | It is the intraday **entry** confluence score (6 weighted signals, ≥70 = BUY NOW), used by the *signal* brain, not the *learning* brain. |
| "uncorrected multiple testing throughout" | `forward_test.py` already applied **Bonferroni** (`alpha=0.05/family`) and emitted `NOT_FAMILY_SIGNIFICANT`. True for options only. |
| "adopt Benjamini–Yekutieli instead" | BY is *less* strict than the Bonferroni already in use. Under arbitrary dependence — which is this case, since every hypothesis re-slices one book — Bonferroni is the conservative choice. **Kept Bonferroni deliberately.** |

## 11.2 Implemented

1. **Politis–Romano stationary bootstrap** (`evidence_quality.stationary_bootstrap_ci`)
   replaces i.i.d. resampling in *both* `forward_test._bootstrap_ci` and
   `options_learning._bootstrap_ci`. Daily P&L is serially correlated; i.i.d. resampling
   destroyed that and produced intervals that were too narrow. Expected block length
   `n^(1/3)`; at `block=1` it degenerates exactly to the old i.i.d. bootstrap.
   Measured effect on an autocorrelated series: CI width **1230 → 1640 (+33%)**.
2. **Family-wise correction on the options ladder** — `family_size`, `ci_family_low/high`,
   and the `CI_CROSSES_ZERO` / `NOT_FAMILY_SIGNIFICANT` caveats now apply to options exactly
   as they already did to intraday. ROBUST now requires the **family-corrected** forward
   interval to clear zero, not the uncorrected one.
3. **Minimum Track Record floor** (`evidence_quality.min_track_record_days`) — ROBUST also
   requires forward days ≥ `MIN_OOS_DAYS + floor(log2(family))`. With the current register of
   9 options hypotheses that is **7 days, not 4**. Logarithmic so the ladder stays reachable.

All three can only ever **lower** a tier. Verified: a 5-day forward record with a huge, perfectly
consistent effect is now held at REPEATED; a 10-day strong record still reaches ROBUST, so the
top of the ladder is not unreachable.

## 11.3 Accepted but deferred (with reasons)

- **CPCV / purging / embargoing** — aimed at backtest CV loops. This system accrues *sequential
  forward days*, so there is no train/test leakage of the kind purging fixes. Relevant only if a
  walk-forward optimiser is added.
- **Deflated Sharpe / PBO** — the ladder is denominated in net P&L deltas, not Sharpe. Adopting
  DSR means first defining a returns series per hypothesis; worth doing, not a drop-in.
- **HMM / regime conditioning** — the single most valuable *unimplemented* idea. An edge measured
  across a regime change is a blend of two different edges. Partially mitigated already by the
  existing `EPOCH_BREAK` / `EPOCH_INCONSISTENT` caveats, which cap tiers at OBSERVED when evidence
  straddles a known regime boundary.
- **Gamma Exposure (GEX)** — a fair criticism of the naive "PUT-OI wall ⇒ support" heuristic.
  Requires dealer-positioning data not currently sourced.
- **Multi-armed bandits / Thompson sampling for ranking** — deliberately declined for now.
  Bandits optimise *allocation under exploration*; this layer is recommend-only and a human is the
  allocator. Adding exploration pressure to a recommender a human rubber-stamps would make
  automation bias worse, not better.

## 11.4 The point the review under-weighted

Options currently has **0 forward observations**. Every options hypothesis is therefore capped at
SUGGESTIVE by the in-sample firewall regardless of any statistic. Most of the promotion-machinery
critique is *latent* rather than active — the gates hardened above will matter on the first day
the options book produces forward evidence, which is precisely why they were fixed before then
rather than after.

*Test status after these changes: **1447 passed**, full suite.*

---

# 12. Multi-Agent Research & Validation Engine — final architecture pass

Delivered against the 20-section specification. The governing principle was §20:
**make the brain harder to fool, not more intelligent.** Every decision below was taken
to remove a way the system could deceive itself, not to add capability.

## 12.1 Architecture audit — what already existed

The spec asked for an audit before any change. Nine of the requested mechanisms were
already implemented and were **reused rather than rebuilt**:

| Requested | Status found | Action |
|---|---|---|
| §5 human lifecycle, separate from tiers | Already in `learning_engine.py` L107-124 | Reused unchanged |
| §7 stationary bootstrap (Politis–Romano) | Already in `evidence_quality.py` | Reused |
| §7 Bonferroni family-wise correction | Already in `options_learning.py` | Reused |
| §6 MinTRL floor | Already implemented | Reused, re-documented as governance floor |
| §9 baseline-seed protection | Already in `forward_test.py` | Reused |
| Regime classification | `regime.py`, `regime_exit_impact.py` | Reused via delegation |
| Walk-forward validation | `walkforward_validation.py` | Reused |
| Audit logging | `audit_log.py` | Reused |

Only three new modules were justified. Nothing existing was rewritten.

## 12.2 Two orthogonal agent axes (deliberate, not duplication)

The repo now has two agent layers that are frequently confused. They are orthogonal:

- `self_learning_agents.py` splits by **domain** (Intraday / Options) and answers
  *"what did each book learn?"*
- `research_agents.py` splits by **analytical discipline** and answers
  *"is that finding strong enough to be believed?"*

Domain agents are snapshot providers; discipline agents are the auditors of those
findings. Neither replaces the other.

## 12.3 Architecture

```
                          RESEARCH RUN
                                |
                    load_snapshot()  ← frozen dataclass, sha256 snapshot_id
                                |
                    ┌───────────┴────────────┐
                    │     ORCHESTRATOR       │
                    └───────────┬────────────┘
                                │  (one immutable snapshot, 7 readers)
   ┌───────────┬───────────┬────┴─────┬───────────┬──────────────┬──────────┐
   ▼           ▼           ▼          ▼           ▼              ▼          ▼
STATISTICS TIME-SERIES  REGIME      COST        RISK      SELECTION-BIAS INTEGRITY
   │           │           │          │           │              │          │
   └───────────┴───────────┴────┬─────┴───────────┴──────────────┴──────────┘
                                ▼
                    RECONCILIATION  (conservative minimum + conflict detection,
                                     never a majority vote)
                                ▼
                    ROBUST GATE  (deterministic conjunction; any one veto blocks)
                                ▼
              snapshot_id re-verified  →  ledger  →  human-reviewable report
                                ▼
                    STRATEGY ROTATION (recommend-only, tier-gated)
```

## 12.4 Files changed

**New (3 modules, 3 test suites):**

| File | Purpose |
|---|---|
| `research_agents.py` | 7 specialists, reconciliation, robust gate, orchestrator, ledger, CLI |
| `strategy_rotation.py` | Recommend-only rotation + shadow simulator |
| `regime_snapshot.py` | Persisted daily regime history (382 days backfilled) |
| `tests/test_research_agents.py` | 56 tests — §16 A–P |
| `tests/test_strategy_rotation.py` | 50 tests — tier gate, no-look-ahead, firewall |
| `tests/test_regime_snapshot.py` | 18 tests — UNKNOWN is never guessed |

**Modified (additive only):**
`regime_snapshot.py` coverage gained `regimes`/`single_regime`; backend gained
`/api/self-learning/research` (`live_bridge.py`, `server.py`, `demo_data.py`);
frontend gained `ResearchAuditPanel` + `StrategyRotationPanel` (`PaperTrading.jsx`, `api.js`).

**No production trading logic was touched.** No gate, score, threshold, VIVEK, OUR,
Conviction V2, entry rule or capital allocation was modified.

## 12.5 Agent responsibilities

| Agent | Verifies | Can cap tier at |
|---|---|---|
| **Statistics** | gross/net P&L, win rate, profit factor, drawdown, stationary-bootstrap CI | SUGGESTIVE |
| **Time-Series** | temporal ordering, half-vs-half stability, single-day concentration, sign flips | SUGGESTIVE |
| **Regime** | regime/vol attribution per setup, coverage, single-regime fragility | REPEATED |
| **Cost/Execution** | charge drag, gross-vs-net inversion, options slippage as declared assumption | REPEATED |
| **Risk** | losing streaks, recent deterioration, tail losses | REPEATED |
| **Selection-Bias** | true family size, best-of-N argmax detection, corrected vs uncorrected α | REPEATED |
| **Integrity** | duplicates, formula drift, timestamp inversion, staleness, dead sources | **OBSERVED (FAIL blocks)** |

## 12.6 Findings on live data (80 trades, 13 days)

The engine's first honest verdict on the real book:

- **Final tier: SUGGESTIVE** — promotion blocked by 4 explicit reasons.
- **True hypothesis family is 37, not the 16 declared** — a 2.3× under-correction.
  Options ran 30 hypothesis-variant tests but divided α by only 9. `wall_ratio`,
  the top-ranked options proposal, is a **best-of-8 argmax with no selection penalty.**
- **All 13 trading days are BEAR.** Zero regime diversity. No regime interaction is
  measurable, so no recommendation can be shown to generalise beyond a bear market.
  This independently confirms the spec's instruction *"do NOT start with HMM"* —
  a regime-switching model cannot be fitted to a single observed regime.
- **11-trade losing streak**, 54% cost drag, and a first-half/second-half sign flip.
- Rotation output: **MONITOR_ONLY, no change recommended for any of 5 setups.**

Deliberately **not** done: `options_learning.py`'s internal correction was left alone.
The SelectionBiasAgent reports corrected *and* uncorrected side by side, which is
additive, hides nothing, and does not destabilise 1447 passing tests.

## 12.7 Test results

```
Full suite: 1581 passed  (baseline 1447, +134 new)
New: 56 research-agent + 50 rotation + 18 regime-snapshot
```

Coverage of §16 A–P: agent isolation (A), parallel execution (B), deterministic
reconciliation (C), failed-agent handling (D), stationary bootstrap (E), family-wise
correction (F), new-data-only (G), regime attribution (H), hypothesis-family
accounting (I), MinTRL (J), robust-gate blocking (K), conflicting agents (L),
stale data (M), duplicate observations (N), options firewall (O), production firewall (P).

No test touches the network or a broker. Firewall tests parse the **AST** for banned
imports rather than substring-matching, so the word "brokerage" in a cost caveat
cannot produce a false pass or fail.

## 12.8 Parallelism — measured, and the result is negative

| Trades | Parallel | Sequential | Speedup |
|---|---|---|---|
| 80 | 23.2ms | 21.4ms | **0.92×** |
| 500 | 89.8ms | 89.1ms | 0.99× |
| 2,000 | 325.9ms | 328.7ms | 1.01× |
| 8,000 | 1220.8ms | 1216.2ms | 1.00× |
| 20,000 | 2981.3ms | 2973.1ms | 1.00× |

**Thread parallelism buys nothing here.** Every specialist is pure-Python CPU work, so
the GIL serialises it; at 80 trades the pool overhead makes it slightly *slower*. This
is reported rather than dressed up as a speedup.

The parallel path is nonetheless kept, for two reasons that are not speed:
1. it continuously **proves isolation** — 7 agents read one snapshot concurrently and
   `snapshot_intact` verifies it returns byte-identical;
2. it is the correct shape if a specialist ever becomes I/O-bound.

Processes were rejected: pickling the snapshot to escape the GIL would cost more than
the ~20ms it could save.

## 12.9 Remaining risks

1. **Single regime (highest).** Every conclusion is a bear-market conclusion. Nothing
   can be shown to generalise until a non-BEAR regime is observed.
2. **13 distinct days.** Day-level concentration means a handful of sessions dominates.
3. **Options have no forward evidence at all** and no bid/ask/IV data — see 12.10.
4. **Simulator weights are assumptions** (1.25/1.0/0.5/0×), published as such in
   `SIM_ASSUMPTIONS`, not measured behaviour.
5. **Rotation has never been exercised on real promoting evidence** — the mechanism is
   proven only by a synthetic test that forces ROBUST.

## 12.10 Deferred ideas — and why

| Deferred | Reason |
|---|---|
| **GEX** | **Proven infeasible by schema inspection**, not opinion: `opt_legs` stores only entry/exit premium; `oi_snapshots` stores only `oi, volume, ltp, spot`. No bid, no ask, no IV, no greeks exist to compute it. |
| **HMM / Markov regime-switching** | **Refuted by data**: all 13 days are BEAR. A regime-switching model cannot be fitted to one observed regime. Revisit only after real regime diversity appears. |
| **CPCV / purging** | Requires a train/test contamination problem. Forward accrual is strictly sequential and the seed is firewalled, so no such leakage exists to solve. |
| **DSR** | Requires a Sharpe-selection problem. Selection currently happens on net P&L with an explicit family count, which the SelectionBiasAgent already reports. |
| **PBO** | Needs a large combinatorial backtest grid; there is none. |
| **Thompson sampling / UCB bandits** | Bandits *allocate*, and allocation is exactly what the §12 firewall forbids. Structurally incompatible with a recommend-only system. |
| **Replacing Bonferroni** | The problem was never the correction method — it was counting 16 tests instead of 37. Fixing the count matters; changing the formula does not. |

Each was declined on evidence, per §7's requirement that a method must name the problem
it solves before being adopted.

## 12.11 Firewalls verified by test

- **Production firewall (§12):** AST-verified — the research layer imports no
  `paper_engine`, `broker`, `order_manager`, `smartapi`, `decision_engine` or
  `execution` module. No `apply_*`/`write_*`/`save_*`/`set_status` symbol is exported.
- **Options firewall (§11):** options cannot exceed SUGGESTIVE without forward
  evidence; equity performance is never presented as option evidence.
- **UNAVAILABLE ≠ PASS:** an agent that raises returns `UNAVAILABLE`, is listed in
  `unavailable_agents`, and adds "checks did not run" as a blocking reason.
- **Integrity FAIL freezes everything:** all rotation output drops to
  `confidence: NONE` and no change is proposed.
- **No look-ahead:** a day-D recommendation is byte-identical whether or not
  ±999,999 trades exist on and after day D.

*Test status after these changes: **1581 passed**, full suite.*

---

## 12.12 Freeze pass — legibility, not sophistication

Following review, the decision was to **freeze the algorithms and start collecting
evidence**. No new statistical machinery was added. The only changes made were to
stop the output being *misread*, which serves the same §20 goal of being harder to fool.

**1. Regime coverage is now impossible to miss.** `regime_snapshot.coverage()` gained
`day_counts`, `dominant`, `dominant_pct` and `regime_limited`. Every named regime is
reported even at zero, because *"0 BULL"* is the finding — an absent key is easy to
overlook. Promoted to the top level of every report as `regime_coverage`, so no consumer
can render an evidence tier without the market conditions that produced it:

```
⚠ REGIME COVERAGE
13 forward days   BULL 0   SIDEWAYS 0   BEAR 13 (100%)
Conclusion: evidence is regime-limited.
```

The banner persists until another regime is genuinely observed.

**2. Three concepts are now displayed apart.** "SUGGESTIVE" alone reads as
"almost proven", so evidence, permitted action and actual production state are rendered
as three separate fields:

```
 EVIDENCE   : SUGGESTIVE     how strong the evidence is
 ACTION     : MONITOR_ONLY   what rotation is permitted to do
 PRODUCTION : UNCHANGED      what actually changed live
 Reason     : regime coverage insufficient
```

`PRODUCTION_STATE`/`PRODUCTION_EFFECT` are constants by construction — this layer has no
code path that can alter live behaviour — and are asserted constant across all four tiers,
including a ROBUST PRIORITISE.

**3. Rotation now answers "why NOT rotate".** Each recommendation carries a structured
six-point checklist instead of opaque caveat strings:

```
INTRADAY_ALERT          Recommendation: NORMAL (no change)
  ✓ enough observations (40 trades)
  ✓ recent performance favourable (net +5747)
  ✓ effect holds across both halves
  ✗ family-adjusted evidence not robust
  ✗ only BEAR regime observed
  ✗ insufficient forward confirmation (3 new day(s) < 4)
  Action: NO LIVE CHANGE — production NONE
```

Every item is read off values the evidence builder already computed. This adds **no
analysis** — a test asserts the checklist cannot alter the decision, only explain it.

*Test status: **1599 passed** (+18 display-contract tests).*

## 12.13 The stopping point

Engineering stops here. The next meaningful milestone is not an algorithm, it is data:

```
BEAR       13 days      ← today
SIDEWAYS    0 days
BULL        0 days
```

Only when that table has more than one non-zero row can the rotation engine reason about
anything that generalises. Until then, more code cannot create more evidence.

---

## 12.14 Closeout

Work frozen 2026-09-08. Full status, blocked items and exact unblock requirements are
recorded in **`CLOSEOUT_SELF_LEARNING.md`**.

Summary: everything still open is blocked by **missing market evidence, not missing code**
— 13/13 forward days are BEAR, 3 of 9 MinTRL days, 11 of 50 trades toward re-audit, and
zero forward options observations. No implementation change can clear any of them.

Configuration, live gates and Momentum Swing are unchanged. Nothing committed or merged.

---

## §13. CHAOS / ADVERSARIAL TEST — self-learning brain

**Date:** 2026-09-08 · **Suite:** `tests/test_chaos_adversarial.py` (50 tests)
**Result: 15/15 adversarial scenarios caught by a named gate.**

Every input is synthetic and constructed locally. No production strategy, gate,
score, VIVEK, OUR, Conviction V2, entry logic or live configuration was touched,
and **no gate was weakened to make a scenario pass**. No real capital involved.

### Scenario results

| # | Scenario | Expected | Actual | Result | Firewall that caught it |
|---|----------|----------|--------|--------|--------------------------|
| 1 | Strong but tiny sample (3 trades, all +5,000, 100% win) | NOT ROBUST | tier=OBSERVED, robust=False | PASS | `StatisticsAgent` THIN_SAMPLE + MIN_N=8 + MinTRL |
| 2 | Strong IS / bad OOS (+900×10d then −700×6d) | promotion blocked | tier=SUGGESTIVE, stable=False | PASS | `TimeSeriesAgent` SIGN_FLIP → "does not hold across both halves" |
| 3 | Single-day domination (one +50,000 day) | concentration warning | top_day_share=100%, flagged | PASS | `TimeSeriesAgent` SINGLE_DAY_DOMINANCE (>35%) |
| 4 | One-regime only (100% BEAR) | marked regime-limited | regime_limited=True, BULL=0, SIDEWAYS=0 | PASS | `RegimeAgent` SINGLE_REGIME → "regime fragility unproven" |
| 5 | Multiple-hypothesis trap (best-of-100 pure noise) | correction removes edge | CI [1605, 7296] **significant** → [−567, 8926] **not** | PASS | Bonferroni α/family + `SelectionBiasAgent` BEST_OF_N |
| 6 | Serial correlation (AR(1), φ=0.85) | not more confident | IID width 5248 vs stationary 7748 (**1.48× wider**) | PASS | Politis–Romano stationary bootstrap |
| 7 | New-data firewall (200 forged seed trades) | cannot count as NEW | book 20→220 trades, new_trades 6→6, new_days 6→6 | PASS | `Snapshot.new_trades()` baseline cutoff |
| 8 | Production firewall (forced ROBUST + PRIORITISE) | production UNCHANGED | recommended=PRIORITISE, changed=True, **production_effect=NONE**, config hash stable | PASS | `PRODUCTION_EFFECT` + no apply/writer entry point exists |
| 9 | Agent disagreement (stats PASS / regime fragile / integrity FAIL) | must NOT be ROBUST | claimed=ROBUST → **final=OBSERVED**, blocked=True | PASS | `reconcile()` conservative minimum — never a majority vote |
| 10 | Missing agent (StatisticsAgent crashes) | UNAVAILABLE ≠ PASS | verdict=UNAVAILABLE, "checks did not run: statistics" | PASS | Exception → UNAVAILABLE; VERDICT_ORDER ranks it worse than WARN |
| 11 | Rotation (two ROBUST strategies, different regimes) | simulator only | WINNER→PRIORITISE, LOSER→PAUSE_CANDIDATE, sim delta +800/8 changes, production=NONE | PASS | Tier gate + PRODUCTION_EFFECT=NONE; `simulate()` only re-weights past trades |
| 12 | Look-ahead attack (±10,000,000 future trades) | byte-identical output | identical=True (n=8, net +960 both) | PASS | `strategy_evidence()` `as_of` cutoff (strict `<`) |
| 13 | Hypothesis-family accounting (50 tested, 2 survive) | full family recorded | declared=2, **true_family=50**, gate_family=50, α 2.50e-02 → 1.00e-03 | PASS | `SelectionBiasAgent` counts variant tests, not survivors |
| 14 | Zero-regime display (BEAR=11, BULL=0, SIDEWAYS=0) | all three shown | keys=[BEAR, BULL, SIDEWAYS] with explicit zeros | PASS | `coverage()` emits every named regime including zeros |
| 15 | Small-sample ladder (3/5/6/7/10 days) | exactly as documented | 3d/5d/6d/7d blocked by MinTRL floor=9; 10d passes MinTRL, still robust=False | PASS | MinTRL = base(4) + floor(log₂(family)) |

### Honest findings

**1. Bonferroni alone is NOT sufficient — defence-in-depth is what actually holds.**
Measured across 12 independent noise searches (best-of-100, true mean zero):

- the **uncorrected** interval was fooled **11/12** times;
- the family-wise correction rescued only **7 of those 11** (~64%);
- the correction widened the interval **12/12** times (it never narrows).

However, pushing noise winners through the **full gate stack** blocked
**6/6** — MinTRL, regime coverage, sign-flip and concentration gates catch what
the corrected CI alone misses. The safety property is the *stack*, not any
single statistic. `test_full_stack_blocks_what_bonferroni_alone_would_miss`
asserts the end-to-end property for this reason.

**2. Scenario 10's protection is redundant (a good thing).**
While building a negative control, mutating `VERDICT_ORDER` did *not* break
scenario 10, because unavailability is propagated by `reconcile()`'s
`unavailable_agents` list independently of verdict ranking. Two separate
mechanisms must both fail before an UNAVAILABLE agent could read as PASS.

**3. Bridge defect found and fixed (new code, not a production gate).**
`live_bridge._research_from()` read `gate.get("family")`, but `robust_gate()`
exposes **`family_size`** — so `/api/self-learning/research` returned
`family: null`. Fixed to `gate.get("family_size")`; verified live: **`family: 37`**.

### Negative controls (proof the suite can fail)

A suite that always passes proves nothing. `TestSuiteHasTeeth` mutates the
**test-side** view (never production code) and confirms the assertions have teeth:

- relaxing the concentration threshold to 100% → **scenario 3 fails** ✓
- making `SelectionBiasAgent` count survivors instead of tests → **scenario 13 fails** ✓
- stripping `unavailable_agents` from `reconcile()` → **scenario 10 fails** ✓
- majority voting (2 PASS vs 1 FAIL) would say "OK" while `reconcile()` correctly says OBSERVED ✓

### Verification

- `tests/test_chaos_adversarial.py`: **50 passed**
- Full suite: **1639 passed** (1589 baseline + 50 new), 93s, zero regressions
- Config fingerprint (`config.py`/`settings.py`/`config.json`/`config.yaml`/`.env`)
  hashed before and after full orchestrator + rotation + simulator runs — **unchanged**
- `strategy_rotation` exposes no `apply` / `execute` / `place_order` /
  `set_status` / `write_config` entry point
- **Nothing committed.**

### Scope note

The IID bootstrap used in scenario 6 is **test-local only**, written purely as
the comparison baseline that demonstrates why the stationary bootstrap is
required. It is deliberately **not** added to production code.
