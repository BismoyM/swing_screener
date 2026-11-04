"""
make_report.py -- builds report.md (+ portfolio_yearly_base.csv, recommendation_check.csv) from results.pkl.
ai_assisted: true
  HOME=/root/Bismoy_new/bismoy PYTHONDONTWRITEBYTECODE=1 ../../../venv/bin/python3 -B make_report.py
"""
import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import portfolio_engine as pe   # noqa: E402

R = pickle.load(open(os.path.join(HERE, "results.pkl"), "rb"))
RES, RECON, DIFF = R["RESULTS"], R["RECON"], R["DIFF"]
PIDS = list(pe.SPECS)
BASE = {p: RES[(p, "base", "conservative", 1.0, 0.0)] for p in PIDS}
YEARS = ["2021", "2022", "2023", "2024", "2025", "2026"]


def inr(x, sign=False):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n/a"
    neg = x < 0
    n = int(round(abs(x)))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    if neg:
        return "-" + s
    return ("+" + s) if sign and n != 0 else s


def lakh(x):
    return "n/a" if x is None or not np.isfinite(x) else f"Rs{x / 1e5:.2f}L"


def pct(x, d=1, sign=False):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n/a"
    return f"{x:+.{d}f}%" if sign else f"{x:.{d}f}%"


def bar_check(r):
    y = r["years"]
    cov = (y["mom_months_covered"] >= y["months"]).all()
    R1 = bool((y["net"] > 0).all()) if cov else None
    R2 = bool(y["net"].mean() >= 14000 and r["w3"]["cagr"] >= 7)
    wp = r["pool"]["win_pct"]
    R3 = bool(wp >= 65) if np.isfinite(wp) else None
    return R1, R2, R3


def yn(v):
    return "n/a" if v is None else ("yes" if v else "NO")


def rank_key(pid):
    R1, R2, R3 = bar_check(BASE[pid])
    tier = 3 if (R1 and R2 and R3) else 2 if (R1 and R2) else 1 if (R1 and R3) else 0
    return (tier, BASE[pid]["w3"]["end_value"])


ranked = sorted(PIDS, key=rank_key, reverse=True)
PICK = ranked[0]
passing_all = [p for p in PIDS if all(bar_check(BASE[p]))]

# ------------------------------------------------------------------------------------------- CSVs
rows = []
for p in PIDS:
    for _, yy in BASE[p]["years"].iterrows():
        rows.append(dict(portfolio=p, name=pe.SPECS[p]["name"], year=yy["year"], trades=yy["trades"], wins=yy["wins"],
                         win_pct=round(yy["win_pct"], 1), momentum_rs=round(yy["mom_pnl"]),
                         condor_rs=round(yy["condor_pnl"]), net_rs=round(yy["net"]),
                         end_value_on_2L=round(yy["end_value"]), positive_months=yy["pos_months"],
                         months=yy["months"], worst_month_pct=round(yy["worst_month_pct"], 2),
                         worst_month=yy["worst_month"], maxdd_month_end_pct=round(yy["maxdd_month_end"], 2),
                         maxdd_daily_pct=round(yy["maxdd_daily"], 2)))
pd.DataFrame(rows).to_csv(os.path.join(HERE, "portfolio_yearly_base.csv"), index=False)
chk = []
for key, r in RES.items():
    R1, R2, R3 = bar_check(r)
    y = r["years"]
    chk.append(dict(config=r["label"], portfolio=key[0], momentum_variant=key[1], margin_model=key[2],
                    condor_slippage_pct=key[3], cash_yield=key[4], R1_every_year_positive=R1,
                    R2_real_profit=R2, R3_win_ge_65=R3, profitable_years=int((y["net"] > 0).sum()),
                    years_with_full_data=int((y["mom_months_covered"] >= y["months"]).sum()),
                    avg_year_net=round(y["net"].mean()), w3_end_value=round(r["w3"]["end_value"]),
                    w3_cagr=round(r["w3"]["cagr"], 2), win_pct_2021_26=round(r["pool"]["win_pct"], 2)
                    if np.isfinite(r["pool"]["win_pct"]) else None,
                    win_pct_2025_26=round(r["pool"]["win_pct_2526"], 2) if np.isfinite(r["pool"]["win_pct_2526"]) else None))
CHK = pd.DataFrame(chk)
CHK.to_csv(os.path.join(HERE, "recommendation_check.csv"), index=False)

# ------------------------------------------------------------------------------------------- text
L = []
w = L.append
b = {p: BASE[p] for p in PIDS}
W3 = {p: b[p]["w3"] for p in PIDS}
POOL = {p: b[p]["pool"] for p in PIDS}
YV = {p: b[p]["years"].set_index("year") for p in PIDS}
pk = PICK

w("# Rs2,00,000 portfolios from the strategies that survived -- round 3 portfolio analyst")
w("")
w("ai_assisted: true | written 2026-11-04 | folder `research_lab/round3/portfolio/` | pre-registration "
  "`prereg.json` (written before any portfolio number was computed) | run log `run_log.txt`")
w("")
w("## The plain answer")
w("")
w(f"1. **No portfolio here gets about 70% winning trades AND clearly-better-than-deposit profit in today's market "
  f"structure.** That is the trade-off, stated plainly. The only part with a 75-85% win rate is the BANKNIFTY "
  f"condor. Since Nov-2024 BANKNIFTY has had monthly expiries only, so the condor trades 3-4 times a year. On Rs2L it "
  f"made Rs{inr(YV['P2'].loc['2025','net'])} in 2025 ({pct(YV['P2'].loc['2025','net'] / 2000)}) and "
  f"Rs{inr(YV['P2'].loc['2026','net'])} in Jan-Sep 2026 ({pct(YV['P2'].loc['2026','net'] / 2000)}), roughly "
  f"deposit-level money. The momentum book makes the real money, but only "
  f"{pct(POOL['P1']['win_pct'], 0)} of its trades win, and it can have flat or losing years.")
w(f"2. **Best fit under the rule written before the results: {pk} -- {pe.SPECS[pk]['name']}** "
  f"({pe.SPECS[pk]['short']}).")
w(f"   - **Every year positive:** each calendar year 2021-26 started with Rs2L and ended above it, at "
  f"{', '.join(lakh(YV[pk].loc[y, 'end_value']) for y in YEARS)}.")
w(f"   - **Trades:** {pct(POOL[pk]['win_pct'], 0)} of {int(POOL[pk]['trades'])} trades won.")
w(f"   - **Last 3 years:** Rs2L invested at the end of Oct-2023 became {lakh(W3[pk]['end_value'])} by Sep-2026 "
  f"({pct(W3[pk]['cagr'])} a year).")
w(f"   - **Months:** {pct(W3[pk]['pos_months_pct'], 0)} of the 35 months were positive.")
w(f"   - **Risk:** the worst month was {pct(W3[pk]['worst_month_pct'], 1)}. The worst fall from a peak was "
  f"{pct(W3[pk]['maxdd_month_end'], 1)} on month-end values and {pct(W3[pk]['maxdd_daily'], 1)} on daily values.")
w(f"   - **Also passing:** {', '.join(p for p in passing_all if p != pk) or 'none'}. The tie-break "
  f"(3-year end value) chose {pk}.")
w(f"3. **Read {pk}'s small print before trusting it:**")
w(f"   - **The win rate is a blend.** Its condor half wins about 80% of trades and its momentum half about 57%. In "
  f"2025-26 the condor half traded only {int(b[pk]['years'].set_index('year').loc[['2025','2026'],'condor_trades'].sum())} "
  f"times, so {pk}'s win rate was {pct(POOL[pk]['win_pct_2526'], 0)}, not 70%.")
w(f"   - **2026 rests on two trades.** The year is positive only because two condors in Mar and May 2026 made "
  f"Rs{inr(YV[pk].loc['2026','condor_pnl'])} while the momentum half lost Rs{inr(-YV[pk].loc['2026','mom_pnl'])}.")
w("   - **The momentum results are flattering.** They are in-sample for the momentum family and include three "
  "exceptional years (2021, 2023, 2024). Over 2010-20, verifiers found an edge over NIFTY that is plausible but "
  "statistically unproven. They also found that real drawdowns of the full momentum book could reach ~50% in a "
  "crash.")
w(f"4. **If the win rate matters most: P2 (condor only).** It won {pct(POOL['P2']['win_pct'], 0)} of "
  f"{int(POOL['P2']['trades'])} trades and was positive in all six years. It is also the calmest: the worst fall "
  f"from a peak in the last 3 years was {pct(W3['P2']['maxdd_daily'], 1)} on daily values.")
w(f"   - **But the money is small now.** Most of its money came in 2021-22, from weekly expiries that BANKNIFTY no "
  f"longer has (Rs{inr(YV['P2'].loc['2021','net'])} and Rs{inr(YV['P2'].loc['2022','net'])}).")
w(f"   - Because it now trades only 3-4 times a year, most months are flat: only {pct(W3['P2']['pos_months_pct'], 0)} "
  f"of the last 35 months were positive, even though {pct(W3['P2']['win_pct'], 0)} of its trades won.")
w(f"   - Over the last 3 years Rs2L became only {lakh(W3['P2']['end_value'])} ({pct(W3['P2']['cagr'])} a year).")
w("   - **A high win rate that earns deposit-level money is not real profit.**")
w(f"5. **If profit matters most: P4 (momentum, plus condors using the cash in months the momentum book is out of "
  f"the market).**")
w(f"   - **Profit:** over the last 3 years Rs2L became {lakh(W3['P4']['end_value'])} ({pct(W3['P4']['cagr'])} a "
  f"year), and every calendar year was positive.")
w(f"   - **Trades:** only {pct(POOL['P4']['win_pct'], 0)} of trades won.")
w(f"   - **Risk:** the worst fall from a peak was {pct(W3['P4']['maxdd_daily'], 1)} on daily values. In a crash it "
  f"could be several times that.")
w("6. **What none of them can promise:**")
w("   - profit every month (the best managed 60-67% of months);")
w("   - a 70% win rate together with real profit while BANKNIFTY has only monthly expiries;")
w("   - that the 2023-24 momentum years repeat;")
w("   - any protection beyond the 200-day cash filter in a sudden 2008- or 2020-style crash.")
w("")

# ------------------------------------------------------------------------------------------- summary table
w("## 1. The five portfolios at a glance (base case)")
w("")
w("Each calendar year starts with a fresh Rs2,00,000 (2026 = Jan-Sep; the options data ends on 18-Sep-2026). "
  "The momentum book was in cash from Mar to Oct 2026. The last-3-years block invests Rs2L at the close of "
  "31-Oct-2023 and compounds it to Sep-2026.")
w("")
hdr = "| | " + " | ".join(f"{p} {pe.SPECS[p]['name']}" for p in PIDS) + " |"
w(hdr)
w("|---|" + "---:|" * len(PIDS))
for y in YEARS:
    w(f"| Rs2L at end of {y}{' (Jan-Sep)' if y == '2026' else ''} | " +
      " | ".join(inr(YV[p].loc[y, "end_value"]) for p in PIDS) + " |")
w("| Calendar years with a profit | " + " | ".join(f"{POOL[p]['profitable_years']} of 6" for p in PIDS) + " |")
w("| Average yearly gain on Rs2L | " + " | ".join(inr(POOL[p]["avg_net"], True) for p in PIDS) + " |")
w("| Trades 2021-26 (closed round trips) | " + " | ".join(str(int(POOL[p]["trades"])) for p in PIDS) + " |")
w("| Trade win rate 2021-26 | " + " | ".join(pct(POOL[p]["win_pct"]) for p in PIDS) + " |")
w("| Trade win rate 2025-26 (monthly-expiry era) | " + " | ".join(pct(POOL[p]["win_pct_2526"]) for p in PIDS) + " |")
w("| Positive months 2021-26 | " + " | ".join(pct(POOL[p]["pos_months_pct"], 0) for p in PIDS) + " |")
w("| **Last 3 years: Rs2L (31-Oct-2023) became** | " + " | ".join(f"**{inr(W3[p]['end_value'])}**" for p in PIDS) + " |")
w("| Last 3 years: return a year | " + " | ".join(pct(W3[p]["cagr"]) for p in PIDS) + " |")
w("| Last 3 years: trades / won | " + " | ".join(f"{W3[p]['trades']} / {W3[p]['wins']}" for p in PIDS) + " |")
w("| Last 3 years: trade win rate | " + " | ".join(pct(W3[p]["win_pct"]) for p in PIDS) + " |")
w("| Last 3 years: positive months (of 35) | " + " | ".join(f"{W3[p]['pos_months']} ({pct(W3[p]['pos_months_pct'], 0)})" for p in PIDS) + " |")
w("| Last 3 years: worst month | " + " | ".join(f"{pct(W3[p]['worst_month_pct'])} ({inr(W3[p]['worst_month_rs'])}, {W3[p]['worst_month']})" for p in PIDS) + " |")
w("| Last 3 years: max drawdown, month-end / daily | " + " | ".join(f"{pct(W3[p]['maxdd_month_end'])} / {pct(W3[p]['maxdd_daily'])}" for p in PIDS) + " |")
for i, lab in enumerate(["R1 profit every calendar year", "R2 real profit (avg >= Rs14k/yr and 3-yr CAGR >= 7%)",
                         "R3 trade win rate >= 65%"]):
    w(f"| Pre-registered bar: {lab} | " + " | ".join(yn(bar_check(b[p])[i]) for p in PIDS) + " |")
w("")
w("**What counts as a trade.** A trade is a closed round trip: a stock bought and later fully sold (including when "
  "the whole book goes to cash), or one iron condor. It is counted in the month it closes. A win means net P&L "
  "above zero after costs. For momentum, wins are judged from the actual purchase price. In the last-3-years "
  "block, stocks already held on 31-Oct-2023 count as bought that day.")
w("")
w(f"The momentum research also counted 'stock-month picks': {int(sum(b['P1']['years']['picks']))} picks in "
  f"2021-26, of which {pct(100 * b['P1']['years']['picks_up'].sum() / b['P1']['years']['picks'].sum())} were up in "
  f"their month. Either way, momentum wins under 60% of the time. Its profit comes from winners averaging about "
  f"+26% against losers averaging about -9%.")
w("")

# ------------------------------------------------------------------------------------------- components
w("## 2. The building blocks, and the corrections applied")
w("")
w("### 2a. Momentum sleeve (status PLAUSIBLE)")
w("")
w("**Rule.** This is the live rule in `momentum_lab/momentum_paper.py`, run through the researcher's simulator "
  "(`momlib.py`, imported read-only).")
w("- At each month-end close, rank the F&O stocks by 12-month return.")
w("- Hold the top 10 at equal weight.")
w("- Hold 100% cash when NIFTY closes at or below its 200-day average.")
w("")
w("**Universe.** Base case: the **real month-by-month F&O list** (Yahoo prices, including names later dropped from "
  "F&O). This is the list the live engine trades.")
w("- One fix: the membership data starts on 1-Jan-2021, so the first day's list is used for the 31-Dec-2020 "
  "rebalance. Without the fix, Jan-2021 is an artificial cash month: 2021 shows +55% with the fix and +63% without "
  "it.")
w("- Check: the run reproduces the researcher's stored series exactly (max difference 0.0).")
w("")
w("**Costs.** 0.25% per side, the verifier's realistic level, against the research's 0.20%.")
w("")
w("**Alternatives, shown in section 7:**")
w("- the verifier-corrected point-in-time top-150 universe. It reproduces the verifier's rows: 2021 +112.7%, "
  "2022 -1.6%, 2023 +46.9%, 2024 +23.4%, 2025 +7.0%, 2026 +2.2%;")
w("- the survivorship-free exchange panel (2022-02 onwards).")
w("")
w("**Verifier caveats that carry over:**")
w("- 2021-26 is in-sample for the momentum family.")
w("- Over 2010-20 the edge over NIFTY TRI is plausible but not statistically established, and close to zero after "
  "tax.")
w("- Drawdowns depend on the rebalance day and could reach ~50% in a crash.")
w("")
w("### 2b. BANKNIFTY iron condor (the original rule)")
w("")
w("**Rule.**")
w("- Enter only when the nearest expiry is 2-8 days away and ATM implied vol minus 20-day realised vol is at least "
  "5 vol points.")
w("- Sell the 1-SD strangle and buy wings a further 0.5 SD out.")
w("- Stop out when the loss reaches 2x the credit (checked at the close). Otherwise hold to expiry.")
w("")
w("**Reproduction.** A replica of `vrp_backtest.simulate()` matched it trade by trade (`check_condor.out`): "
  "109 trades, 82.6% win, +Rs1,75,824. For the portfolios, four realism changes were made (prereg):")
w("- **Real lot sizes.** One lot of 25 was used for every date. The real lots were 25, then 15 (Jul-2023), then "
  "30/35 (2025), then 30 (2026).")
w("- **Official settlement price.** Expiries were settled on a put-call-parity reconstructed close for 2021-23. "
  "The fix from the earlier clean check settles them at the official final settlement price.")
w("- **Traded legs only.** Each entry leg must have traded that day. This removes the documented 2024-05-29 "
  "wing priced at Rs0.10 with zero volume.")
w("- **Exercise STT** on long legs that finish in the money.")
w("")
w("Sizing: the risk target is 7.5% of the margin capital (Rs15k on Rs2L), capped by margin.")
w("")
rc = RECON.copy()
order = ["C0 original simulate (lot 25, panel settle, Rs15k, no margin)",
         "+ FSP settle, traded-leg screen, exercise STT (lot 25)",
         "+ real lot sizes (Rs15k target, no margin cap)",
         "P2 portfolio (real lots, conservative margin cap on Rs2L)",
         "P2 portfolio, light margin", "C0 at 2% slippage"]
w("| Condor P&L by exit year (Rs) | " + " | ".join(YEARS) + " | all | trades | win |")
w("|---|" + "---:|" * (len(YEARS) + 3))
for v in order:
    x = rc[rc["variant"] == v].set_index("year")
    w(f"| {v} | " + " | ".join(inr(x.loc[y, 'net'], True) if y in x.index else "0" for y in YEARS) +
      f" | {inr(x.loc['all', 'net'], True)} | {int(x.loc['all', 'trades'])} | {x.loc['all', 'win_pct']:.1f}% |")
w("")
top = DIFF.reindex(DIFF["delta"].abs().sort_values(ascending=False).index).head(3)
w(f"The data fixes change {len(DIFF)} trades (net {inr(DIFF['delta'].sum(), True)}), all in 2021-24. The biggest "
  f"changes: " + "; ".join(f"{r.entry_date} ({inr(r.delta, True)}, "
                            f"{'the zero-volume wing print' if r.entry_date == '2024-05-29' else 'settlement price'})"
                            for r in top.itertuples()) + ". See `condor_fix_differences.csv`.")
w("")
w("P2's sizing grows with its capital, so it can come out slightly ahead of the fixed Rs15k run.")
w("")
w("### 2c. What the condor looks like now")
w("")
w("| Period (P2, Rs2L) | condors | win | avg win | avg loss | worst | median peak margin | lots |")
w("|---|---:|---:|---:|---:|---:|---:|---|")
ct = b["P2"]["cal_condor_trades"].copy()
ct["per"] = np.where(ct["entry_date"] < "2023-07-01", "Jan-2021..Jun-2023 (weekly expiries, lot 25)",
                     np.where(ct["entry_date"] < "2024-11-20", "Jul-2023..19-Nov-2024 (weekly expiries, lot 15)",
                              "20-Nov-2024..Sep-2026 (monthly expiries only, expiry-day margin)"))
for per, g in ct.groupby("per", sort=False):
    w(f"| {per} | {len(g)} | {pct(100 * (g['net'] > 0).mean(), 0)} | {inr(g[g['net'] > 0]['net'].mean())} | "
      f"{inr(g[g['net'] <= 0]['net'].mean())} | {inr(g['net'].min())} | {inr(g['margin_peak'].median())} | "
      f"{int(g['lots'].min())}-{int(g['lots'].max())} |")
w("")
w("In the monthly-only row, the Dec-2024 and Jan-2025 trades still used contracts on the old lot of 15. Every "
  "trade since May-2025 has been a single lot of 30-35 units.")
w("")
w("**Context, not used as a component.** A separate round-3 study (`round3/banknifty_monthly_condor`, not "
  "verified) ran this live rule on monthly expiries only for the whole of 2021-26. It found the rule lost money in "
  "2021 and 2023, made about +2.3% a year overall, and that entering one day late hurts badly. The earlier clean "
  "check found the same timing sensitivity. Expect the condor's future to look like its 2025-26 rows, not its "
  "2021-22 rows.")
w("")

# ------------------------------------------------------------------------------------------- margin
w("## 3. Cash, margin and collateral -- how the Rs2L is split")
w("")
w("- **No pledging.** The same rupee is never both a stock holding and option margin. Condor margin is cash held "
  "in the trading account. Stocks are bought with separate cash.")
w("- **Idle cash earns 0%** in every base number. Section 7 (S5) shows what a liquid fund at ~6% would add.")
w("- **Margin model, conservative base.** For each condor, the margin is the SPAN proxy plus exposure margin:")
w("  - SPAN proxy = wider spread width x units, with the credit not netted;")
w("  - exposure margin = 2% of notional on each of the two short legs;")
w("  - from 20-Nov-2024, another 2% on each short leg on expiry day (SEBI's expiry-day ELM), because the rule "
  "holds to expiry.")
w("- **Light model (sensitivity S2).** Width x units plus 2% of notional once, with no expiry-day add-on. Check "
  "your broker's margin calculator: if it shows the light number, use the S2 rows.")
w("")
w("| Peak margin for ONE lot of the condor (conservative model) | range in P2's trades |")
w("|---|---|")
_ct = b["P2"]["cal_condor_trades"].copy()
_ct["per_lot"] = _ct["margin_peak"] / _ct["lots"]
_new = _ct["expiry"] >= "2024-11-20"
for lab, msk in (("lot 25 (2021 - mid-2023)", _ct["lot"] == 25),
                 ("lot 15, before 20-Nov-2024", (_ct["lot"] == 15) & ~_new),
                 ("lot 15, last old-lot monthly contracts (Dec-2024, Jan-2025), with the expiry-day add-on", (_ct["lot"] == 15) & _new),
                 ("lot 30/35 (May-2025 onwards), with the expiry-day add-on", _ct["lot"].isin([30, 35]))):
    g = _ct[msk]["per_lot"]
    if len(g):
        w(f"| {lab} | Rs{inr(g.min())} - Rs{inr(g.max())} ({len(g)} trades) |")
_sk = pd.concat([b[q]["cal_condor_skipped"] for q in ("P3", "P5") if len(b[q]["cal_condor_skipped"])])
_sk = _sk[_sk["why"].str.startswith("1 lot")]
if len(_sk):
    w(f"| one lot of 30/35 in signals skipped by P3/P5 (2025-26) | Rs{inr(_sk['margin_1lot'].min())} - Rs{inr(_sk['margin_1lot'].max())} |")
w("")
w("**Consequence.** Since Nov-2024 a single BANKNIFTY condor needs most of a Rs2L account on expiry day.")
w(f"- Rs1L of margin (P3) is not enough for even one lot under the conservative model. The P3 condor half sat idle "
  f"after Jan-2025: {int(b['P3']['years']['condor_skipped_margin'].sum())} entry signals were skipped for margin in "
  f"the base calendar runs (`condor_skipped_signals.csv`).")
w("- P5 gets around this only in months when the momentum half is in cash.")
w("- With the light margin model, P3 and P5 can trade one lot from their own Rs1L.")
w("")

# ------------------------------------------------------------------------------------------- rules
w("## 4. The five portfolios -- exact rules")
w("")
w("| | Portfolio | Stocks | Option margin | Rule |")
w("|---|---|---|---|---|")
w("| P1 | Momentum only | Rs2L, 10 x ~Rs20k | none | live momentum rule; cash when NIFTY < 200-day average |")
w("| P2 | Condor only | none | Rs2L cash | VRP condor, risk 7.5% of capital (Rs15k), capped by margin (1 lot since Nov-2024) |")
w("| P3 | Half and half | Rs1L, 10 x ~Rs10k | Rs1L cash | as P1 and P2, each half on its own; condor risk Rs7.5k, capped by Rs1L margin |")
w("| P4 | Momentum + condors with idle cash | Rs2L when NIFTY > 200-day average | the whole pot, only in months the momentum book is in cash | condor allowed only in a momentum-cash month, and only if it expires by that month's last trading day; risk 7.5% of the pot |")
w("| P5 | Half and half + idle cash | Rs1L | Rs1L cash, plus the momentum half's cash in its cash months | as P3; in a momentum-cash month, condors that expire within the month may also use the momentum cash |")
w("")
w("**Rebalancing.** Each calendar year starts at the target split. In the last-3-years run the split is restored "
  "every January (rebalancing cost ignored, under 0.1% a year).")
w("")
w("**Practical point for P4/P5.** If a condor expires on the month-end rebalance day, the stock purchases may "
  "have to wait a day for the margin to be released. This is not modelled; it rarely matters.")
w("")

# ------------------------------------------------------------------------------------------- yearly
w("## 5. Each calendar year on its own (Rs2,00,000 on 1 January)")
w("")
for p in PIDS:
    y = YV[p]
    w(f"### {p} -- {pe.SPECS[p]['name']}")
    w("")
    w("| Year | Trades | Won | Win % | Momentum Rs | Condor Rs | Net Rs | Rs2L became | Positive months | "
      "Worst month | Max DD month-end / daily |")
    w("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|")
    for yr in YEARS:
        r = y.loc[yr]
        w(f"| {yr}{' (Jan-Sep)' if yr == '2026' else ''} | {int(r['trades'])} | {int(r['wins'])} | "
          f"{pct(r['win_pct'], 0)} | {inr(r['mom_pnl'], True)} | {inr(r['condor_pnl'], True)} | "
          f"{inr(r['net'], True)} | {inr(r['end_value'])} | {int(r['pos_months'])} of {int(r['months'])} | "
          f"{pct(r['worst_month_pct'])} ({r['worst_month']}) | {pct(r['maxdd_month_end'])} / {pct(r['maxdd_daily'])} |")
    w("")
    if p in ("P3", "P5"):
        sk = int(y["condor_skipped_margin"].sum())
        w(f"Condor entry signals skipped because one lot did not fit the margin: {sk} (all from May-2025 on).")
        w("")

# ------------------------------------------------------------------------------------------- monthly
w("## 6. Last 3 years month by month (Rs2,00,000 invested at the close of 31-Oct-2023)")
w("")
w("**Columns:**")
w("- **Trades closed (won):** stock round trips plus condors closed that month.")
w("- **Stocks held (up):** momentum positions held during the month, and how many rose.")
w("- **Running value:** the whole portfolio at month-end.")
w("")
w("Condor P&L is booked in the month of exit; open condors are not marked at month-end.")
w("")
for p in PIDS:
    t = b[p]["w3_table"]
    s = W3[p]
    w(f"### {p} -- {pe.SPECS[p]['name']}")
    w("")
    w(f"**Summary:** Rs2L became {inr(s['end_value'])} ({pct(s['cagr'])} a year).")
    w(f"- **Trades:** {s['trades']}, of which {s['wins']} won ({pct(s['win_pct'])}). Momentum "
      f"{s['mom_wins']}/{s['mom_trades']}, condor {s['condor_wins']}/{s['condor_trades']}.")
    w(f"- **Months:** {s['pos_months']} of 35 positive ({pct(s['pos_months_pct'], 0)}); "
      f"{pct(s['pos_active_pct'], 0)} of the months in which something was held.")
    w(f"- **Risk:** worst month {pct(s['worst_month_pct'])} ({s['worst_month']}). Max drawdown "
      f"{pct(s['maxdd_month_end'])} on month-end values, {pct(s['maxdd_daily'])} on daily values.")
    w("")
    w("| Month | Trades closed (won) | Stocks held (up) | Condors (won) | Momentum Rs | Condor Rs | Net Rs | Running value |")
    w("|---|---:|---:|---:|---:|---:|---:|---:|")
    for _, r in t.iterrows():
        w(f"| {r['month']} | {int(r['trades_closed'])} ({int(r['winning_trades'])}) | "
          f"{int(r['mom_positions_held'])} ({int(r['mom_positions_up'])}) | {int(r['condor_trades'])} ({int(r['condor_wins'])}) | "
          f"{inr(r['momentum_rs'], True)} | {inr(r['condor_rs'], True)} | {inr(r['net_rs'], True)} | {inr(r['running_value'])} |")
    w("")

# ------------------------------------------------------------------------------------------- sensitivities
w("## 7. Sensitivities -- every configuration that was run")
w("")
w(f"{len(RES)} portfolio configurations were run, all pre-registered. Nothing was selected from this table. The "
  "momentum 'panel' series starts in Feb-2022, so its 2021-22 values are not comparable and are marked n/a.")
w("")
w("| Config | P | " + " | ".join(YEARS) + " | 3-yr end | 3-yr CAGR | Win 2021-26 | Win 2025-26 | R1 | R2 | R3 |")
w("|---|---|" + "---:|" * (len(YEARS) + 4) + "---|---|---|")
for key, r in RES.items():
    y = r["years"].set_index("year")
    cells = []
    for yr in YEARS:
        ok = y.loc[yr, "mom_months_covered"] >= y.loc[yr, "months"]
        cells.append(inr(y.loc[yr, "end_value"]) if ok else "n/a")
    R1, R2, R3 = bar_check(r)
    wp, wp2 = r["pool"]["win_pct"], r["pool"]["win_pct_2526"]
    w(f"| {r['label']} | {key[0]} | " + " | ".join(cells) + f" | {inr(r['w3']['end_value'])} | {pct(r['w3']['cagr'])} | "
      f"{pct(wp) if np.isfinite(wp) else 'n/a'} | {pct(wp2) if np.isfinite(wp2) else 'n/a'} | {yn(R1)} | {yn(R2)} | {yn(R3)} |")
w("")
def _d(cfg_key, base_key, years):
    a = RES[cfg_key]["years"].set_index("year")["end_value"]
    c = RES[base_key]["years"].set_index("year")["end_value"]
    return [float(a[y] - c[y]) for y in years]
_bk = lambda q: (q, "base", "conservative", 1.0, 0.0)
s2 = _d(("P3", "base", "light", 1.0, 0.0), _bk("P3"), ["2025", "2026"]) + _d(("P5", "base", "light", 1.0, 0.0), _bk("P5"), ["2025", "2026"])
s4y = _d(("P5", "int10k", "conservative", 1.0, 0.0), _bk("P5"), ["2024"])[0]
s4w = [RES[(q, "int10k", "conservative", 1.0, 0.0)]["w3"]["end_value"] - BASE[q]["w3"]["end_value"] for q in ("P3", "P5")]
s5 = {q: _d((q, "base", "conservative", 1.0, 0.06), _bk(q), YEARS) for q in ("P2", "P3", "P5")}
s5_lo = min(min(v[:5]) for v in s5.values()); s5_hi = max(max(v[:5]) for v in s5.values())
s6 = _d(("P2", "base", "conservative", 2.0, 0.0), _bk("P2"), YEARS)
w("**How to read the sensitivities:**")
w(f"- **S1, verifier's PIT top-150 universe.** {pk} still makes money every year, but its win rate falls below 65% "
  f"(about 60%). The 3-year result drops to {lakh(RES[(pk, 'pit150', 'conservative', 1.0, 0.0)]['w3']['end_value'])}. "
  f"Momentum on this universe has deeper drawdowns: -21% month-end and -30% daily for P1 in the last 3 years.")
w(f"- **S2, light margin.** Lets P3/P5 trade one condor lot from their own Rs1L. It adds Rs{inr(min(s2))} to "
  f"Rs{inr(max(s2))} a year to P3/P5 in 2025-26 and changes nothing before.")
w(f"- **S4, integer shares.** With Rs10k slots, names priced above Rs10k cannot be bought. P3/P5 lose "
  f"Rs{inr(-s4y)} in 2024, and the 3-year result drops by Rs{inr(-max(s4w))} to Rs{inr(-min(s4w))}. With Rs20k slots "
  f"(P1) it makes no real difference.")
w(f"- **S5, idle cash in a liquid fund at ~6%.** Adds Rs{inr(s5_lo)} to Rs{inr(s5_hi)} a full year to P2/P3/P5. "
  f"For P2 that is Rs{inr(s5['P2'][4])} in 2025, against Rs{inr(YV['P2'].loc['2025','net'])} from the condors.")
w("  - Liquid funds count as cash-equivalent collateral, but brokers apply a ~10% haircut. Rs2L then covers about "
  "Rs1.8L of margin, which is borderline for one lot on expiry day.")
w("  - Rates in 2021-22 were nearer 3.5-5%.")
w(f"- **S6, condor slippage 2% per fill.** Costs P2 Rs{inr(-max(s6[:4]))} to Rs{inr(-min(s6[:4]))} a year in "
  f"2021-24 and Rs{inr(-max(s6[4:]))} to Rs{inr(-min(s6[4:]))} since. No conclusion changes.")
w("")

# ------------------------------------------------------------------------------------------- recommendation
w("## 8. Recommendation")
w("")
w("**The rule fixed before the results:**")
w("- R1: profit in every calendar year 2021-26;")
w("- R2: average gain of at least Rs14k a year and a 3-year CAGR of at least 7%;")
w("- R3: a trade win rate of at least 65%.")
w("")
w(f"Rank: all three, then R1+R2, then R1+R3; ties broken by 3-year value. Passing all three: "
  f"{', '.join(passing_all)}. **Pick: {pk}.**")
w("")
w(f"**{pk} -- {pe.SPECS[pk]['name']}: what to run**")
w("- **Momentum half.** Put Rs1L into the live momentum rule: 10 F&O stocks of about Rs10k each, rebalanced at "
  "the month-end close, all cash when NIFTY is below its 200-day average.")
w("- **Condor half.** Keep Rs1L as cash in the F&O account. Run the VRP-gated BANKNIFTY condor only when one lot's "
  "peak margin, including the expiry-day add-on, fits.")
w("- **Momentum-cash months.** When the momentum half is in cash, its cash may also serve as condor margin, but "
  "only for a condor that expires by that month's last trading day.")
w(f"- **Expect:** about {pct(POOL[pk]['win_pct'], 0)} winning trades over a mixed regime, falling to about "
  f"{pct(POOL[pk]['win_pct_2526'], 0)} while BANKNIFTY has only monthly expiries. Expect "
  f"{pct(POOL[pk]['pos_months_pct'], 0)} or fewer positive months.")
w("- **Long-run profit, a judgement:** probably high single digits to low teens per cent a year before tax, if "
  "momentum delivers its long-run 12-19% on half the money and the condor half earns 5-7%. Not the 2021-24 "
  "figures.")
w("")
w("**What it cannot promise:**")
w(f"- **Profit every month.** {pct(100 - W3[pk]['pos_months_pct'], 0)} of the last 35 months were flat or negative.")
w(f"- **About 70% winning trades now.** It was {pct(POOL[pk]['win_pct_2526'], 0)} in 2025-26.")
w("- **Profit every year.** 2026 was saved by two condor trades. The long momentum history has losing years such "
  "as 2011 (-9%) and 2018 (-19%), and on half the capital those would show.")
w("- **Crash protection.** The verifiers' tests suggest a momentum book can fall 40-50% in a fast crash before "
  "the 200-day filter reacts. On P5 that is roughly a 20-25% fall in the whole account.")
w("")
w("**Alternatives:**")
w(f"- If 70%+ winning trades matters more than profit, run P2 and accept roughly deposit-level returns (about "
  f"Rs{inr(YV['P2'].loc['2025','net'])} in 2025). Keep its margin in a liquid fund.")
w("- If profit matters more than win rate, run P4. It earned the most, with every year positive in 2021-26, but "
  "only 60% winning trades and the momentum book's full drawdown risk.")
w("- Do not run P3 as designed. Its condor half cannot hold even one lot since Nov-2024 under the conservative "
  "margin model.")
w("")

# ------------------------------------------------------------------------------------------- caveats
w("## 9. What these numbers do not include")
w("")
w("- **Tax.**")
w("  - Momentum gains are short-term: 20% STCG since Jul-2024, 15% before.")
w("  - Option P&L is business income taxed at your slab rate.")
w("  - After tax, the momentum edge over a NIFTY index fund is small.")
w("- **Condor fills.** The condor uses end-of-day settle prices with 1% slippage. Stops are checked at the close "
  "only, so intraday spikes and gap fills beyond the next close are invisible.")
w("  - The live paper engine enters at 14:40-15:10, close to the settle.")
w("  - Entering one day late cost 55-65% of the condor's profit in the earlier clean check.")
w("- **Small samples.** There are 8 condor trades in the monthly-expiry era, and the momentum results rest on "
  "about 180 trades over a strong 2021-26 market.")
w("- **Dead names.** The momentum universe uses names that were in F&O at the time, including names later dropped "
  "from F&O. It is free of the static-list bias. Names that died before 2021 are irrelevant here.")
w("- **Costs.** Momentum 0.25% per side; option charges per `gamma_lab/costs.py` (the unverified 2026-04 STT rise "
  "is not applied, a negligible effect).")
w("- **Fresh-start costs** at each 1 January are ignored (under 0.3% a year).")
w("")

# ------------------------------------------------------------------------------------------- files
w("## 10. Files (all in this folder)")
w("")
w("**Rules and run history**")
w("- `prereg.json` -- the pre-registration.")
w("- `run_log.txt` -- every run, and the one definitional fix found in the audit of run 1.")
w("")
w("**Code** (read-only imports from `vrp_lab`, `gamma_lab`, `momentum_long_history`)")
w("- `condor_engine.py`, `check_condor.py`, `momentum_series.py`, `portfolio_engine.py`, `run_all.py`, "
  "`make_report.py`.")
w("")
w("**Results**")
w("- `portfolio_yearly_base.csv` -- calendar years, base case.")
w("- `portfolio_yearly_all_configs.csv`, `portfolio_summary_all_configs.csv`, `recommendation_check.csv` -- every "
  "configuration.")
w("- `portfolio_monthly_last3y.csv` -- 35 months x 5 portfolios.")
w("- `portfolio_daily_last3y.csv` -- daily values used for the drawdowns.")
w("- `condor_trades_reference_C0.csv`, `condor_trades_by_portfolio.csv`, `condor_skipped_signals.csv`, "
  "`condor_fix_differences.csv`, `condor_reconciliation_by_year.csv` -- condor detail.")
w("- `momentum_monthly_base.csv`, `momentum_trades_base.csv`, `momentum_runs.pkl` -- momentum detail.")
w("- `results.pkl` -- everything above.")
w("")
w("**Logs:** `check_condor.out`, `momentum_series.out`, `run_all.out`, `run_all_run1.out`.")

open(os.path.join(HERE, "report.md"), "w").write("\n".join(L) + "\n")
print("report.md written;", len(L), "lines; pick", PICK, "| passing all:", passing_all)
