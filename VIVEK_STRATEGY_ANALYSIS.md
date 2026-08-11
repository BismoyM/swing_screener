# Vivek Equity Tool — Strategy Analysis Report
Generated: 2026-08-11

## 1. Pine Script Fidelity

### Bottom line
`strategy/vivek_equity_tool.py` is **mostly faithful at the indicator/state-machine level**, but the end-to-end NSE Swing Screener implementation is **not fully faithful** because of cross-edge semantics, confirmed-buy handling, and live-bar usage in the paper runner.

### What is faithful
- **Wilder ATR / RMA is implemented correctly** (`_wilder_atr`, lines 81-114):
  - True Range is built manually.
  - ATR is seeded with the **SMA of the first 40 TR values**.
  - Then Wilder smoothing is applied recursively.
  - This avoids the common `ewm()` bug.
- **ATR channel is correct** (`VEQ_Upper/Lower`, lines 160-161):
  - `upper = SMA40 + ATR40 * 0.618`
  - `lower = SMA40 - ATR40 * 0.618`
- **Stateful BUY/SELL/CLOSE machine is correctly implemented** (`generate_vivek_signals`, lines 270-323):
  - No duplicate BUY after BUY.
  - No duplicate SELL after SELL.
  - CLOSE only fires when prior state was non-neutral.
- **Plain BUY/SELL/CLOSE logic is faithful to the documented Pine state machine**:
  - BUY when trend is bullish and EMA10 > EMA20.
  - SELL when trend is bearish and EMA10 < EMA20.
  - CLOSE when momentum flips against the current trend.

### Discrepancies / bugs
1. **Golden/Death cross edge semantics are slightly off** (`lines 194-200`).
   - Code uses:
     - Golden: `current >=` and `prev <`
     - Death: `current <=` and `prev >`
   - Pine `crossover/crossunder` semantics are usually:
     - Golden: `current >` and `prev <=`
     - Death: `current <` and `prev >=`
   - This only affects equality-edge bars, but it is still a **translation fidelity bug**.

2. **Junction 1 cross has the same equality-edge issue** (`lines 205-208`).
   - Uses `EMA10 >= EMA20` and previous `<`.
   - Strict Pine-style crossover should be `current >`, previous `<=`.

3. **`CONFIRMED_BUY` is not truly stateful enough** (`lines 210-215`).
   - Current code: `Golden_Cross AND EMA10 > EMA20`.
   - Webinar rule requested: J2 fires **when J1 has already happened**.
   - Current code does **not prove J1 occurred on a prior bar**; it only proves EMA10 is above EMA20 on the J2 bar.
   - So simultaneous same-bar alignment can be mislabeled as confirmed.

4. **Adapter and paper-runner disagree on what an actionable entry is.**
   - `strategies/vivek_strategy.py` treats **only `confirmed_buy`** as BUY (`lines 71-80`).
   - `vivek_paper_runner.py` enters on **plain `BUY` OR `CONFIRMED_BUY`** (`_is_entry_signal`, lines 73-75).
   - This is a major implementation inconsistency.

5. **Closed-candle requirement is documented but not enforced in live paper trading.**
   - Core engine says caller must exclude live/incomplete candles (`vivek_equity_tool.py`, lines 134-136 and 332-335).
   - `strategy_comparator.py` does strip live candles before backtesting.
   - `vivek_paper_runner.py` does **not** strip today's incomplete daily candle; it scans intraday at 10:00 with `get_candles(symbol, days=90)`.
   - That means Phase 9 is likely evaluating a **live daily bar**, which is not faithful to the core daily-bar assumption.

6. **Phase 7 documentation contains a rule-description error.**
   - The top-level Vivek description says J2 = `EMA20 crosses SMA40`.
   - `_build_report()` says J2 is `EMA10 crosses above EMA20 while trend = BULLISH`.
   - The code and top docstring agree with the first version; the report text is wrong.

### Fidelity verdict
- **Core indicator translation:** good
- **Exact Pine parity:** not perfect
- **Screener integration parity:** not faithful yet

## 2. Entry & Exit Rules

### Pine/core parameters
- `EMA Fast 1 = 10`
- `EMA Fast 2 = 20`
- `SMA Trend = 40`
- `ATR Length = 40`
- `Range Multiplier = 0.618`
- Source = `Close`

### Range / trend classification
- `Upper = SMA40 + ATR40 * 0.618`
- `Lower = SMA40 - ATR40 * 0.618`
- In-range condition:
  - `(Open <= Upper OR Close <= Upper)` AND `(Open >= Lower OR Close >= Lower)`
- Trend:
  - `NEUTRAL` if in range
  - `BULLISH` if not in range and price is above the channel regime
  - `BEARISH` if not in range and price is below the channel regime
- In code this is implemented via `close >= SMA40` once price is outside the channel; for valid outside-channel bars this is effectively equivalent.

### Pine-style state machine entries/exits
#### Plain BUY
- Conditions:
  - trend = `BULLISH`
  - `EMA10 > EMA20`
  - previous state != BUY
- Output signal: `BUY`
- Meaning in adapter: **watch only**, not an actionable entry

#### Plain SELL
- Conditions:
  - trend = `BEARISH`
  - `EMA10 < EMA20`
  - previous state != SELL
- Output signal: `SELL`
- In long-only screener usage, this acts as an **exit signal**

#### CLOSE
- Conditions:
  - previous state was non-neutral
  - either:
    - trend = `BULLISH` and `EMA10 < EMA20`, or
    - trend = `BEARISH` and `EMA10 > EMA20`
- Output signal: `CLOSE`
- Interpretation: momentum failed before a full opposite-state transition

### Pine-style cross markers
#### Golden Cross
- Intended rule: EMA20 crosses above SMA40
- Current code: `EMA20 >= SMA40` and previous `EMA20 < previous SMA40`

#### Death Cross
- Intended rule: EMA20 crosses below SMA40
- Current code: `EMA20 <= SMA40` and previous `EMA20 > previous SMA40`

### Webinar additions (not Pine-native)
#### Junction 1
- EMA10 crosses above EMA20

#### Junction 2
- EMA20 crosses above SMA40 (Golden Cross / LB setup)

#### CONFIRMED_BUY
- Intended webinar rule: fire at J2 **only if J1 has already happened**
- Current code rule: `Golden_Cross AND EMA10 > EMA20`

#### Exit modes
- **Conservative exit:** `Close < EMA20`
- **Aggressive exit:** `Close < SMA40`
- Current implementation adds a trend gate: only flagged while `VEQ_Trend == BULLISH`

### Screener adapter mapping (`strategies/vivek_strategy.py`)
- `confirmed_buy == True` → `BUY`
- raw `SELL` → `SELL`
- raw `CLOSE` → `CLOSE`
- plain `BUY` → `HOLD`
- insufficient data → `NO_DATA`

### Current Phase 9 paper-runner rules (`vivek_paper_runner.py`)
These are **not** source-strategy rules; they are Screener execution rules:
- Fetches **90 calendar days** of daily data
- Enters on **plain BUY or CONFIRMED_BUY**
- Uses **LTP** as entry price
- Stop loss = latest `SMA40`
- Position risk = `CAPITAL * 0.02`
- `target_1 = entry + 2R`
- `target_2 = entry + 3R`
- Exits on `SELL`, `CLOSE`, `EXIT_CONSERVATIVE`, or `EXIT_AGGRESSIVE`

## 3. Phase9 Live Data

### Requested SQL results
#### `p9_vivek_positions`
- Signal count by type: **no rows**
- Status summary: **no rows**
- Confluence vs non-confluence: **no rows**

#### `p9_our_shadow` latest 20
Only 1 row exists:
- `ABDL`
- signal date: `2026-08-11`
- timestamp: `2026-08-11 10:09:40 IST`
- `our_score = 66.0`
- `our_crossup = 1`
- `vivek_state = HOLD`
- `confluence_score = 66.0`

#### `p9_run_log` latest 10
Only 1 row exists:
- run_id: `2026-08-11`
- run_timestamp: `10:09:24 IST`
- market_open: `1`
- data_source: `Angel One`
- symbols_processed: `19`
- vivek_new_signals: `0`
- vivek_fills: `0`
- vivek_exits: `0`
- our_shadow_signals: `1`
- open_positions: `0`
- realized_pnl: `0.0`
- unrealized_pnl: `0.0`
- status: `OK`
- `data_fresh` is **NULL**

### What the data tells us
- There is **no real Vivek trade-performance sample yet**.
- Phase 9 currently contains:
  - **0 Vivek paper positions**
  - **0 closed Vivek trades**
  - **1 OUR shadow signal**
  - **1 run log row**
- Therefore:
  - no win rate
  - no profit factor
  - no realized P&L evidence
  - no live exit behavior evidence

### Important interpretation caveat
Because the run happened at **10:09 IST during market hours**, and `vivek_paper_runner.py` does not strip the live daily candle, this is **not a pure closed-bar forward test** of the daily strategy.

## 4. Backtest Evidence

### Markdown-file pass result
- `PHASE8_OOS_VALIDATION_REPORT.md`: **not present**
- Files matching `PHASE*.md` / `phase*.md`: **none present in repo**
- Therefore there is **no committed Phase markdown report** to extract official OOS metrics from.

### Phase 7 code status
`phase7_strategy_championship.py` cannot run as committed because it imports a missing module:
- `ModuleNotFoundError: No module named 'phase4_fair_comparison'`

So the repo currently lacks a reproducible committed OOS report path.

### Available empirical evidence: `strategy_comparator.py`
I executed the available backtest comparison engine on the default top-20 watchlist slice with the built-in **SMA200 structure proxy ON**.

| Window | Vivek Trades | Win Rate | Profit Factor | Max DD | Net P&L |
|---|---:|---:|---:|---:|---:|
| 30d | 1 | 100.0% | inf | ₹0 | ₹68 |
| 60d | 8 | 62.5% | 3.23 | ₹-5,185 | ₹12,544 |
| 90d | 11 | 54.5% | 1.92 | ₹-8,255 | ₹10,233 |
| 180d | 11 | 54.5% | 1.92 | ₹-8,255 | ₹10,233 |

### Structure-filter sensitivity
I also ran 180d with the comparator's structure filter **OFF**.

| Window | Trades | Win Rate | Profit Factor | Max DD | Net P&L |
|---|---:|---:|---:|---:|---:|
| 180d, no structure filter | 38 | 36.8% | 0.99 | ₹-18,930 | ₹-698 |

### What this implies
- The strategy looks **materially better with a structure filter**.
- Without structure filtering, trade count rises sharply but quality degrades:
  - PF falls from **1.92** to **0.99**
  - drawdown worsens from **₹-8,255** to **₹-18,930**
  - net P&L flips from **+₹10,233** to **-₹698**
- This strongly supports the warning in `vivek_equity_tool.py` that the missing higher-timeframe structure filter matters.

### OOS period / sample caveat
- Phase 7 intends non-overlapping **30/60/90/180-day OOS windows** ending on `_END_DATE`, plus IS windows ending 180 days earlier.
- But because the Phase 7 dependency chain is broken and no Phase report markdown exists, there is **no authoritative committed OOS report** in the repo today.
- Even the available comparator evidence is small-sample:
  - 30d: 1 trade
  - 60d: 8 trades
  - 90/180d: 11 trades

## 5. Recommended Configuration

```python
# VIVEK_PAPER_CONFIG — recommended settings
VIVEK_SYMBOLS = CURATED_LIQUID_SWING_50   # not full 1137; not WATCHLIST[:N] alphabetical slice
VIVEK_CANDLE_DAYS = 220                   # calendar days
VIVEK_RISK_PCT = 0.01                    # 1% of capital per trade
VIVEK_USE_CONFIRMED_BUY_ONLY = True
VIVEK_EXIT_MODE = 'conservative'          # prefer earlier protection until sample matures
VIVEK_MAX_CONCURRENT = 3
VIVEK_MIN_CANDLES_REQUIRED = 60
```

### Justification
#### `VIVEK_SYMBOLS = CURATED_LIQUID_SWING_50`
- Do **not** scan all 1,137 symbols while the structure filter is missing.
- Do **not** use `WATCHLIST[:20]` or `WATCHLIST[:100]` blindly; that slice is alphabetical, not quality-based.
- Best paper-trading compromise: a manually curated **~50 liquid large/mid-cap swing names**.
- Reason: enough opportunity flow, but still operationally reviewable and less polluted by weak structure names.

#### `VIVEK_CANDLE_DAYS = 220`
- Current paper runner uses 90 days, which is too tight for a 40-bar SMA + 40-bar ATR warmup on daily data.
- 220 calendar days is already what the adapter uses and is much safer.
- It also leaves room for a future SMA200 / structure proxy if needed.

#### `VIVEK_RISK_PCT = 0.01`
- The repo-level trading mandate is **1% risk per trade**.
- Current `vivek_paper_runner.py` uses 2%, which is too aggressive for an unproven strategy.
- With max 5 total portfolio slots, 2% Vivek risk can overconcentrate a strategy that has almost no live sample.

#### `VIVEK_USE_CONFIRMED_BUY_ONLY = True`
- This is the clearest actionable webinar-style long entry.
- Adapter already treats plain BUY as **watch**, not action.
- Current paper runner buying plain BUY is inconsistent and likely too early.

#### `VIVEK_EXIT_MODE = 'conservative'`
- Until the structure filter and closed-bar execution are fixed, earlier protection is preferable.
- Conservative exit also better suits daily swing paper validation where preserving sample quality matters more than squeezing final upside.

#### `VIVEK_MAX_CONCURRENT = 3`
- Personal portfolio max is 5 positions total.
- Vivek is still research-stage; giving it all 5 slots is too much.
- Three concurrent Vivek paper positions is enough to observe behavior without letting one unvalidated subsystem dominate portfolio simulation.

#### `VIVEK_MIN_CANDLES_REQUIRED = 60`
- 40 bars is only the mechanical minimum.
- The core docstring itself says 60+ rows are needed for reliability.
- Recent IPOs / short-history symbols should be excluded until at least 60 daily candles exist.

### Extra recommendation not captured in the config block
Use **closed daily candles only**. Do not evaluate this strategy intraday on a still-forming daily bar.

## 6. Bugs & Risks

### Translation / implementation bugs
1. Golden/Death/Junction1 crossover semantics use `>=`/`<=` edge logic instead of Pine-style strict cross logic.
2. `CONFIRMED_BUY` does not enforce that Junction 1 occurred **before** Junction 2.
3. Adapter and paper runner disagree on whether plain BUY is actionable.
4. `phase7_strategy_championship.py` is broken due to missing `phase4_fair_comparison`.
5. Phase 7 report text misstates Junction 2.

### Edge cases not handled well
- **Live daily candle contamination** in `vivek_paper_runner.py`
- **Too-short history reliability gap**: `get_vivek_state()` only hard-fails below 40 bars, despite recommending 60+
- **Recent IPOs / partial-history names** can pass with unstable ATR/SMA warmup
- **`data_fresh` NULL** in current Phase 9 run log means freshness evidence is incomplete
- No explicit guard for malformed OHLC ordering or duplicate timestamps

### Structure-filter gap
Not implemented in the live strategy path:
- Monthly uptrend required
- Weekly prior swing low should remain intact
- Comparator evidence strongly suggests this gap is economically important

### Sample-size warnings
- Phase 9 live data: **0 trades**
- Comparator sample: **1 / 8 / 11 trades** across recent windows
- No statistically robust claim can be made yet

### Testing gap
- The test suite covers the paper runner and UI plumbing.
- There are **no dedicated numerical parity tests** for `vivek_equity_tool.py` against known Pine outputs.

## 7. Verdict

The **core ATR/channel/state-machine translation is mostly good**, but the **end-to-end Screener implementation is not yet definitive enough for trusted paper validation**.

Most important blockers:
1. enforce **closed-bar daily evaluation**,
2. use **CONFIRMED_BUY only**,
3. restore / implement the **structure filter**,
4. fix the **cross-edge semantics**,
5. rebuild a reproducible **Phase 7 / Phase 8 report chain**.

Right now the best reading is:
- **promising research strategy**,
- **insufficient live evidence**,
- **paper-runner config too loose**,
- **structure filter is likely the difference between usable and noisy**.
