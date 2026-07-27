# Trading Strategies

Detailed entry and exit criteria for each setup type used in the journal.

---

## Setup Types

The platform recognises five named setups. Every trade in the journal must be classified into one of these or marked `OTHER`. Classification drives the weekly setup performance breakdown and coaching in future versions.

---

## BREAKOUT

**What it is:** Entry above a multi-week horizontal resistance level, confirmed by volume.

**Entry conditions:**
- Price closes above a resistance level that has been tested 2+ times over 4+ weeks
- Volume on the breakout candle ≥ 1.5× 20-day average (confirms real demand, not noise)
- RSI between 50–72 (momentum building but not extended)
- EMA21 sloping upward

**Entry zone:** Within 1–2% above the breakout level. If price has already moved 3%+ above breakout before your entry, the trade has deteriorated — skip.

**Stop:** Below the breakout level (previous resistance, now support) with 0.5% buffer, or ATR×1.5 below entry — whichever is tighter.

**Targets:**
- T1 = 1.5R: book 40%
- T2 = 2.5R: book 40%
- T3: trail remaining 20% below swing lows

**False breakout rule:** If price closes back below the breakout level on the day of entry or the next day, exit. A breakout that fails immediately is a signal in the other direction.

**Best market for this:** BULL regime with expanding sector breadth.

---

## PULLBACK

**What it is:** Entry on a retracement to a moving average or support within an established uptrend.

**Entry conditions:**
- Stock is in a clear uptrend (price > EMA21 > EMA50 on the weekly chart)
- Price pulls back to EMA21 or EMA50 (1–3 day dip within a trending move)
- RSI cools to 40–55 during the pullback (the dip, not exhaustion)
- Volume dries up on the pullback (sellers are not aggressive)
- A reversal candle (bullish engulfing, hammer, doji at support) signals the end of the dip

**Entry zone:** At or just above EMA21, before the prior swing high is broken.

**Stop:** Below the swing low of the pullback, or below EMA50 if EMA21 is breached.

**Targets:**
- T1 = prior swing high (natural resistance) or 1.5R
- T2 = measured move from the pullback low
- T3: trail

**Why this works:** Strong stocks in uptrends typically dip to their EMAs and resume. The probability of continuation is higher than breakout entries because the trend is already established.

**Best market for this:** BULL regime, mid-to-late bull phase. Poor in SIDEWAYS or early-stage moves.

---

## MOMENTUM

**What it is:** Entry as a stock accelerates through a zone of strength, driven by earnings, news, or sector rotation.

**Entry conditions:**
- RSI crosses above 55 and continues expanding (was below 50 in the prior 5 sessions)
- MACD crosses above signal line with expanding histogram
- Volume 2×+ the 20-day average for 2+ consecutive sessions
- EMA21 > EMA50 (uptrend confirmed) or both EMAs just crossed

**Entry zone:** Within 2% of the current close. Momentum setups are time-sensitive — if you miss the move, the risk/reward has changed.

**Stop:** ATR×1.5 below entry. Do not use support-based stops here — momentum moves can be sharp.

**Targets:**
- T1 = 1.5R: book 40% quickly, momentum can reverse fast
- T2 = 2.5R
- T3: trail aggressively — momentum moves extend but also reverse quickly

**Risk note:** Momentum entries have the highest win rate in bull markets and the worst performance in choppy markets. Only take momentum setups when the regime is BULL.

---

## REVERSAL

**What it is:** Entry at a technically oversold extreme, expecting a bounce back toward fair value.

**Entry conditions:**
- RSI < 35 (oversold) with RSI beginning to turn up from a low point
- Price touches or breaks Bollinger Band lower band
- A bullish reversal candle: hammer, bullish engulfing, morning star
- Volume spike on the reversal candle (exhaustion of selling)
- Stock must be fundamentally sound — do not try to catch reversals in broken businesses

**Entry zone:** Within 1% of the reversal candle's close. Wait for the candle to close — do not enter mid-candle on reversals.

**Stop:** Below the low of the reversal candle with 0.5% buffer.

**Targets:**
- T1 = EMA21 (the natural recovery target) or 1.5R
- T2 = EMA50 or prior support-turned-resistance
- T3: only if the reversal becomes a full trend reversal

**Warning:** This is a counter-trend trade. The hit rate is lower than PULLBACK or BREAKOUT in bull markets. The average R on winners must be high to justify the lower win rate. Only take this setup when the signal is very clear and the risk/reward is 2.5R or better at T1.

---

## MEAN_REVERSION

**What it is:** Entry when price has stretched far from its statistical average and a return toward the mean is statistically likely.

**Entry conditions:**
- Price is at or outside the lower Bollinger Band (BB%B < 0.1)
- RSI between 30–45 (oversold but not in free fall)
- Stock has a clean trading history — no fundamental deterioration, no recent bad news
- The stretch is due to sector rotation or broad market weakness, not company-specific problems

**Entry zone:** At the lower Bollinger Band, or on the first close back inside the bands.

**Stop:** Below the Bollinger Band lower band by ATR×0.5. If price continues to fall outside the bands, the mean-reversion thesis has failed.

**Targets:**
- T1 = 20-day moving average (BB midline) — this is the "mean" we are reverting to
- T2 = Upper Bollinger Band if momentum continues
- T3: rarely applicable — once price reaches the midline, the setup is complete

**Why this is different from REVERSAL:** Mean Reversion uses Bollinger Band position as the primary signal, not a candlestick reversal pattern. It targets a return to the statistical average, not a full trend reversal. It works well on range-bound, high-quality stocks with predictable oscillation.

---

## Position Sizing by Setup

All setups use the same 1% risk rule (₹3,000 max loss per trade). However, you can adjust conviction level by changing stop width — a tighter stop allows more shares for the same ₹3,000 risk.

**Do not size up above 1% risk.** The conviction adjustment is achieved through stop placement, not by breaking the risk rule.

---

## Setup Performance Tracking

The journal tracks win rate and expectancy R for each setup type. After 20+ trades, review:

- Which setup has the highest expectancy R? Take more of those.
- Which setup has a negative expectancy R? Stop trading it or spend time on paper trades first.
- Is there one setup you consistently exit too early? Too late?

This data is shown in:
```bash
python3 journal_cli.py stats      # Setup Performance table
python3 weekly_review.py          # Setup breakdown with best/worst highlighted
python3 morning_brief.py          # Dashboard section (print_portfolio_panel)
```
