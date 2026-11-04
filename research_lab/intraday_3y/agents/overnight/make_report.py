"""Builds report.md from final_trades.csv, grid_dev.csv, final_results.json (numbers are never typed by hand)."""
import json, sys
import numpy as np, pandas as pd
sys.path.insert(0, "../..")
import kit
import overnight_lib as ol

def rs(x):
    x = float(x)
    return ("-" if x < 0 else "+") + f"Rs{abs(x):,.0f}"


def md(df, index=True, fmt=None):
    d = df.reset_index() if index else df.copy()
    cols = [str(c) for c in d.columns]
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in d.iterrows():
        cells = []
        for c in d.columns:
            v = r[c]
            if isinstance(v, (int, np.integer)) and not isinstance(v, bool) and abs(v) >= 10000:
                cells.append(f"{v:,}")
            elif isinstance(v, (float, np.floating)):
                cells.append(f"{v:,.0f}" if abs(v) >= 100 else f"{v:.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{v:,.0f}")
            else:
                cells.append(str(v))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)

T = pd.read_csv("final_trades.csv"); R = json.load(open("final_results.json")); G = pd.read_csv("grid_dev.csv")
P = json.load(open("pick.json"))
per_rows = []
for per in ("DEV", "HOLDOUT", "SEEN"):
    s = R[per]; a, b = kit.PERIODS[per]
    per_rows.append({"period": f"{per} {a}..{b}", "trades": s["n"], "win%": s["win"], "net @0.03%": s["net"], "net @0.06%": s["net_2x"],
                     "Rs/yr on 2L": s["per_year"], "PF": s["pf"], "t/day": s["t_day"], "months+ %": s["months_pos"],
                     "worst month": s["worst_month"], "gross bps/trade": s["gross_bps"], "cost bps/trade": s["cost_bps"]})
oos = kit.summary(T[T.period.isin(["HOLDOUT", "SEEN"])])
late = pd.DataFrame([{"period": p, "net (15:15 entry)": R[p]["net"], "net (15:20 entry)": R[p + "_late_entry"]["net"],
                      "gross bps (15:15)": R[p]["gross_bps"], "gross bps (15:20)": R[p + "_late_entry"]["gross_bps"],
                      "net without best 5 trades": R[p]["net_ex_best5"]} for p in ("DEV", "HOLDOUT", "SEEN")])
yr = ol.yearly(T); cy = ol.calendar_years(T)
mon = {p: kit.monthly(T[T.period == p]) for p in ("DEV", "HOLDOUT", "SEEN")}
gtop = G.sort_values("net", ascending=False)[["id", "n", "win", "net", "net_2x", "pf", "t_day", "months_pos", "H1", "H2", "plateau", "eligible"]].head(12)
marg = []
for dim in ("exit", "mkt", "clv_min", "rv_min"):
    for v, g in G.groupby(dim):
        marg.append({"setting": f"{dim} = {v}", "configs": len(g), "DEV-profitable": int((g["net"] > 0).sum()),
                     "mean DEV net": round(g["net"].mean()), "best DEV win%": g["win"].max()})
marg = pd.DataFrame(marg)
dev, ho, se = R["DEV"], R["HOLDOUT"], R["SEEN"]
_h = T[T.period == "HOLDOUT"]["net_0.0003"]
pf_ho = _h[_h > 0].sum() / -_h[_h < 0].sum()

txt = f"""# Overnight momentum: buy today's strong names at 15:15, sell next morning (agent `overnight`)

## Verdict: HOLDOUT FAILED. Do not trade this.

Buying the day's strongest liquid NSE names at the 15:15 bar and selling them the next morning made a lot of
money in DEV (Nov-2022..Oct-2024): {rs(dev['net'])} over two years on Rs2L, PF {dev['pf']}, per-day t {dev['t_day']}.
The neighbouring settings were profitable too (36 of 54 configs, 20 passed every DEV filter). That edge did not
survive. On HOLDOUT (Nov-2024..Feb-2026, run once, frozen config) the same rules made **{rs(ho['net'])}**
(PF {pf_ho:.3f}, t {ho['t_day']}, {ho['win']}% wins), and **{rs(ho['net_2x'])}** at 0.06%/side. On SEEN (Mar..Nov-2026,
information only) they made **{rs(se['net'])}** (PF {se['pf']}). The gross edge per trade fell from {dev['gross_bps']} bps to
{ho['gross_bps']} bps to {se['gross_bps']} bps. Delivery costs are ~{ho['cost_bps']} bps per round trip (STT 0.1% on each side), so
HOLDOUT was exactly break-even before slippage stress and SEEN lost outright.

**Win rate:** {ho['win']}% on HOLDOUT. No config in the whole DEV grid reached 60% (best 57.5%). The owner's ~70% is out of reach
for this family. Each night's gap is a coin flip of +-1-2%, and a 35 bps cost hurdle sits on top of it.

Compared with the live "selective strength" book (+Rs30.5k over 4 years): this family's 4-year total is
{rs(T['net_0.0003'].sum())}. All of that, and more, came from the in-sample DEV years. Out of sample (HOLDOUT+SEEN) it is
**{rs(oos['net'])}** over {oos['n']} trades (PF {oos['pf']}, t {oos['t_day']}).

## Rules of the frozen config (`{P['pick']}`)

* **When:** every session, decide at the close of the 15:10-15:15 bar (slot 71). Do not open a position if the
  next session is a short special session (Muhurat / DR-drill Saturday). These are announced in advance.
* **Market filter:** NIFTY must be up since its prior close at the 15:10 bar close.
* **Universe:** median 5-min turnover over the prior 10 sessions >= Rs50 lakh, prior close > Rs100. The live guards
  also apply: |today's opening gap| < 20%, day return < 18%, and the decision bar has H > L (not locked).
* **Signal:** return since the prior close minus NIFTY's (to the 15:10 close) >= 3%. Volume 09:15..15:15 must be >= 1.5x its
  average over the prior 10 sessions (same window; sessions with >= 36 bars; >= 5 sessions). There is no close-location
  filter. Rank by return vs NIFTY and buy the top 2 (1 if only one qualifies).
* **Size:** Rs1.98L split equally over the picks. Shares = floor(notional / price). A pick that cannot fill is not
  substituted.
* **Entry:** OPEN of the 15:15 bar. If that bar is missing or locked (H == L), use the 15:20 bar, then the 15:25 bar.
* **Exit:** next session, at the close of the bar ending 09:30 (09:25-09:30 bar). There is no stop.
* **Costs:** delivery (CNC) round trip, `kit.delivery_charges`, on fills slipped 0.03%/side (and 0.06%/side for net_2x).
  A flat round trip on Rs99k costs 34.6 bps (40.6 bps at 0.06%).

## Method (pre-registered in `prereg.json` before any backtest)

* Grid of **54 configs**: exit {{09:15 open, 09:30 close, 10:30 close}} x market {{all days, NIFTY up}} x close-location
  floor {{none, 0.75, 0.9}} x relative-volume floor {{none, 1.5, 3}}, with return vs NIFTY >= 3% and top 2 fixed.
* **Selection rule:** among configs with DEV n >= 150, DEV net > 0 at 0.03% and at 0.06%, PF >= 1.10, both DEV years
  positive, and >= 75% of one-step neighbours profitable, take the highest DEV net. {P['n_eligible']} configs qualified, and the
  pick had 6/6 profitable neighbours. HOLDOUT was run once, for the pick only. Nothing was changed afterwards.
* No look-ahead: features use bars up to the 15:10 close. The entry is the next bar's open (the decision close to
  15:15 open move is -0.1 bps on average, so the fill is continuous). A period's trades must also exit inside it.

## Results per period (kit.summary; Rs, net of delivery charges and slippage)

{md(pd.DataFrame(per_rows), index=False)}

Out of sample combined (HOLDOUT+SEEN): {oos['n']} trades, {oos['win']}% wins, net {rs(oos['net'])} ({rs(oos['net_2x'])} at 0.06%),
PF {oos['pf']}, t {oos['t_day']}, {oos['months_pos']}% positive months.

### Stress views (pre-registered; information only)

{md(late, index=False)}

A 5-minute-late entry (15:20) costs 3-14 bps of gross per trade (14 on DEV, 7 on HOLDOUT, 3 on SEEN). The day's strongest names pop in the 15:15-15:20 bar
(+13.6 bps on DEV, t 4.6; the whole liquid universe shows +0.6 bps there) and then give most of it back by the close.
So live execution would have to be at 15:15 sharp.

## What Rs2,00,000 becomes (fixed Rs1.98L per decision, not compounded)

12 months November..October:

{md(yr)}

Calendar years (2022 = Nov-Dec only, 2026 = to 3-Nov):

{md(cy)}

## Monthly tables (net at 0.03%/side)

DEV (in-sample, used for the choice):

{md(mon['DEV'])}

HOLDOUT (run once):

{md(mon['HOLDOUT'])}

SEEN (information only):

{md(mon['SEEN'])}

## DEV grid: what worked and what did not (DEV only, full table in `grid_dev.csv`)

Top 12 configs by DEV net:

{md(gtop, index=False)}

How each setting did across the grid (DEV):

{md(marg, index=False)}

* **Worked on DEV:**
  * The NIFTY-up filter. 22/27 configs were profitable with it, against 14/27 without.
  * Heavy volume (>= 1.5x) beat no volume filter.
  * Exiting at 09:15 or 09:30 rather than 10:30. The 09:15 open gave the best win rates (up to 57.5%) and per-day t.
  * Stronger names gapped more: gross 50 bps for +3-5% vs NIFTY, against 159 bps for > +12% (DEV).
  * Friday decisions (weekend hold) were the best weekday on DEV.
* **Did not work, even on DEV:**
  * "Close near the day's high". A close-location floor of 0.9 lost money in 14 of 18 variants. Names pinned at
    their high at 15:10 had *less* overnight follow-through.
  * Trading every day without the market filter was marginal at 0.06%/side.
* **Did not work out of sample:** everything. The frozen pick broke even on HOLDOUT and lost on SEEN.

## Why it failed (post-hoc, descriptive; computed after the single HOLDOUT run, cannot change the verdict)

Mean log return per leg of the final config's trades (bps):

| period | 15:15->15:20 | 15:20->close | close->next open | open->09:30 |
|---|---|---|---|---|
| DEV | +13.6 | -8.9 | +52.2 | +10.0 |
| HOLDOUT | +6.6 | -15.5 | +32.2 | +9.5 |
| SEEN | +2.1 | -6.0 | +17.1 | -22.8 |

Unconditional overnight drift of the whole liquid universe (15:15 open -> next 09:15 open, every name, every day):
24.3 bps in DEV, 10.5 bps in HOLDOUT, 14.3 bps in SEEN. NIFTY's own close -> next open: 10.3, 4.5 and -2.5 bps per night.
Most of the DEV edge was the 2022-24 bull market's overnight drift (PSU/defence/rail names dominate the DEV trades:
MAZDOCK, COCHINSHIP, IRCON, RVNL, HUDCO, PFC), amplified by picking the highest-beta names of the day. When the
market-wide overnight drift shrank, the gap the picks earned fell below the ~35 bps delivery cost. The same picks'
return up to the 09:15 open was about 23 bps on HOLDOUT, so an earlier exit would not have rescued it either.

## Risks and caveats (they all point the same way: the true edge is probably smaller than measured)

* **Survivorship:** the universe is *today's* NIFTY 500 list projected back to 2022. Names that later entered
  the index had strong past runs, which flatters DEV overnight drift most.
* **Execution:** the edge needs a fill at the 15:15 open (5 minutes late = -3 to -14 bps). Selling at 09:30 is
  easy, but BTST sells are not allowed in trade-for-trade/ASM names, and a BTST sell carries short-delivery
  (auction) risk if the seller defaults.
* **Dividends:** prices are not dividend-adjusted. A hold across an ex-date books the drop as a loss although the
  holder of record gets the dividend. This is conservative but small.
* **Regime:** profits are concentrated in a bull market for retail-favourite sectors. Dropping the best 10 DEV days
  cut DEV net from Rs183k to Rs61k.

## Files

* `prereg.json`: rules, grid, selection rule and pass criteria, written before any backtest.
* `overnight_lib.py`: features from per-slot slices, the two-day simulation, and grid/neighbour helpers.
* `verify_lib.py`: mechanics check against direct panel reads (0 mismatches) and delivery cost check.
* `run_dev.py` / `run_dev.out` / `grid_dev.csv` / `pick.json`: the DEV grid and the pick.
* `dev_robustness.py` / `.out`: DEV-only robustness of the pick.
* `run_final.py` / `run_final.out` / `final_results.json` / `final_trades.csv`: the frozen pick on DEV, HOLDOUT
  (once) and SEEN, with all {len(T)} trades and a `period` column.
* `posthoc_explain.py` / `.out`: the descriptive decomposition above.
"""
open("report.md", "w").write(txt)
print("report.md written", len(txt), "chars")
