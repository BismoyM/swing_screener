# GAMMA MOVE STRATEGY — RESEARCH NOTES (Phase 1)

Research tier. Isolated from production. Nothing in this directory is wired
into any live system.

---

## 0. Provenance of the strategy description

The task referenced a podcast transcript from roughly 46:26 onward. **No
transcript file was present anywhere on this machine** — the filesystem was
searched and no such file exists in the repository, the home directory, or any
attachment path.

What is therefore treated as the source of truth is the **enumerated list of
14 rules supplied in the task text itself**. Throughout this study those are
cited as `[SOURCE]`. Where this document says "the source states X", it means
X appears in that enumerated list — not that the underlying recording was
independently consulted.

This matters for the final verdict and is restated in the conclusion.

Evidence classes used throughout:

| Tag | Meaning |
|---|---|
| `[SOURCE]` | Explicitly stated in the supplied strategy description |
| `[RESEARCH]` | External market/mechanics research |
| `[INFERRED]` | Our reading of an ambiguous statement in the source |
| `[OPERATIONAL]` | A number the source never gave, required to run code at all |

---

## 1. The strategy as stated

Restating the supplied rules verbatim in substance:

1. `[SOURCE]` Identify an important support or resistance level on the
   underlying/spot chart.
2. `[SOURCE]` The stock should be **near** that level. A stock mid-range is
   not a useful setup.
3. `[SOURCE]` Check options Open Interest around that price level.
4. `[SOURCE]` Identify the important/high-OI strike around the zone. The
   important OI can be *around* the level and **need not be exactly one
   strike**.
5. `[SOURCE]` At resistance, the examples use CALL options.
6. `[SOURCE]` At support, the examples use PUT options.
7. `[SOURCE]` Wait for confirmation rather than entering immediately.
8. `[SOURCE]` Confirmation = OI declining/unwinding **+** increased/abnormal
   option volume **+** corresponding price movement.
9. `[SOURCE]` The examples use a **15-minute option chart**.
10. `[SOURCE]` Stop loss = previous swing low **of the option being traded**.
11. `[SOURCE]` The move is expected quickly — generally within one day, at
    most around two.
12. `[SOURCE]` More effective after ~15 days of the contract have passed, i.e.
    roughly the final 1–2 weeks before expiry.
13. `[SOURCE]` Market-cycle/regime alignment is named as the missing
    component; Supertrend is mentioned as one possible expression.
14. `[SOURCE]` The mechanism is described as capturing rapid option-price
    movement associated with OI unwinding.

Explicitly **not** rules: the ~2x/3x outcomes in the examples. The source
gives **no profit target**. `config.target_pct` is therefore `None` and stays
`None`.

---

## 2. Options mechanics — external research

### 2.1 What "gamma move" actually refers to

Gamma is the rate of change of delta. It peaks for at-the-money options and
rises sharply as expiry approaches. An ATM option days from expiry has delta
that flips from ~0.2 to ~0.8 on a modest underlying move, so the option's
percentage price change massively exceeds the underlying's. That is the
mechanical basis for the "rapid option-price movement" in rule 14. `[RESEARCH]`

### 2.2 OI unwinding — what it does and does not tell you

Open Interest is the count of contracts outstanding. It rises when a trade
opens new contracts on both sides and falls when positions are closed.

The critical limitation: **OI is unsigned**. A fall in call OI at a strike is
consistent with

- short calls being bought back (bullish — the "short covering" reading the
  strategy relies on), **and**
- long calls being sold out (bearish/neutral).

The bhavcopy publishes no buy/sell attribution, so the strategy's directional
interpretation of falling OI is an **assumption**, not an observable.
`[RESEARCH]` This is a genuine epistemic limit on the strategy itself, not
merely on our test of it.

### 2.3 Theta near expiry

The source recommends the final 1–2 weeks. That is where gamma is largest —
and also where theta is largest. For an ATM option, time value decays roughly
with √T, so the daily decay rate accelerates sharply into expiry. A long
option held overnight in the final week pays a substantial and unavoidable
carry cost. A strategy that buys options in this window must generate moves
fast enough to outrun that decay — which is consistent with rule 11's
one-to-two-day expectation. `[RESEARCH]`

### 2.4 Intraday OI reliability

Publicly reported intraday OI is **provisional**. Institutional trades are not
confirmed by the clearing member until after the close, so intraday OI
snapshots (and therefore any intraday "OI unwinding" signal) are unreliable
until roughly 16:15 IST. The distortion is worst during expiry week — exactly
the window rule 12 recommends. `[RESEARCH]`

---

## 3. Data availability — what exists and what does not

### 3.1 The central limitation

**NSE publishes option Open Interest once per day, in the end-of-day
bhavcopy. Historical intraday (15-minute) option OI does not exist in any
free, authoritative archive and cannot be reconstructed after the fact.**

Rule 9 puts the entire setup on a 15-minute option chart, and rule 8 requires
observing OI *declining* on that chart. **The literal strategy is therefore
not testable with available historical data.**

What this study tests instead is an explicitly-labelled **daily-resolution
adaptation**: the same logical conditions (level proximity, OI wall, OI
decline, volume spike, price confirmation) evaluated on daily bars. This is a
genuine deviation from the described strategy and is flagged as such in every
result. It is not presented as a reproduction of the intraday method.

Three consequences follow, all unfavourable to reproducing the claim:

1. A daily bar cannot resolve intra-session sequencing, so a signal that would
   have fired at 11:00 can only be acted on at the next session's open.
2. By the next open, much of the move the strategy is designed to capture has
   already occurred — the daily adaptation systematically buys *after* the
   gamma move rather than during it.
3. Daily bars cannot tell us whether a stop was hit before or after a
   favourable excursion. Both bounds are therefore reported (§5.3).

### 3.2 What IS available, and was obtained

Two NSE archive endpoints were probed and both work from this machine:

| Era | Endpoint | Verified |
|---|---|---|
| 2024-01-01 → present | UDiFF `BhavCopy_NSE_FO_0_0_0_{YYYYMMDD}_F_0000.csv.zip` | yes |
| 2021-01 → 2023-12 | Legacy `historical/DERIVATIVES/{YYYY}/{MON}/fo{DDMONYYYY}bhav.csv.zip` | yes |

The UDiFF path returns 404 for all of 2023; the boundary is 2024-01-01. The
legacy path covers 2021–2023 completely. Together they give a genuine
five-year **daily** history.

**Downloaded and ingested:**

| Item | Value |
|---|---|
| Trading days | 1,410 |
| Date range | 2021-01-01 → 2026-09-18 |
| Option rows | 22,954,936 |
| Symbols with option data | 304 |
| Underlying symbol-days reconstructed | 274,357 |
| Download/ingest errors | 0 |

Fields available per option row: trade date, expiry, strike, option type,
OHLC, settlement price, traded volume, **open interest**, change in OI, lot
size (UDiFF) and underlying price (UDiFF only).

### 3.3 Schema differences and how they were reconciled

The legacy format has **no underlying price and no lot size**. Both were
recovered:

**Lot size** — recovered as the GCD of OI values within each
(symbol, expiry) group. Verified against known values: NIFTY = 75,
BANKNIFTY = 25, TCS = 300. Where an assumed lot size disagreed with the GCD,
the GCD proved correct and the assumption wrong.

**OI units** — the repository's own documentation contradicted itself on
whether OI is in shares or contracts. Resolved empirically: 99.6% of UDiFF OI
values are exact multiples of the lot size, versus 29.7% of volume values
(chance level). **OI is published in shares; volume is published in
contracts, in both eras.** `options_history.py`'s docstring is wrong on this
point; `options_backtest.py`'s warning is right.

This has limited downstream impact because every signal test in this study is
a **ratio** (OI % decline; strike OI vs chain median), and ratios are
unit-invariant. A lot-size recovery failure could only shift absolute floors,
never the signals.

### 3.4 Underlying price reconstruction (2021–2023)

The legacy bhavcopy has no spot price. Four reconstruction methods were
measured against the published `UndrlygPric` on 2024+ data, where both are
available:

| Method | Median abs error | p95 |
|---|---|---|
| Near-month futures close | 0.236% | 0.839% |
| Put-call parity on close | 0.209% | 1.283% |
| PCP on settlement (all expiries, 3 strikes) | 0.158% | 0.795% |
| **PCP on settlement (nearest expiry, 5 ATM strikes)** | **0.153%** | **0.580%** |

Final design:
- **close** = published `UndrlygPric` where available (2024+), else PCP-settle
- **open/high/low** = near-month futures bar rescaled by `close / futures_close`

Per-day rescaling means there is no roll discontinuity when the futures
contract changes. Risk-free rate is held at 6.5%; sensitivity is below 0.06%
for the sub-0.1-year tenors used.

This reconstruction is the **largest methodological assumption** in the study.
A robustness check restricted to 2024–2026 (where spot is published directly)
is reported so conclusions can be checked without it.

---

## 4. Transaction costs — researched rates

Indian option costs are levied on **premium turnover**, and two rates changed
inside the backtest window:

| Component | Until 2024-09-30 | From 2024-10-01 |
|---|---|---|
| STT (sell premium) | 0.0500% | **0.0625%** |
| Exchange txn charge | 0.0500% | **0.0495%** |
| SEBI turnover fee | ₹10/crore | ₹10/crore |
| Stamp duty (buy) | 0.0030% | 0.0030% |
| GST | 18% on (brokerage + txn + SEBI) | same |
| Brokerage | ₹20/order (both legs) | same |

Production's `options_paper_engine.calculate_option_charges` uses a flat 0.10%
option STT, which is **wrong for every period in this window**. `gamma_lab`
deliberately does not reuse it. (Production was not modified — see firewall.)

**Slippage is kept separate from statutory charges** so its contribution is
independently visible. The bhavcopy publishes no bid/ask, so any fill at a
printed OHLC price is a fiction; slippage is the stand-in and is applied
adversely on both legs.

---

## 5. Measured properties of the data that shape the design

### 5.1 Option intraday ranges are enormous

Measured across all liquid NIFTY option-days in the dataset
(volume ≥ 50 lots, close ≥ ₹2, n = 726,997):

| Liquidity filter | Median (low ÷ open − 1) | p10 |
|---|---|---|
| volume ≥ 50 lots | −14.8% | −44.1% |
| volume ≥ 200 lots | −17.1% | −47.0% |
| volume ≥ 1,000 lots | −20.9% | −51.9% |
| **volume ≥ 5,000 lots** | **−26.7%** | **−58.1%** |

18.5% of all liquid option-days — and **27.7% of the most liquid ones** — have
a session low at least 34% below that session's open.

This is not a data artifact: it gets *worse* with liquidity, because the most
liquid contracts are the cheap near-expiry ones with the largest percentage
swings.

**Implication.** Any long-option strategy with a stop placed a realistic
distance below entry will be stopped out on a large fraction of trades, purely
from normal intraday range. This is a direct arithmetic obstacle to a 77.56%
win rate and is the single most important measured fact in this study.

### 5.2 Position sizing genuinely binds at ₹1,00,000

NSE lots are indivisible. With a 2%-of-equity risk budget on a ₹1,00,000
account, the risk of a **single lot** frequently exceeds the entire budget —
especially for index options with wide swing-low stops. Naively flooring to
zero lots silently drops every expensive contract and keeps only cheap deep-OTM
ones, which is a severe selection distortion.

Handling: one lot is permitted when its risk stays within
`max_trade_risk_pct` (5%) of equity; otherwise the trade is recorded as
genuinely untradeable at this account size (`lot_unaffordable`) rather than
being silently resized.

### 5.3 Path dependency contaminates variant comparisons

In a capital-bound simulation, early losses shrink later positions, which
changes *how many trades the account can take at all*. Two variants can then
differ in trade count for reasons unrelated to signal quality.

Handling: all variant comparisons (exits, costs, regime, splits, sensitivity,
placebo) are run with **path-independent `unit` sizing** — exactly one lot per
trade, capital never binds. Win rate, profit factor and expectancy then measure
the signal alone. The ₹1,00,000 capital simulation is reported separately.

In `unit` mode, ending capital / ROI / CAGR / drawdown-% are meaningless and
are reported as `None` rather than as impressive-looking nonsense.

---

## 6. Plausibility of the published claim (prior analysis)

The claim states win rate 77.56% and profit factor 3.84 together. Those two
numbers jointly determine the payoff ratio:

```
PF = (WR × avg_win) / ((1 − WR) × avg_loss)
3.84 = (0.7756 × b) / (0.2244 × 1)   →   b ≈ 1.111
```

So the claim asserts average winners ≈ 1.11× average losers **while winning
77.56% of the time**.

For reference, a **zero-skill** target/stop system tuned to hit 77.6% of the
time produces a payoff ratio of about 0.28 and PF ≈ 0.95. The claim therefore
asserts roughly **4× the no-skill payoff at the same hit rate**. `[RESEARCH]`

A typical long-ATM-option profile is the opposite shape: win rate ~41–44% with
payoff ~1.3–1.4 — many small losses, occasional large wins. The claimed shape
(very high win rate *and* winners larger than losers, on long options) is
unusual enough to warrant specific scrutiny rather than assumption.

This is stated as a prior, not a conclusion. It did not influence any
threshold, and no parameter was tuned toward or away from the claim.

Common mechanisms that produce a claim of this shape in a flawed backtest, all
of which this implementation specifically guards against:

| Mechanism | Guard in this implementation |
|---|---|
| EOD OI triggering same-session entry | `entry_delay = 1`, enforced + tested |
| Unconfirmed S/R pivots (future bars) | fractal confirmation lag, enforced + tested |
| Exits at the bar's high | exits at close or stop only |
| LTP fills on illiquid strikes | volume/OI floors + participation cap |
| No or understated costs | dated statutory schedule + separate slippage |
| Overlapping trades counted independently | concurrency cap, explicit trade/session reporting |
| Optimisation on the full sample | chronological IS/OOS split + walk-forward |

---

## 7. Reproducibility

```bash
cd swing_screener/gamma_lab
export HOME=/root/Bismoy_new/bismoy

python3 fetch_raw.py                 # NSE archives  -> ~/gamma_lab_data/raw
python3 ingest.py                    # normalise     -> parquet/options
python3 data.py --underlying         # spot rebuild  -> parquet/underlying
python3 data.py --panel --partition  # panel + by-symbol partitions
python3 run_all.py --workers 6       # full experiment battery -> results/
python3 -m pytest tests/ -q          # unit tests
```

Every downloaded artifact lives outside the repository in `~/gamma_lab_data`.
No production file, database or scheduled job is read or written.
