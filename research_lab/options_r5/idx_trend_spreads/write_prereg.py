"""
write_prereg.py -- writes prereg.json BEFORE any P&L is computed.

ai_assisted: true
"""
import os
from datetime import datetime

import common as K
import configs as C

assert not os.path.exists("prereg.json"), "prereg.json already written"
support = ["bn_backfill_check.py", "explore_structure.py", "smoke_test.py", "write_prereg.py"]
pre = dict(
    written_at=datetime.now().isoformat(timespec="seconds"),
    ai_assisted=True,
    study="Trend-conditioned index credit spreads on NIFTY + BANKNIFTY MONTHLY expiries, one Rs2,00,000 "
          "account (research_lab/options_r5/idx_trend_spreads)",
    code_sha256=K.code_hashes(),
    support_sha256={f: K.sha256(f) for f in support},
    seen_before_writing=[
        "task-cited prior reports (round 2 put-write / short-vol, round 3 monthly + weekly condors, AGENTS.md)",
        "bn_backfill_check.out: BANKNIFTY back-fill validation (index levels only, no option P&L)",
        "explore_structure.out / structure_signal_frequency.csv: entry-day structure only (IV, RV, gate pass "
        "rate, widths, credits after entry slippage, 1-lot max loss, share fitting the Rs15k cap, margin, "
        "leg liquidity, entry-signal frequency per config); no exits, no P&L",
        "smoke_test.out: synthetic-chain arithmetic checks + real-data entry counts, skip reasons, sizing and "
        "margin of 4 configs on IS (no P&L, no win rate, no exit reasons)"],
    data=dict(
        options="~/gamma_lab_data/parquet/by_symbol/{NIFTY,BANKNIFTY}.parquet; front MONTHLY contract only "
                "(bmc_lib.MonthlyData: re-dating merges, lot repair, FSP = expiry-day settle of expiring rows)",
        nifty_close="research_lab/round3/yahoo_daily.pkl 'nifty' (official close), panel close where missing",
        banknifty_close="underlying_panel close 2021-01-01+ (2021-23 PCP reconstruction, 2024+ published); "
                        "2019-06..2020-12 back-filled by a 13-bank basket (NNLS weights on 2021 daily log returns) "
                        "only so the 200-DMA exists from the first IS day (out-of-window validation: return corr "
                        "0.995, trend-state agreement 98-99% in 2022-01..2023-06)",
        calendar="sessions = option-data dates U Yahoo NIFTY dates; sessions to expiry = sessions after d up to "
                 "and including the expiry day"),
    fixed_rule=dict(
        decision_timing="all decisions on day d use day-d closes/settles; entries at day-d settle (round-3 "
                        "convention); exits checked at the close from the day after entry (EOD only)",
        trend_states="T200: close > 200-DMA -> up, < -> down. S50: SMA50(d) - SMA50(d-20 sessions) > 0 -> up, "
                     "< 0 -> down. BOTH: up if both up, down if both down, else neutral",
        side_rules="TS (trend side only): up -> bull put credit spread, down -> bear call credit spread, neutral -> "
                   "nothing. UP (uptrend puts only): up -> bull put credit spread, else nothing",
        controls="C-P: bull put spread every eligible day (no trend filter). C-B: bull put AND bear call spreads "
                 "(independent positions). Not selectable",
        iv="ATM IV on a trading-day clock: Black-76, variance time = sessions/252, discount on calendar days/365, "
           "spot = PCP spot of the clean chain (panel close if missing or > 2% away); ATM strike = clean tradable "
           "strike nearest spot within 1%; IV = mean(CE IV, PE IV)",
        rv="RV20 = stdev of the last 20 close-to-close log returns x sqrt(252) (NIFTY official close; BANKNIFTY "
           "panel/back-filled close)",
        structure="short strike = nearest liquid clean strike to S -/+ k x SD (put/call), long wing = nearest "
                  "liquid clean strike beyond the short to a further 0.5 SD; SD = S x IV_td x sqrt(sessions/252); "
                  "skip if a strike is > max(1.5 strike steps, 0.1 SD) from its target or the short is not OTM",
        liquidity="every leg on the entry day: settle > 0, OI > 0, passes the bmc_lib no-arbitrage + "
                  "put-call-parity screens, volume >= 50 lots and OI >= 50 lots",
        entry="inside the config's window (sessions to the front monthly expiry), at most one open position per "
              "index (control C-B: per index and side); re-entry while flat allowed on later days of the window, "
              "never on the day of an exit; no entry on the last day of a run",
        exits="stop: cost-to-close at clean marks - credit >= 2 x credit; profit-take (if set): cost-to-close <= "
              "50% of credit; checked at the close from the day after entry on clean marks only (a leg without a "
              "clean mark -> no check that day); exits at that day's settle with adverse slippage; otherwise held "
              "to expiry and cash-settled at FSP intrinsic (no exit order, no slippage)",
        slippage="adverse, per leg per fill: max(1% of premium, Rs0.05); 2x = max(2%, Rs0.10)",
        charges="gamma_lab.costs.option_charges per leg (dated STT/exchange/SEBI/stamp/GST, Rs20 per order; a "
                "cash-settled leg has no exit order) + 0.05% of premium on option SALES from 2026-04-01 "
                "(0.15% STT, conservative) + exercise STT on LONG legs finishing ITM at expiry: 0.125% of intrinsic "
                "(0.15% from 2026-04-01, conservative)",
        sizing="lots = floor(Rs15,000 / ((width - credit) x lot)); skip if 0 (one lot exceeds the cap); lot = the "
               "contract's own lot (bmc_lib repair of bad lot_size rows)",
        margin="per position = width x units + 2% of notional on the short leg, +2% more for expiries from "
               "2024-11-20 (expiry-day exposure margin, reserved at entry); total margin of open positions <= "
               "Rs1,80,000 (lots reduced; 0 -> skip)",
        split_ends="IS and OOS are separate runs; positions open on the last IS day (2023-12-29) and on 2026-09-18 "
                   "close at that day's marks with slippage"),
    grid=dict(
        axes=dict(trend_state=list(C.STATES), side_rule=list(C.SIDE_RULES), short_sd=list(C.K_LEVELS),
                  window_sessions=list(C.WIN_LEVELS), profit_take=["50%", "none"],
                  gate=["none", "IV_td - RV20 >= 0"]),
        fixed=dict(wing_sd=0.5, stop_x_credit=2.0, underlyings=["NIFTY", "BANKNIFTY"]),
        design="96 combinations exceed the 64 cap -> inside each of the 6 (trend state x side rule) cells, the "
               "half-fraction of the four two-level axes with defining relation I = -ABCD (k 0.75=-1/1.0=+1, "
               "window 4-8=-1/9-21=+1, pt none=-1/50%=+1, gate none=-1/on=+1; keep code product -1): 48 trend "
               "configs + 16 controls (C-P, C-B on the same 8 settings) = 64",
        half_fraction_settings=[C._tag(*c) for c in C.COMBOS],
        trend_configs=[c["id"] for c in C.TREND],
        control_configs=[c["id"] for c in C.CONTROL],
        n_configs=len(C.ALL)),
    splits=dict(IS=list(C.IS), OOS=list(C.OOS),
                years_for_per_year="(last - first + 1 days) / 365.25 -> IS 2.998, OOS 2.716"),
    selection_rule=C.SELECTION_RULE,
    pass_bar=dict(
        c1="win rate >= 70% net of costs in IS AND in OOS",
        c2="net profit on Rs2L >= 10%/yr in IS AND in OOS (net / 200000 / years)",
        c3="profitable in >= 5 of the 6 calendar years 2021..2026 (2026 = Jan-Sep; IS run for 2021-23, OOS "
           "run for 2024-26; trades counted in their exit year)",
        c4="max drawdown of the daily mark-to-market equity <= Rs40,000 and worst calendar month >= -Rs20,000 "
           "in each period (worst month = lower of realized-by-exit-month and month-end MTM change)",
        c5=">= 20 trades per year on average in each period",
        c6="OOS net > 0 at 2x slippage AND a majority (>= 4 of 7) of the pick's one-step neighbours OOS net > 0 "
           "(post-pick)",
        near_miss="criterion 1 holds and net > 0 in both periods, but some of 2-6 fail",
        fail="otherwise"),
    neighbours="the two other trend states, the other side rule, and each of the four two-level axes flipped "
               "(these four lie outside the half-fraction and are run post-pick with the same code) = 7",
    oos_protocol="oos_pass.py runs ONCE for the pick (1x and 2x slippage) and refuses to run again; afterwards "
                 "postpick.py runs the whole grid on OOS (labelled post-pick diagnostic), the neighbours, the "
                 "sensitivities and the filter-value analysis; IS-vs-OOS Spearman rank correlation reported. A dry "
                 "run of oos_pass/postpick on the IS window (env ITS_DRY=1, dry_* files) may be used first to "
                 "test code paths",
    sensitivities_of_pick=["2x slippage (bar)", "t+1 entry (next day's settle, same strikes, liquidity re-checked)",
                           "entry-day margin (no expiry-day reservation)",
                           "BANKNIFTY trend from its own panel history only (no back-fill)",
                           "NIFTY-only and BANKNIFTY-only books"],
    filter_value=("each trend config vs its matched control (UP -> C-P, TS -> C-B, same spread settings): net per "
                  "trade and total net, IS and OOS; the filter 'adds value' if the trend config beats its control "
                  "in BOTH periods; plus, inside the controls, with-trend vs counter-trend/neutral trades per "
                  "trend state"),
    benchmark="live paper condor (vrp_lab/vrp_paper.py) ~ +2.3%/yr on Rs2L = the money bar to beat",
    deliverables=["prereg.json", "trades.csv", "yearly.csv", "monthly_last3y.csv", "report.md"],
)
K.jdump(pre, "prereg.json")
print("prereg.json written", pre["written_at"])
for f, h in pre["code_sha256"].items():
    print(f"  {f:16s} {h}")
