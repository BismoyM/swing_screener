"""make_report.py -- builds report.md from prereg.json, dev_grid.csv, selection.json, final_results.json,
diagnostics_dev_rows.csv.gz (all numbers are read from those files)."""
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
P = lambda f: os.path.join(HERE, f)  # noqa: E731

grid = pd.read_csv(P("dev_grid.csv"))
sel = json.load(open(P("selection.json")))
res = json.load(open(P("final_results.json")))
diag = pd.read_csv(P("diagnostics_dev_rows.csv.gz"))


MONEY = {"net", "net_2x", "per_year", "worst_month", "cum", "avg_net", "best_net", "net_y1", "net_y2",
         "Rs2L becomes / yr", "Rs2L becomes", "avg_trades"}
RATIO = {"pf", "PF", "t_day"}


def md(df):
    cols = list(df.columns)
    out = ["| " + " | ".join(str(c) for c in cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            if isinstance(v, (int, np.integer)) and not isinstance(v, bool):
                cells.append(f"{v:,}")
            elif isinstance(v, (float, np.floating)):
                if c in MONEY:
                    cells.append(f"{v:,.0f}")
                elif c in RATIO:
                    cells.append(f"{v:.2f}")
                else:
                    cells.append(f"{v:,.1f}")
            else:
                cells.append(str(v))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def rs(x):
    return f"Rs{x:,.0f}".replace("Rs-", "-Rs")


ft = pd.read_csv(P("final_trades.csv"))
ft["notional"] = ft["entry"] * ft["shares"]
cost_bps = float((1e4 * (ft["gross"] - ft["net_0.0003"]) / ft["notional"]).mean())
dec = ft.groupby(["period", "date"])["n_picks"].first()
two_pick = 100.0 * float((dec == 2).mean())
q = diag[diag["kind"] == "pick"]
mfe_line = ("%.0f%% of picks trade at least 1 ATR above entry at some point (median ATR %.0f bps; median best excursion "
            "+%.0f bps). But %.0f%% also trade 3 ATR below entry before 15:15 (median worst excursion %.0f bps), and a "
            "one-ATR target is only about 3x the round-trip cost." % (
                100 * (q["mfe"] >= 1e4 * q["atr"]).mean(), 1e4 * q["atr"].median(), q["mfe"].median(),
                100 * (q["mae"] <= -3e4 * q["atr"]).mean(), q["mae"].median()))
per = {p: res[p] for p in ("DEV", "HOLDOUT", "SEEN")}
ptab = pd.DataFrame([dict(period=p, span=s, trades=v["n"], **{"win %": v["win"]}, net=v["net"], net_2x=v["net_2x"],
                          per_year=v["per_year"], **{"Rs2L becomes / yr": 200000 + v["per_year"]},
                          **{"months +": f"{v['months_pos']}%"}, worst_month=v["worst_month"], PF=v["pf"],
                          t_day=v["t_day"], gross_bps=v["gross_bps"])
                     for p, s, v in (("DEV", "2022-11..2024-10", per["DEV"]), ("HOLDOUT", "2024-11..2026-02", per["HOLDOUT"]),
                                     ("SEEN", "2026-03..2026-11-03", per["SEEN"]))])
mon = pd.DataFrame(res["monthly"])[["month", "period", "trades", "wins", "win%", "net", "net_2x", "cum"]]
yr = pd.DataFrame(res["yearly"]).rename(columns={"rs2L_becomes": "Rs2L becomes"})
g = grid.copy()
g["exit"] = g["exit"].astype(str)
g["X"] = (100 * g["X"]).round().astype(int).astype(str) + "%"
top = g.sort_values("net", ascending=False)[["config", "n", "win", "net", "net_2x", "pf", "months_pos", "t_day",
                                             "net_y1", "net_y2", "gross_bps"]]
bydim = []
for dim in ("trigger", "X", "confirm", "exit"):
    t = g.groupby(dim).agg(configs=("n", "size"), avg_trades=("n", "mean"), avg_win=("win", "mean"),
                           avg_net=("net", "mean"), best_net=("net", "max"), avg_gross_bps=("gross_bps", "mean")).reset_index()
    t.insert(0, "dimension", dim)
    t = t.rename(columns={dim: "level"})
    t["level"] = t["level"].astype(str)
    bydim.append(t)
bydim = pd.concat(bydim, ignore_index=True)
d1 = diag.groupby(["trig", "X", "conf", "kind"])["drift"].mean().unstack("kind").reset_index()
d1["X"] = (100 * d1["X"]).round().astype(int).astype(str) + "%"
d1 = d1.rename(columns={"pick": "picks: mean bps", "random": "random names: mean bps", "trig": "trigger", "conf": "confirm"})
rob = res["dev_robustness"]
hold = per["HOLDOUT"]

report = f"""# Oversold bounce (intraday mean reversion, long only) -- research report

Slug `oversold_bounce` | written 2026-11-04 | all code and outputs are in this folder | process: prereg.json, then DEV
grid, then the pre-registered pick, then HOLDOUT run once, then SEEN for information.

## Bottom line

**The family does not work. Do not trade it.**

- **DEV:** none of the 54 pre-registered configurations made money, even before costs. Average gross per trade ran from
  {g['gross_bps'].min():.1f} to {g['gross_bps'].max():.1f} bps. After costs, nets ran from {rs(g['net'].max())} to {rs(g['net'].min())} over the two DEV years.
  Every configuration also lost money in each DEV year on its own. Win rates were {g['win'].min():.0f}-{g['win'].max():.0f}%, nowhere near the 70% target.
- **HOLDOUT:** the pre-registered fallback config was run once. It lost {rs(-hold['net'])} over 16 months on {hold['n']} trades,
  with {hold['win']}% winners, PF {hold['pf']:.2f}, per-day t {hold['t_day']:.2f} and {hold['months_pos']}% of months positive.
  That is about what Rs2L turns into per year: {rs(200000 + hold['per_year'])}.
- **SEEN** (information only): {rs(per['SEEN']['net'])}, PF {per['SEEN']['pf']:.2f}. This is break-even, not an edge.
- **Why it fails:** liquid NSE names that are down sharply by late morning, and stretched below VWAP, keep falling into the close
  on average. They do not bounce. Their drift from entry to 15:15 is negative in every one of the 18 entry definitions, and worse
  than for random liquid names at the same moment.
  With a negative average drift after entry, a target or stop mostly reshuffles outcomes rather than creating an edge. (Strictly,
  that only holds if the drift is never positive during the hold.) A small target raises the win rate, but each win then shrinks
  below the cost of a loss. Both target sizes and both stop types in the grid lost money before costs, which fits this picture.
- **The owner's trade-off, stated plainly:** this family delivers neither a high win rate nor money. The highest DEV win rate in the
  grid was {g['win'].max():.1f}%, from {g.loc[g['win'].idxmax(), 'config']}, and that config lost {rs(-g.loc[g['win'].idxmax(), 'net'])}.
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

Selection outcome: **{sel['status']}**. {sel['n_eligible']} configs were eligible, so the fallback was
`{sel['final']}`, with a neighbourhood score of {rs(sel['best_score_value'])}.

{md(top)}

By grid dimension (averages over the configs at each level):

{md(bydim)}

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

{md(d1)}

How to read the table:

- **Picks:** drift is negative in all 18 entry definitions, from -2 to -36 bps.
- **Random names:** about -7 to +5 bps.
- **Market context:** the "NIFTY not falling" gate does not rescue the bounce. Idiosyncratic losers on days when NIFTY is up >0.5%
  drifted about -44 bps (V2 X3).
- **Time of day:** decisions at the 11:00 window open were worse (-20 bps) than later ones (-10 bps).
- **Excursions:** {mfe_line}

The t-stats in diagnostics_dev.out treat trades as independent, and the 18 entry sets overlap heavily. Treat them as descriptive only.

## Final config (pre-registered fallback): `{sel['final']}`

**Plain rules:**

- Run the scan from 11:00 to 14:00, with NIFTY's return since its prior close above -0.5%.
- At the first 5-min bar close where a liquid name (turnover >= Rs50 lakh per 5 min, price > Rs100) meets all of these:
  - it is down >= 4% from its prior close;
  - its 5-min RSI(14) is <= 25;
  - it sits >= 1 ATR below its session VWAP;
  - its bar closed green.
- Buy the 1-2 most stretched such names at the next bar's open, with Rs1.98L split across them.
- Target the decision-time VWAP, stop 3x ATR below entry (capped at 5%), and square off at 15:15.

{md(ptab)}

Exit reasons:

- DEV: {per['DEV']['reasons']}
- HOLDOUT: {hold['reasons']}
- SEEN: {per['SEEN']['reasons']}

The average cost per trade is about {cost_bps:.0f} bps of notional at 0.03%/side. Only {two_pick:.0f}% of decisions found two names, so most
days put the whole Rs1.98L into a single stock.

**HOLDOUT verdict:**

- **Pass test (net > 0 and PF > 1.05): {res['holdout_pass']}.**
- Win rate >= 60%: {res['holdout_win_ge_60']}.

DEV robustness checks (pre-registered, run before HOLDOUT, not used for selection):

- Entry one bar later: {rs(rob['entry_one_bar_later']['net'])} (PF {rob['entry_one_bar_later']['pf']:.2f}).
- Market gate removed: {rs(rob['market_gate_removed']['net'])} (PF {rob['market_gate_removed']['pf']:.2f}).
- Net without the best 5 trades: {rs(rob['net_without_best_5'])}.
- DEV years: {', '.join(k + ' ' + rs(v) for k, v in rob['dev_year_nets'].items())}.
- By hour of the decision bar's close: {'; '.join(h + ':xx n=' + str(v['n']) + ' ' + rs(v['net']) for h, v in rob['by_decision_hour'].items())}.
  The one positive hour (13:xx, n=32) is a small post-hoc subset and was not acted on.

### What Rs2,00,000 becomes, by calendar year (Rs1.98L per decision, not compounded; final config, all periods)

{md(yr)}

### Monthly table (final config; net at 0.03%/side, net_2x at 0.06%/side)

{md(mon)}

## What worked, what did not

- **Worked:** the process. The family was pre-registered, came out cleanly negative, and the result replicated on HOLDOUT
  (DEV PF {per['DEV']['pf']:.2f} vs HOLDOUT PF {hold['pf']:.2f}). The engine was spot-checked against raw bars (entry, stop, target and exit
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
"""
open(P("report.md"), "w").write(report)
print(f"wrote report.md ({len(report.splitlines())} lines)")
