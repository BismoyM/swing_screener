# Oversold bounce (intraday mean reversion, long only) -- research report

Slug `oversold_bounce` | written 2026-11-04 | all code and outputs are in this folder | process: prereg.json, then DEV
grid, then the pre-registered pick, then HOLDOUT run once, then SEEN for information.

## Bottom line

**The family does not work. Do not trade it.**

- **DEV:** none of the 54 pre-registered configurations made money, even before costs. Average gross per trade ran from
  -22.3 to -4.8 bps. After costs, nets ran from -Rs62,091 to -Rs255,737 over the two DEV years.
  Every configuration also lost money in each DEV year on its own. Win rates were 20-54%, nowhere near the 70% target.
- **HOLDOUT:** the pre-registered fallback config was run once. It lost Rs67,262 over 16 months on 164 trades,
  with 42.7% winners, PF 0.70, per-day t -1.90 and 25.0% of months positive.
  That is about what Rs2L turns into per year: Rs148,279.
- **SEEN** (information only): -Rs1,001, PF 0.99. This is break-even, not an edge.
- **Why it fails:** liquid NSE names that are down sharply by late morning, and stretched below VWAP, keep falling into the close
  on average. They do not bounce. Their drift from entry to 15:15 is negative in every one of the 18 entry definitions, and worse
  than for random liquid names at the same moment.
  With a negative average drift after entry, a target or stop mostly reshuffles outcomes rather than creating an edge. (Strictly,
  that only holds if the drift is never positive during the hold.) A small target raises the win rate, but each win then shrinks
  below the cost of a loss. Both target sizes and both stop types in the grid lost money before costs, which fits this picture.
- **The owner's trade-off, stated plainly:** this family delivers neither a high win rate nor money. The highest DEV win rate in the
  grid was 54.3%, from V2_X2_green_half-atr3, and that config lost Rs216,101.
  It is clearly worse than the live "selective strength" book (+Rs30.5k over 4 years).

## Rules tested (exactly as pre-registered)

- **Universe:** median 5-min turnover over the prior 10 sessions >= Rs50 lakh, and prior close > Rs100.
- **Guards:** |09:15 open / prior close - 1| < 20%; return since prior close > -15% (lower-circuit guard); the decision bar
  traded with H > L; the name traded >= 80% of the day's bars so far.
- **Market gate:** NIFTY's return since its prior close is > -0.5% at the decision bar's close.
- **Decision:** scan the 5-minute bar closes from 11:00 to 14:00. Act once per day, at the first bar where at least one name qualifies.
  Take up to 2 names, the most stretched below VWAP in ATR units first. Rs1.98L is split equally over the picks.
  Buy at the next bar's open.
- **Triggers** (ret = return since prior close; z = (close / session VWAP - 1) / ATR%, where ATR% is the kit's 14-bar mean
  (H-L)/C):
  - `R25`: ret <= -X, 5-min Wilder RSI(14) <= 25, and z <= -1.
  - `V2`: ret <= -X and z <= -2.
  - `V3`: ret <= -X and z <= -3.
- **Depth X:** 2%, 3%, 4%.
- **Confirmation:** `none`, or `green` (the decision bar closes above its open).
- **Exits:**
  - `half/atr3`: target halfway from entry to the decision-time VWAP; stop 3x ATR below entry.
  - `vwap/atr3`: target at VWAP; stop 3x ATR below entry.
  - `vwap/dlow`: target at VWAP; stop at the day's low minus 0.5x ATR.
  - Every stop is capped at 5%, and the stop wins a bar that touches both levels. Anything still open exits at 15:15.
    All trades go through kit.sim with the kit cost model (0.03%/side; net_2x at 0.06%/side).
- **Grid:** 3 triggers x 3 depths x 2 confirmations x 3 exits = **54 configs**.
- **Selection rule (pre-registered):**
  - Eligible configs need n >= 150, net > 0, net_2x > 0, PF >= 1.10, at least 50% positive months, and a profit in both DEV years.
  - Plateau test: at least 75% of grid neighbours must be profitable.
  - Score: the mean DEV net of the config and its neighbours. Pick the highest score, then within 75% of that score prefer the
    highest win rate.
  - If nothing is eligible, the family is FAILED, and the highest-score config still goes through HOLDOUT once for information.

## DEV results (2022-11-01 .. 2024-10-31) -- all 54 configs, best first

Selection outcome: **FAILED_ON_DEV (fallback: highest score, run once on HOLDOUT for information)**. 0 configs were eligible, so the fallback was
`R25_X4_green_vwap-atr3`, with a neighbourhood score of -Rs110,735.

| config | n | win | net | net_2x | pf | months_pos | t_day | net_y1 | net_y2 | gross_bps |
|---|---|---|---|---|---|---|---|---|---|---|
| R25_X4_green_vwap-dlow | 190 | 25.8 | -62,091 | -83,009 | 0.70 | 33.3 | -1.99 | -30,793 | -31,298 | -7.1 |
| R25_X4_green_vwap-atr3 | 190 | 41.6 | -66,507 | -87,424 | 0.74 | 41.7 | -1.71 | -26,907 | -39,600 | -7.5 |
| R25_X4_green_half-atr3 | 190 | 50.0 | -76,797 | -97,711 | 0.66 | 25.0 | -2.35 | -17,036 | -59,761 | -9.3 |
| R25_X3_green_half-atr3 | 315 | 50.5 | -108,862 | -141,434 | 0.64 | 12.5 | -3.22 | -50,460 | -58,402 | -7.6 |
| V3_X4_green_vwap-dlow | 300 | 28.0 | -114,367 | -146,886 | 0.62 | 20.8 | -3.36 | -55,100 | -59,267 | -8.9 |
| R25_X4_none_half-atr3 | 299 | 48.2 | -124,120 | -154,381 | 0.63 | 25.0 | -3.28 | -42,801 | -81,320 | -13.5 |
| R25_X3_green_vwap-atr3 | 315 | 39.7 | -126,766 | -159,333 | 0.64 | 16.7 | -3.20 | -77,473 | -49,293 | -10.9 |
| V3_X4_none_vwap-dlow | 368 | 25.5 | -126,945 | -164,548 | 0.60 | 20.8 | -3.81 | -79,107 | -47,838 | -8.6 |
| V3_X4_none_vwap-atr3 | 368 | 42.7 | -128,822 | -166,425 | 0.69 | 25.0 | -2.83 | -48,986 | -79,836 | -9.2 |
| R25_X4_none_vwap-dlow | 299 | 20.1 | -131,204 | -161,462 | 0.51 | 20.8 | -4.34 | -59,847 | -71,357 | -12.7 |
| V3_X4_none_half-atr3 | 368 | 51.9 | -135,537 | -173,137 | 0.64 | 25.0 | -3.40 | -26,848 | -108,689 | -10.5 |
| R25_X3_none_half-atr3 | 436 | 50.7 | -138,541 | -180,706 | 0.64 | 20.8 | -3.80 | -75,824 | -62,716 | -8.2 |
| R25_X3_green_vwap-dlow | 315 | 23.5 | -139,959 | -172,522 | 0.52 | 29.2 | -4.65 | -79,023 | -60,936 | -13.7 |
| V3_X2_none_vwap-dlow | 655 | 22.1 | -142,164 | -195,826 | 0.59 | 16.7 | -5.09 | -78,900 | -63,264 | -4.8 |
| R25_X4_none_vwap-atr3 | 299 | 38.5 | -146,162 | -176,415 | 0.61 | 25.0 | -3.40 | -54,147 | -92,015 | -17.0 |
| R25_X2_none_vwap-atr3 | 611 | 40.4 | -148,002 | -199,217 | 0.69 | 20.8 | -3.64 | -101,151 | -46,852 | -7.1 |
| V3_X4_green_vwap-atr3 | 300 | 37.3 | -149,931 | -182,440 | 0.60 | 29.2 | -3.63 | -54,019 | -95,912 | -14.2 |
| R25_X2_none_vwap-dlow | 611 | 21.8 | -150,768 | -201,982 | 0.56 | 12.5 | -5.17 | -87,066 | -63,702 | -6.5 |
| V2_X2_none_vwap-dlow | 755 | 25.6 | -155,144 | -209,099 | 0.58 | 12.5 | -5.85 | -93,960 | -61,184 | -5.4 |
| R25_X3_none_vwap-dlow | 436 | 20.2 | -156,237 | -198,398 | 0.51 | 16.7 | -5.35 | -73,878 | -82,359 | -9.9 |
| V3_X4_green_half-atr3 | 300 | 46.7 | -156,294 | -188,801 | 0.55 | 25.0 | -4.24 | -45,348 | -110,946 | -16.4 |
| V2_X4_none_vwap-dlow | 418 | 27.5 | -161,506 | -200,755 | 0.55 | 20.8 | -4.84 | -77,606 | -83,899 | -11.9 |
| R25_X2_none_half-atr3 | 611 | 51.6 | -162,050 | -213,260 | 0.61 | 16.7 | -4.84 | -101,008 | -61,042 | -8.2 |
| R25_X2_green_half-atr3 | 450 | 50.4 | -164,548 | -208,665 | 0.55 | 12.5 | -4.98 | -77,746 | -86,802 | -9.6 |
| V3_X2_none_vwap-atr3 | 655 | 39.4 | -165,185 | -218,840 | 0.67 | 12.5 | -4.18 | -101,587 | -63,598 | -8.2 |
| R25_X2_green_vwap-dlow | 450 | 27.3 | -167,001 | -211,118 | 0.50 | 8.3 | -5.84 | -93,391 | -73,611 | -10.0 |
| V2_X4_none_half-atr3 | 418 | 52.6 | -168,226 | -207,473 | 0.59 | 16.7 | -4.24 | -37,523 | -130,702 | -14.4 |
| V2_X3_none_vwap-dlow | 579 | 26.8 | -170,746 | -220,683 | 0.57 | 12.5 | -5.35 | -97,472 | -73,274 | -7.7 |
| V3_X3_none_vwap-dlow | 509 | 23.0 | -172,229 | -221,592 | 0.55 | 12.5 | -5.34 | -90,728 | -81,501 | -9.3 |
| R25_X3_none_vwap-atr3 | 436 | 38.8 | -172,969 | -215,124 | 0.62 | 20.8 | -4.10 | -88,370 | -84,599 | -13.1 |
| R25_X2_green_vwap-atr3 | 450 | 40.0 | -174,038 | -218,152 | 0.59 | 16.7 | -4.48 | -98,025 | -76,013 | -11.7 |
| V2_X4_none_vwap-atr3 | 418 | 41.9 | -177,462 | -216,707 | 0.62 | 16.7 | -3.94 | -61,861 | -115,601 | -15.5 |
| V2_X4_green_half-atr3 | 347 | 49.0 | -179,293 | -214,990 | 0.52 | 16.7 | -4.69 | -61,232 | -118,061 | -20.8 |
| V2_X4_green_vwap-dlow | 347 | 28.8 | -180,504 | -216,201 | 0.51 | 8.3 | -5.16 | -97,567 | -82,937 | -19.8 |
| V3_X3_green_vwap-dlow | 439 | 27.6 | -180,863 | -227,314 | 0.54 | 12.5 | -5.12 | -93,415 | -87,448 | -10.9 |
| V3_X2_green_vwap-dlow | 550 | 26.2 | -185,586 | -238,100 | 0.54 | 8.3 | -5.77 | -104,156 | -81,429 | -8.7 |
| V2_X4_green_vwap-atr3 | 347 | 37.5 | -186,088 | -221,783 | 0.56 | 16.7 | -4.30 | -80,019 | -106,069 | -22.3 |
| V3_X2_none_half-atr3 | 655 | 50.7 | -189,862 | -243,509 | 0.56 | 12.5 | -5.92 | -114,286 | -75,576 | -10.3 |
| V3_X3_none_vwap-atr3 | 509 | 38.9 | -191,742 | -241,099 | 0.62 | 20.8 | -4.43 | -101,287 | -90,456 | -12.3 |
| V2_X2_green_vwap-dlow | 632 | 30.2 | -191,812 | -245,132 | 0.54 | 16.7 | -6.17 | -110,444 | -81,368 | -9.3 |
| V3_X3_none_half-atr3 | 509 | 49.5 | -193,843 | -243,199 | 0.57 | 8.3 | -5.21 | -99,998 | -93,845 | -12.7 |
| V2_X2_none_vwap-atr3 | 755 | 40.4 | -201,933 | -255,874 | 0.61 | 20.8 | -5.54 | -107,992 | -93,942 | -11.7 |
| V3_X3_green_half-atr3 | 439 | 49.7 | -202,019 | -248,464 | 0.53 | 8.3 | -5.41 | -81,535 | -120,484 | -13.8 |
| V3_X3_green_vwap-atr3 | 439 | 38.3 | -203,748 | -250,192 | 0.58 | 16.7 | -4.67 | -102,929 | -100,819 | -13.0 |
| V2_X3_none_half-atr3 | 579 | 53.0 | -208,742 | -258,667 | 0.54 | 12.5 | -5.73 | -75,854 | -132,888 | -13.3 |
| V3_X2_green_vwap-atr3 | 550 | 37.5 | -209,010 | -261,517 | 0.59 | 16.7 | -5.10 | -117,322 | -91,687 | -12.0 |
| V2_X2_green_vwap-atr3 | 632 | 40.3 | -212,220 | -265,534 | 0.58 | 12.5 | -5.44 | -120,224 | -91,997 | -11.9 |
| V2_X2_none_half-atr3 | 755 | 52.5 | -212,484 | -266,421 | 0.52 | 4.2 | -7.12 | -111,601 | -100,882 | -12.5 |
| V2_X2_green_half-atr3 | 632 | 54.3 | -216,101 | -269,413 | 0.49 | 4.2 | -6.67 | -113,323 | -102,778 | -11.3 |
| V2_X3_none_vwap-atr3 | 579 | 39.9 | -216,795 | -266,717 | 0.59 | 12.5 | -5.12 | -101,335 | -115,460 | -13.8 |
| V3_X2_green_half-atr3 | 550 | 48.4 | -224,981 | -277,483 | 0.49 | 8.3 | -6.61 | -114,486 | -110,495 | -13.7 |
| V2_X3_green_vwap-dlow | 503 | 29.2 | -228,368 | -276,680 | 0.49 | 4.2 | -6.43 | -112,395 | -115,973 | -16.6 |
| V2_X3_green_half-atr3 | 503 | 53.1 | -233,548 | -281,859 | 0.48 | 16.7 | -6.13 | -70,307 | -163,241 | -17.3 |
| V2_X3_green_vwap-atr3 | 503 | 38.8 | -255,737 | -304,041 | 0.52 | 16.7 | -5.82 | -96,724 | -159,012 | -19.7 |

By grid dimension (averages over the configs at each level):

| dimension | level | configs | avg_trades | avg_win | avg_net | best_net | avg_gross_bps |
|---|---|---|---|---|---|---|---|
| trigger | R25 | 18 | 384 | 37.7 | -134,257 | -62,091 | -10.2 |
| trigger | V2 | 18 | 539 | 40.1 | -197,595 | -155,144 | -14.2 |
| trigger | V3 | 18 | 470 | 38.0 | -170,729 | -114,367 | -11.0 |
| X | 2% | 18 | 609 | 38.8 | -181,827 | -142,164 | -9.6 |
| X | 3% | 18 | 464 | 38.4 | -183,429 | -108,862 | -12.4 |
| X | 4% | 18 | 320 | 38.5 | -137,325 | -62,091 | -13.3 |
| confirm | green | 27 | 414 | 38.9 | -170,261 | -62,091 | -12.9 |
| confirm | none | 27 | 514 | 38.3 | -164,793 | -124,120 | -10.7 |
| exit | half/atr3 | 18 | 464 | 50.7 | -171,992 | -76,797 | -12.4 |
| exit | vwap/atr3 | 18 | 464 | 39.5 | -174,062 | -66,507 | -12.8 |
| exit | vwap/dlow | 18 | 464 | 25.5 | -156,527 | -62,091 | -10.1 |

What each lever did:

- **Deeper selloffs (X = 4%) lost less in total,** but only because they trade less. Per trade they were worse.
- **The RSI trigger lost least of the three triggers.** All three lost money gross.
- **The green-bar confirmation did not help.**
- **The small `half` target lifted the win rate to about 51%.** A target of about 1-1.5 ATR against a 3-ATR stop needs roughly
  75-80% winners to pay for its losses plus costs.
- **The tight `vwap/dlow` stop** dropped the win rate to about 25%, because about 65% of trades were stopped out.

## Why: the picked names keep falling (DEV diagnostic, not used for selection)

Drift is measured from the entry open to the 15:15 close, gross, with no stop and no target. Two control names are drawn at random
from the liquid universe at the same decision bar, on the same day.

| trigger | X | confirm | picks: mean bps | random names: mean bps |
|---|---|---|---|---|
| R25 | 2% | green | -10.5 | -5.2 |
| R25 | 2% | none | -2.2 | 3.3 |
| R25 | 3% | green | -7.6 | -5.0 |
| R25 | 3% | none | -8.0 | 0.5 |
| R25 | 4% | green | -6.9 | -4.5 |
| R25 | 4% | none | -13.4 | -6.1 |
| V2 | 2% | green | -14.0 | 0.6 |
| V2 | 2% | none | -8.1 | 4.9 |
| V2 | 3% | green | -25.5 | -4.8 |
| V2 | 3% | none | -17.0 | -3.1 |
| V2 | 4% | green | -36.0 | -2.5 |
| V2 | 4% | none | -17.4 | 0.4 |
| V3 | 2% | green | -6.8 | -0.6 |
| V3 | 2% | none | -3.6 | -6.3 |
| V3 | 3% | green | -14.3 | -7.2 |
| V3 | 3% | none | -12.9 | -2.1 |
| V3 | 4% | green | -26.2 | -4.7 |
| V3 | 4% | none | -13.6 | -3.6 |

How to read the table:

- **Picks:** drift is negative in all 18 entry definitions, from -2 to -36 bps.
- **Random names:** about -7 to +5 bps.
- **Market context:** the "NIFTY not falling" gate does not rescue the bounce. Idiosyncratic losers on days when NIFTY is up >0.5%
  drifted about -44 bps (V2 X3).
- **Time of day:** decisions at the 11:00 window open were worse (-20 bps) than later ones (-10 bps).
- **Excursions:** 72% of picks trade at least 1 ATR above entry at some point (median ATR 37 bps; median best excursion +79 bps). But 40% also trade 3 ATR below entry before 15:15 (median worst excursion -90 bps), and a one-ATR target is only about 3x the round-trip cost.

The t-stats in diagnostics_dev.out treat trades as independent, and the 18 entry sets overlap heavily. Treat them as descriptive only.

## Final config (pre-registered fallback): `R25_X4_green_vwap-atr3`

**Plain rules:**

- Run the scan from 11:00 to 14:00, with NIFTY's return since its prior close above -0.5%.
- At the first 5-min bar close where a liquid name (turnover >= Rs50 lakh per 5 min, price > Rs100) meets all of these:
  - it is down >= 4% from its prior close;
  - its 5-min RSI(14) is <= 25;
  - it sits >= 1 ATR below its session VWAP;
  - its bar closed green.
- Buy the 1-2 most stretched such names at the next bar's open, with Rs1.98L split across them.
- Target the decision-time VWAP, stop 3x ATR below entry (capped at 5%), and square off at 15:15.

| period | span | trades | win % | net | net_2x | per_year | Rs2L becomes / yr | months + | worst_month | PF | t_day | gross_bps |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DEV | 2022-11..2024-10 | 190 | 41.6 | -66,507 | -87,424 | -33,368 | 166,632 | 41.7% | -13,142 | 0.74 | -1.71 | -7.5 |
| HOLDOUT | 2024-11..2026-02 | 164 | 42.7 | -67,262 | -85,056 | -51,721 | 148,279 | 25.0% | -22,104 | 0.70 | -1.90 | -8.4 |
| SEEN | 2026-03..2026-11-03 | 77 | 44.2 | -1,001 | -9,723 | -1,543 | 198,457 | 33.3% | -17,639 | 0.99 | -0.04 | 11.2 |

Exit reasons:

- DEV: {'eod': 77, 'stop': 73, 'target': 40}
- HOLDOUT: {'eod': 69, 'stop': 66, 'target': 29}
- SEEN: {'eod': 31, 'stop': 29, 'target': 17}

The average cost per trade is about 12 bps of notional at 0.03%/side. Only 7% of decisions found two names, so most
days put the whole Rs1.98L into a single stock.

**HOLDOUT verdict:**

- **Pass test (net > 0 and PF > 1.05): False.**
- Win rate >= 60%: False.

DEV robustness checks (pre-registered, run before HOLDOUT, not used for selection):

- Entry one bar later: -Rs64,713 (PF 0.74).
- Market gate removed: -Rs74,110 (PF 0.77).
- Net without the best 5 trades: -Rs97,991.
- DEV years: 2022-11..2023-10 -Rs26,907, 2023-11..2024-10 -Rs39,600.
- By hour of the decision bar's close: 11:xx n=131 -Rs52,164; 12:xx n=24 -Rs19,479; 13:xx n=32 Rs10,456; 14:xx n=3 -Rs5,320.
  The one positive hour (13:xx, n=32) is a small post-hoc subset and was not acted on.

### What Rs2,00,000 becomes, by calendar year (Rs1.98L per decision, not compounded; final config, all periods)

| year | trades | win | net | net_2x | months_pos | months | Rs2L becomes |
|---|---|---|---|---|---|---|---|
| 2022 | 17 | 29.4 | -10,307 | -12,084 | 1 | 2 | 189,693 |
| 2023 | 86 | 46.5 | -26,750 | -36,447 | 6 | 12 | 173,250 |
| 2024 | 100 | 40.0 | -34,835 | -45,691 | 3 | 12 | 165,165 |
| 2025 | 126 | 42.9 | -35,878 | -49,663 | 4 | 12 | 164,122 |
| 2026 | 102 | 43.1 | -27,001 | -38,318 | 3 | 11 | 172,999 |

### Monthly table (final config; net at 0.03%/side, net_2x at 0.06%/side)

| month | period | trades | wins | win% | net | net_2x | cum |
|---|---|---|---|---|---|---|---|
| 2022-11 | DEV | 13 | 3 | 23.1 | -12,774 | -14,195 | -12,774 |
| 2022-12 | DEV | 4 | 2 | 50.0 | 2,468 | 2,111 | -10,306 |
| 2023-01 | DEV | 6 | 3 | 50.0 | 1,103 | 394 | -9,203 |
| 2023-02 | DEV | 10 | 5 | 50.0 | -13,142 | -14,313 | -22,345 |
| 2023-03 | DEV | 7 | 2 | 28.6 | -5,016 | -5,846 | -27,361 |
| 2023-04 | DEV | 3 | 0 | 0.0 | -2,572 | -2,927 | -29,933 |
| 2023-05 | DEV | 9 | 5 | 55.6 | 3,752 | 2,684 | -26,181 |
| 2023-06 | DEV | 9 | 5 | 55.6 | -937 | -1,767 | -27,118 |
| 2023-07 | DEV | 10 | 6 | 60.0 | 17 | -1,049 | -27,101 |
| 2023-08 | DEV | 7 | 4 | 57.1 | 4,737 | 3,907 | -22,364 |
| 2023-09 | DEV | 6 | 4 | 66.7 | 4,029 | 3,318 | -18,335 |
| 2023-10 | DEV | 6 | 1 | 16.7 | -8,570 | -9,160 | -26,905 |
| 2023-11 | DEV | 5 | 2 | 40.0 | 657 | 64 | -26,248 |
| 2023-12 | DEV | 8 | 3 | 37.5 | -10,806 | -11,753 | -37,054 |
| 2024-01 | DEV | 7 | 2 | 28.6 | -5,129 | -5,957 | -42,183 |
| 2024-02 | DEV | 13 | 7 | 53.8 | 2,767 | 1,463 | -39,416 |
| 2024-03 | DEV | 9 | 4 | 44.4 | 5,572 | 4,741 | -33,844 |
| 2024-04 | DEV | 5 | 1 | 20.0 | -11,845 | -12,433 | -45,689 |
| 2024-05 | DEV | 7 | 2 | 28.6 | -5,017 | -5,714 | -50,706 |
| 2024-06 | DEV | 6 | 3 | 50.0 | 10,612 | 9,898 | -40,094 |
| 2024-07 | DEV | 9 | 3 | 33.3 | -6,552 | -7,615 | -46,646 |
| 2024-08 | DEV | 6 | 3 | 50.0 | -4,208 | -4,917 | -50,854 |
| 2024-09 | DEV | 12 | 5 | 41.7 | -2,581 | -3,998 | -53,435 |
| 2024-10 | DEV | 13 | 4 | 30.8 | -13,070 | -14,360 | -66,505 |
| 2024-11 | HOLDOUT | 8 | 4 | 50.0 | -702 | -1,525 | -67,207 |
| 2024-12 | HOLDOUT | 5 | 2 | 40.0 | -4,682 | -5,273 | -71,889 |
| 2025-01 | HOLDOUT | 12 | 8 | 66.7 | 11,195 | 9,889 | -60,694 |
| 2025-02 | HOLDOUT | 15 | 5 | 33.3 | -8,540 | -9,836 | -69,234 |
| 2025-03 | HOLDOUT | 12 | 7 | 58.3 | -3,235 | -4,407 | -72,469 |
| 2025-04 | HOLDOUT | 5 | 3 | 60.0 | -1,468 | -2,058 | -73,937 |
| 2025-05 | HOLDOUT | 7 | 2 | 28.6 | -6,666 | -7,490 | -80,603 |
| 2025-06 | HOLDOUT | 8 | 3 | 37.5 | 890 | 65 | -79,713 |
| 2025-07 | HOLDOUT | 8 | 3 | 37.5 | 2,818 | 1,870 | -76,895 |
| 2025-08 | HOLDOUT | 5 | 0 | 0.0 | -12,159 | -12,628 | -89,054 |
| 2025-09 | HOLDOUT | 12 | 4 | 33.3 | -12,703 | -14,099 | -101,757 |
| 2025-10 | HOLDOUT | 15 | 8 | 53.3 | 6,933 | 5,167 | -94,824 |
| 2025-11 | HOLDOUT | 14 | 6 | 42.9 | -4,667 | -6,322 | -99,491 |
| 2025-12 | HOLDOUT | 13 | 5 | 38.5 | -8,278 | -9,813 | -107,769 |
| 2026-01 | HOLDOUT | 13 | 4 | 30.8 | -22,104 | -23,517 | -129,873 |
| 2026-02 | HOLDOUT | 12 | 6 | 50.0 | -3,896 | -5,077 | -133,769 |
| 2026-03 | SEEN | 3 | 1 | 33.3 | -935 | -1,289 | -134,704 |
| 2026-04 | SEEN | 7 | 3 | 42.9 | -2,889 | -3,717 | -137,593 |
| 2026-05 | SEEN | 10 | 5 | 50.0 | -2,270 | -3,441 | -139,863 |
| 2026-06 | SEEN | 12 | 4 | 33.3 | -890 | -2,192 | -140,753 |
| 2026-07 | SEEN | 13 | 9 | 69.2 | 22,364 | 20,837 | -118,389 |
| 2026-08 | SEEN | 12 | 3 | 25.0 | -17,639 | -19,053 | -136,028 |
| 2026-09 | SEEN | 11 | 5 | 45.5 | 826 | -354 | -135,202 |
| 2026-10 | SEEN | 8 | 3 | 37.5 | -517 | -1,343 | -135,719 |
| 2026-11 | SEEN | 1 | 1 | 100.0 | 949 | 830 | -134,770 |

## What worked, what did not

- **Worked:** the process. The family was pre-registered, came out cleanly negative, and the result replicated on HOLDOUT
  (DEV PF 0.74 vs HOLDOUT PF 0.70). The engine was spot-checked against raw bars (entry, stop, target and exit
  path), and features were verified causal: they are identical when every bar after the decision is masked.
- **Did not work:** every element of the hypothesis.
  - Buying intraday losers at 11:00-14:00 in liquid NIFTY 500 names has negative gross expectancy over 4 years, consistent with the
    earlier 6-month stockfi mean-reversion failure.
  - High-win-rate exits (small target, wide stop) cannot fix a negative drift.
  - The losses are not a cost-model artefact. They are already there before costs.
- **A lead for other families (not tested here, not validated):** the continuation is strongest for V2 with X 3-4% plus a green
  bar, and for V3 with X 4% plus a green bar, at about -25 to -36 bps per trade in DEV. That is a short-side or avoid-list signal, not a bounce. Even so, it only modestly
  exceeds the ~12-14 bps round-trip cost.

## Files

- `prereg.json`: rules, grid, selection rule and pass criteria, written before any DEV backtest.
- `freq_check.py` / `freq_check.out`: the only pre-registration calibration, with signal counts only and no P&L.
- `ob_core.py`: features, triggers, decision and trade (via kit.sim).
- `run_grid.py` / `run_grid.out` / `dev_grid.csv` / `dev_trades.csv.gz` / `selection.json`: the DEV grid and the pick.
- `diagnostics_dev.py` / `diagnostics_dev.out` / `diagnostics_dev_rows.csv.gz`: the DEV drift diagnostics.
- `final_run.py` / `final_run.out` / `final_results.json` / `final_trades.csv`: the final config on DEV, HOLDOUT (run once,
  `holdout_done.flag`) and SEEN.
- `dry_final_*`: a plumbing test of final_run.py with DEV substituted for every period. **Ignore them.**
- `make_report.py`: builds this file.

Process notes:

- **Calibration before prereg:** a signal-frequency calibration (counts only) was run before prereg.json was written, to make sure
  every grid cell trades enough.
- **Stray file:** a temporary copy of dev_grid.csv was written to `/tmp/ob_dev_grid_v1.csv` to confirm a cosmetic code fix (the
  per-config `rank` column) left the grid unchanged. It is outside this folder and can be deleted.
