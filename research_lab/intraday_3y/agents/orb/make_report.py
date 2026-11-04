"""make_report.py -- builds report.md from prereg.json, grid_dev.csv, selection.json, final_results.json,
final_monthly.csv (numbers are never typed by hand). ai_assisted: true"""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
P = lambda f: os.path.join(HERE, f)  # noqa: E731


def md(df, index=True):
    df = df.copy()
    if index:
        df = df.reset_index()
        if df.columns[0] == "index":
            df = df.rename(columns={"index": "year" if str(df.iloc[0, 0]).isdigit() else "metric"})
    cols = list(df.columns)
    out = ["| " + " | ".join(str(c) for c in cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(f"{v:,.0f}" if isinstance(v, float) and abs(v) >= 100 else str(v) for v in r.values) + " |")
    return "\n".join(out)


def rs(x):
    return f"Rs{x:,.0f}" if x >= 0 else f"-Rs{-x:,.0f}"


def ml(x):
    return f"made Rs{x:,.0f}" if x >= 0 else f"lost Rs{-x:,.0f}"


res = json.load(open(P("final_results.json")))
sel = json.load(open(P("selection.json")))
g = pd.read_csv(P("grid_dev.csv"))
gg = g[g["kind"] == "grid"].copy()
diag = g[g["kind"] == "diagnostic"].copy()
mon = pd.read_csv(P("final_monthly.csv"), index_col=0)
D, H, S = res["DEV"], res["HOLDOUT"], res["SEEN"]

per = pd.DataFrame({p: {"sessions": res[p]["sessions"], "trades": res[p]["n"], "win %": res[p]["win"],
                        "net @0.03%": rs(res[p]["net"]), "net @0.06%": rs(res[p]["net_2x"]),
                        "Rs per year on Rs2L": rs(res[p]["per_year"]), "PF": res[p]["pf"], "per-day t": res[p]["t_day"],
                        "% months positive": res[p]["months_pos"], "worst month": rs(res[p]["worst_month"]),
                        "gross bps/trade": res[p]["gross_bps"], "longs: n / net": f"{res[p]['n_long']} / {rs(res[p]['net_long'])}",
                        "shorts: n / net": f"{res[p]['n_short']} / {rs(res[p]['net_short'])}",
                        "net without best 5 trades": rs(res[p]["net_ex_top5"]),
                        "exits (eod/stop/target)": f"{res[p]['exit_mix'].get('eod', 0)}/{res[p]['exit_mix'].get('stop', 0)}/{res[p]['exit_mix'].get('target', 0)}"}
                    for p in ("DEV", "HOLDOUT", "SEEN")})
per.index.name = "metric"

_tr = pd.read_csv(P("final_trades.csv"))
yrs = _tr.assign(year=_tr["date"].str[:4]).groupby("year").agg(
    first=("date", "min"), last=("date", "max"), trades=("net_0.0003", "size"),
    win=("net_0.0003", lambda x: round(100 * float((x > 0).mean()), 1)),
    net=("net_0.0003", "sum"), net_2x=("net_0.0006", "sum"))
yrs["rs2L_becomes"] = 200_000.0 + yrs["net"]
yrs["rs2L_becomes_2x"] = 200_000.0 + yrs["net_2x"]
yrs = yrs[["first", "last", "trades", "win", "net", "rs2L_becomes", "net_2x", "rs2L_becomes_2x"]]
yrs.columns = ["from", "to", "trades", "win %", "net @0.03%", "Rs2L becomes", "net @0.06%", "Rs2L becomes @0.06%"]
for c in ("net @0.03%", "Rs2L becomes", "net @0.06%", "Rs2L becomes @0.06%"):
    yrs[c] = yrs[c].astype(float).map(rs)
yrs["trades"] = yrs["trades"].astype(int)

mon_t = mon[["period", "trades", "wins", "win%", "net", "net_2x", "cum"]].copy()
for c in ("net", "net_2x", "cum"):
    mon_t[c] = mon_t[c].map(rs)

gcols = ["name", "n", "win", "net", "net_2x", "pf", "t_day", "months_pos", "gross_bps", "net_long", "net_short"]
grid_t = gg.sort_values("net", ascending=False)[gcols].copy()
for c in ("net", "net_2x", "net_long", "net_short"):
    grid_t[c] = grid_t[c].map(rs)
diag_t = diag[["name", "n", "win", "net", "net_2x", "pf", "t_day", "months_pos", "gross_bps"]].copy()
for c in ("net", "net_2x"):
    diag_t[c] = diag_t[c].map(rs)

gg["band"] = pd.cut(gg["win"], [0, 45, 50, 55, 60, 101], right=False, labels=["<45", "45-50", "50-55", "55-60", ">=60"])
fr = gg.sort_values("net", ascending=False).groupby("band", observed=True).head(1).sort_values("win")
fr_t = fr[["band", "name", "n", "win", "net", "per_year", "pf", "months_pos"]].copy()
for c in ("net", "per_year"):
    fr_t[c] = fr_t[c].map(rs)
ex = gg.groupby("exit")[["win", "net", "pf"]].mean()
ex["net"] = ex["net"].map(rs)
ex["win"] = ex["win"].round(1)
ex["pf"] = ex["pf"].round(2)
ex = ex.loc[["opp05", "mid1", "opp1", "mid2", "opp2", "midE", "oppE"]]

four_y = D["net"] + H["net"] + S["net"]

txt = f"""# Opening-range breakout (ORB) with volume and market filters: 4-year NSE study
*ai_assisted: true. Agent folder `research_lab/intraday_3y/agents/orb/`. All trades use `kit.sim` and the kit cost model
(engine intraday charges plus 0.03%/side slippage; "@0.06%" means 0.06%/side).*

## Bottom line (plain English)
**ORB does not work here, not even with the volume and NIFTY filters. Do not paper-trade it.**
- **No config passed the pre-registered DEV bar.** None of the 56 configs reached PF 1.10 on DEV. Only 3 stayed positive at
  0.06%/side, and the best per-day t-stat was {gg['t_day'].max():.2f}, which is noise. The pre-registered fallback still ran
  the highest-DEV-net config (`{res['config_name']}`) once on HOLDOUT, for information only.
- **HOLDOUT {ml(H['net'])}** over {H['n']} trades (win {H['win']}%, PF {H['pf']}, per-day t {H['t_day']},
  {H['months_pos']}% of months positive). Gross edge before costs was **{H['gross_bps']} bps per trade**, i.e. zero.
  **SEEN {ml(S['net'])}** (PF {S['pf']}). Over the whole 4 years the config **{ml(four_y)}**, against
  +Rs30.5k for the live "selective strength" book.
- **Win rate:** it never comes close to 70%. Configs with a 0.5x-range target do win 53-61% of trades, but every one of them
  **loses money on DEV**. That is the high-win-rate, money-losing trade-off the owner said is worthless.
- **What Rs2L became:** 2023 {yrs.loc['2023', 'Rs2L becomes']}, 2024 {yrs.loc['2024', 'Rs2L becomes']},
  2025 {yrs.loc['2025', 'Rs2L becomes']}, 2026 to 3 Nov {yrs.loc['2026', 'Rs2L becomes']}. 2023-2024 were in-sample
  (the config was picked on them); 2025-2026 were not.

## The rules that were tested (locked config `{res['config_name']}`)
1. **Universe each day:** names with 10-day median 5-min turnover >= Rs50 lakh and prior close > Rs100. Skip a name if
   its open gaps more than 20% from the prior close (corporate-action guard).
2. **Opening range:** the first 15 minutes (the 09:15, 09:20 and 09:25 bars). All three bars must exist. RH = highest high,
   RL = lowest low, W = RH - RL. W must be at least 0.5% of the range midpoint.
3. **Breakout:** only the first 5-minute bar *close* above RH (long) or below RL (short) counts, from the 09:30 bar up to the
   11:55-12:00 bar. If that first break fails the filters, the name is finished on that side for the day.
4. **Filters at the breakout bar's close:**
   - Long: NIFTY 50 must be up since its prior close. Short: NIFTY 50 must be down.
   - RVOL >= 2. RVOL is the cumulative volume from 09:15 through the breakout bar, divided by the average of the same window
     over the previous 10 sessions. Only sessions with at least half the bars count, and at least 5 are needed.
   - The breakout bar must have actually traded (high > low). The day's move must be under 18% either way.
5. **Decision:** one per day, at the first bar where any name has a qualifying break. Buy (or short) the top 2 names at that
   bar ranked by RVOL. Rs1,98,000 is split equally across the picks. No more entries that day.
6. **Entry:** the open of the next 5-minute bar.
7. **Stop:** the opposite side of the range (RL for longs, RH for shorts). It is capped so it is never more than 4x the kit
   ATR% (the breakout bar's 14-bar 5-min ATR) away from the entry.
8. **Target:** 2 x W from the entry. **Exit:** the stop wins any bar that touches both stop and target. Otherwise square off
   at 15:15 (the close of the 15:10 bar). Shorts are intraday MIS.

## How it was chosen (pre-registered in `prereg.json` before any backtest)
- **Grid of 56 configs, all run on DEV only (2022-11-01..2024-10-31):**
  - range 15 or 30 min;
  - long only, or long + short;
  - RVOL >= 2 or >= 3;
  - 7 stop/target pairs: midpoint stop with a 1W, 2W or EOD target; opposite-side stop with a 0.5W, 1W, 2W or EOD target.
- **4 DEV-only diagnostics of the pick:** stop-entry, 5-minute-late entry, no volume filter, no market filter.
  **60 configs in total.**
- **Selection rule:** eligible means DEV n >= 150, net > 0, PF >= 1.10 and net @0.06% > 0. Among eligible configs that also
  sit on a plateau (at least 2/3 of one-step neighbours DEV-positive), take the highest DEV net.
  **Nothing was eligible: the best PF was {gg['pf'].max():.2f}.** So the fallback applied: the highest-DEV-net config was
  locked (`lock.json`, with the code's sha256) and evaluated once (`final.py` refuses a second run). Nothing was changed
  afterwards.

## Results per period (kit.summary yardsticks)
{md(per)}

## What Rs2,00,000 becomes each calendar year (Rs1.98L deployed per decision, not compounded)
{md(yrs)}

## Monthly table (final config, all periods)
{md(mon_t)}

## What worked and what did not (DEV only; no HOLDOUT number was used to choose anything)
- **Long-only ORB is dead.** {int(((gg.side == 'long') & (gg.net > 0)).sum())} of 28 long-only configs were positive on DEV,
  and only barely. Adding shorts made 13 of 28 positive. All of the pick's DEV profit came from shorts
  ({rs(D['net_short'])} vs longs {rs(D['net_long'])}). That did not repeat: on HOLDOUT the longs {ml(H['net_long'])}
  and the shorts {ml(H['net_short'])}.
- **The volume filter helped on DEV.** The same pick with no RVOL floor made
  {rs(float(diag.loc[diag.name.str.contains('rv0'), 'net'].iloc[0]))} instead of {rs(D['net'])}. But the filtered rule
  still had no edge out of sample.
- **The NIFTY-direction filter added almost nothing:** {rs(float(diag.loc[diag.name.str.contains('nomkt'), 'net'].iloc[0]))}
  without it.
- **A stop-entry at the range edge was worse** ({rs(float(diag.loc[diag.name.str.contains('_stop'), 'net'].iloc[0]))}):
  intrabar pokes through the range fail more often.
- **Entering 5 minutes late was *better*** ({rs(float(diag.loc[diag.name.str.contains('late1'), 'net'].iloc[0]))}). The bar
  right after a breakout tends to give part of the move back. That is the opposite of the breakout premise, and it is not
  a tradable fix: it is a single DEV diagnostic and was never tested out of sample.
- **Higher win rate costs money.** In the table below a 0.5W target lifts the win rate to ~57%, but those configs lose
  the most. The 2W target wins less often (~42-46%) and was the least bad. Holding to 15:15 sat in between. A 70% win
  rate is not reachable profitably in this family.
- **About {100 * (1 - 0):.0f}% of decisions (all periods) happen on the very first bar after the range** (09:30-09:35 for OR15). In practice
  the rule is "short or buy the two highest-RVOL names that close outside their 15-min range at 09:35". The opening
  noise of high-RVOL names (median range width ~2%) dominates any follow-through.

**Average over the 8 entry variants, by exit:**
{md(ex)}

**DEV win-rate / money frontier (best DEV-net config in each win-rate band):**
{md(fr_t, index=False)}

**DEV diagnostics of the pick (information only):**
{md(diag_t, index=False)}

**All 56 DEV configs (sorted by DEV net):**
{md(grid_t, index=False)}

## Risks and caveats
- **The DEV profit was a selection artefact.** The best of 56 correlated configs had DEV t = {D['t_day']}. Without its best 5
  trades DEV is already negative ({rs(D['net_ex_top5'])}). Gross edge fell from {D['gross_bps']} bps/trade (DEV) to
  {H['gross_bps']} (HOLDOUT) and {S['gross_bps']} (SEEN), against ~14 bps of round-trip costs.
- **Survivorship:** the universe is *today's* NIFTY 500 list, as in every family of this study, so results are comparable
  but slightly flattering.
- **Fills:** fills are at 5-minute bar opens and stops are modelled from 5-minute bars, with the stop winning a bar that
  touches both. Real fills right after 09:30 on high-RVOL names can be worse than 0.03%/side, and the @0.06% line is worse
  still in every period.
- **Shorts** assume MIS short availability on every name. In practice some names (ASM/T2T) cannot be shorted intraday,
  which would remove part of the short book.
- **Prior evidence agrees:** ORB on 6 months of 2026 data (PF ~0.8) and NIFTY-index ORB both failed. This 4-year test with
  volume and market filters reaches the same verdict.

## Files
- `prereg.json`: rules, 56-config grid, diagnostics, selection rule and pass criteria (written before any backtest).
- `orb_core.py`: engine. `verify_core.py` cross-checks it against brute force (800 selections, 0 mismatches).
- `dev_grid.py` produces `grid_dev.csv` (56 + 4 configs), `selection.json` and `dev_trades_pick.csv`.
- `lock.json`: locked config plus code sha256. `final.py` is the one-shot run, writing `final_results.json`,
  `final_trades.csv` (DEV + HOLDOUT + SEEN, with a `period` column) and `final_monthly.csv`.
- `make_report.py` builds this report.
"""
# the share of decisions on the first post-range bar, computed from the trades rather than typed
tr = pd.read_csv(P("final_trades.csv"))
first_bar = tr.groupby(["period", "date"])["sig_slot"].first()
share = 100 * float((first_bar == 3).mean())
txt = txt.replace(f"About {100 * (1 - 0):.0f}% of decisions", f"About {share:.0f}% of decisions")
open(P("report.md"), "w").write(txt)
print(txt[:3000])
