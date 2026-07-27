# Trading Rules

These rules are encoded into the platform. The screener, morning brief, pre-trade check, and exit signals all enforce them automatically. This document explains the reasoning behind each rule.

---

## Capital Rules

### 1% risk per trade

Maximum loss on any single trade: **₹3,000** (1% of ₹3,00,000).

This is not a suggestion. It is the hard constraint the position size calculator enforces. Never override it.

**Why 1%?** At 1% risk per trade, you can be wrong 10 times in a row and still have 90% of your capital. At 2%, a 10-trade loss streak takes you to 82%. At 5%, you are at 60% — a psychological hole that is very difficult to trade out of.

**How shares are calculated:**
```
risk_per_trade = CAPITAL × 0.01 = ₹3,000
risk_per_share = entry_price − stop_price
shares         = floor(risk_per_trade / risk_per_share)
```

Example: Entry ₹1,838, Stop ₹1,782 → Risk/share = ₹56 → Shares = floor(3000/56) = **53 shares**

### Maximum 5 positions

Never hold more than 5 open swing positions simultaneously.

**Why 5?** With ₹3L and 5 positions, each averages ₹60,000 deployed. A 6th position either over-concentrates capital or forces you to reduce size below the meaningful threshold. Fewer, better-selected trades outperform a scattered portfolio.

### Target structure (R-based)

| Target | R-Multiple | Exit % |
|---|---|---|
| T1 | 1.5R | Exit 40% of position |
| T2 | 2.5R | Exit 40% of position |
| T3 | 4.0R | Trail remaining 20% |

**Why partial exits?** Booking 40% at T1 locks in profit and removes emotional pressure. The remaining position can then be held with a trailing stop without fear of giving back all gains.

**Setting T3:** Trail the remaining 20% with a trailing stop below the most recent swing low once price reaches T2. Do not set a fixed T3 target and walk away.

---

## Stop Loss Rules

### Always define stop before entry

You must know where you are wrong before you enter. There is no trade setup without a defined stop.

**The platform enforces this.** `journal_cli.py add` requires `--stop`. `pretrade_check.py` calculates risk/reward using the stop. A trade with no stop is not a trade — it is a gamble.

### Stop placement method

Default: **ATR × 1.5 below entry**

```python
stop = entry_price - (atr_14 × 1.5)
```

For support-based stops (when a chart shows a clear structural level):
```python
stop = recent_swing_low × (1 - 0.005)   # 0.5% buffer below support
```

Use whichever gives the tighter stop while still being below the nearest logical support.

**Why ATR?** ATR adjusts to the stock's volatility. A stop 1.5× ATR away breathes with the natural daily range. Fixed-point stops (₹50 below entry) ignore volatility and get hit on routine intraday noise.

### Never move stop against you

If a trade moves against you, the stop stays. It may only move in your favour (trailing to protect profits).

The only acceptable stop adjustment is moving it up — never down.

---

## Drawdown Rules

These are enforced automatically by `drawdown.py` and shown each morning.

| Drawdown from peak | Action |
|---|---|
| < 5% | Full sizing — ₹3,000 risk per trade |
| 5–7.5% | CAUTION — 75% sizing, ₹2,250 risk per trade |
| 7.5–10% | DANGER — 50% sizing, ₹1,500 risk per trade |
| > 10% | STOP TRADING — review before any new entry |

**Why automatic throttling?** Drawdown implies your edge is temporarily absent (bad luck, bad market conditions, or degraded skill). Continuing at full size accelerates the drawdown. Half-size gives you more attempts to find your footing while limiting damage.

**Recovery:** Resume full sizing only after equity returns to within 3% of the previous peak. The morning brief confirms this automatically.

---

## Entry Rules

### Only enter in BULL or SIDEWAYS regime

`regime.py` classifies the market as BULL / SIDEWAYS / BEAR daily.

- **BULL**: deploy up to 100% of capital across 5 positions
- **SIDEWAYS**: deploy up to 60%, max 3 positions
- **BEAR**: no new swing longs. Protect open positions. Wait.

Pre-trade check (`pretrade_check.py`) will flag a BEAR regime as a hard block.

### Entry zone

Use `risk.py entry_zone()` to compute the valid buy range:

```
Zone Low  = max(EMA21, entry − 0.5×ATR)
Zone High = entry + 0.25×ATR
```

If price gaps past `zone_high` before your order fills, skip the trade. Chasing a breakout that already moved 0.25×ATR past your target entry means your risk/reward has deteriorated — the probability has changed.

### Volume confirmation

Entries require volume ≥ 1.5× the 20-day average on the breakout or setup candle. A price move on low volume is not confirmed.

### No earnings within 10 days

`pretrade_check.py` checks the earnings calendar. An earnings event within 10 days is a binary risk that can gap a position against you overnight. Block or avoid, depending on the stock's track record.

---

## Exit Rules

### Exit rules are pre-defined at entry

Before entering a trade, you know:
- Stop price
- T1 price (at which you exit 40%)
- T2 price (at which you exit another 40%)
- Trail rule for the final 20%

The market does not get a say in whether you exit. You exit when the pre-defined conditions are met.

### Exit signals

`exit_signals.py` runs daily and generates verdicts for every open trade:

- **EXIT NOW** — stop hit, or setup has materially broken down
- **WATCH** — price approaching stop or showing weakness
- **HOLD** — setup intact, no action needed

These are signals, not orders. Review the chart. The verdict is generated by rules; the final call is yours.

### Do not exit early on emotion

If a trade is within the entry zone and the setup is intact, HOLD. The plan was made when you were calm. Do not override it because the stock fell 1% and you are watching a red P&L intraday.

---

## Trade Classification

Every trade must have a setup type. This is required in `journal_cli.py add --setup-type`.

| Setup | Definition |
|---|---|
| BREAKOUT | Entry above a multi-week resistance level on volume |
| PULLBACK | Entry on a dip to EMA21 or EMA50 within an uptrend |
| MOMENTUM | Entry as RSI crosses above 55 with expanding volume |
| REVERSAL | Entry at oversold levels (RSI < 35) after exhaustion candle |
| MEAN_REVERSION | Entry at Bollinger Band lower band with mean-reversion signal |
| OTHER | Does not fit any above — use sparingly |

**Why classify?** `get_stats()` and the weekly review break down win rate and expectancy by setup type. After 20 trades, you will see which setups you actually execute well and which you do not. Edge comes from knowing which setups to take and which to skip.

---

## Discipline Rules

These are not enforced by code — they are the discipline layer.

1. **No revenge trading.** A stop-out is not a signal to re-enter immediately. Take a break. Review.
2. **No averaging down.** If a trade goes against you, do not add to it. The original trade sizing was correct.
3. **No overriding the screener minimum.** If a stock scores below 50, you do not have a technical case for it.
4. **Journal every trade.** Every entry, exit, reason, and lesson. No exceptions. The journal is the accountability mechanism.
5. **Run the pre-trade check every time.** Not some of the time — every time. If you skip the checklist because you are in a hurry, you have already made your first mistake on that trade.
6. **Weekly review is mandatory.** Patterns in your behaviour only become visible over time. The review is where you find them.
