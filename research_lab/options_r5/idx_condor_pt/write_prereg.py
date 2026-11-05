"""
write_prereg.py -- writes prereg.json BEFORE any P&L of the round-5 grid is computed.

ai_assisted: true
"""
import hashlib
import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as CM  # noqa: E402
import configs as C  # noqa: E402

if os.path.exists(os.path.join(HERE, "prereg.json")):
    raise SystemExit("prereg.json already exists -- never overwrite a pre-registration")
CHECKS = ["repro_baseline.py", "engine_check.py", "explore_structure.py", "smoke_test.py", "write_prereg.py"]
G = C.grid()
pre = {
    "written_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    "study": "Round 5, family 'index monthly iron-condor book with profit-taking' (NIFTY, BANKNIFTY, FINNIFTY, "
             "MIDCPNIFTY). Goal: >=70% winning trades AND >=10%/yr on Rs2,00,000, proven out of sample.",
    "code_sha256": CM.sha256_files(),
    "check_scripts_sha256": {f: hashlib.sha256(open(os.path.join(HERE, f), "rb").read()).hexdigest() for f in CHECKS},
    "seen_before_writing": [
        "round-3 reports (banknifty_monthly_condor, nifty_weekly_condor) and round-2 conclusions given in the task",
        "repro_baseline.out / engine_check.out: round 3's BN-L-g5-s1 baseline reproduced (its P&L is round 3's "
        "published result); data-port identity, build2 == build, Black-76 == BS, charges == gamma_lab.costs",
        "explore_structure.out: structural statistics only (monthly-contract identification, data coverage, gate "
        "pass rates, build results and screen drops, width, credit, credit/width, 1-lot max loss, margin per lot) "
        "over 2021-2026 -- no exits, no P&L",
        "smoke_test.out: entry counts, skip reasons, lots, max loss, margin of 7 configs on IS -- no P&L, no win "
        "rate, no exit reasons",
    ],
    "data": {
        "options": "~/gamma_lab_data/parquet/by_symbol/{NIFTY,BANKNIFTY,FINNIFTY,MIDCPNIFTY}.parquet, EOD settle "
                   "(= close for traded strikes), 2021-01-01..2026-09-18; front MONTHLY contract only",
        "monthly_contract": "NIFTY/BANKNIFTY: bmc_lib rule (label listed longest); FINNIFTY/MIDCPNIFTY: latest label "
                            "of the month dated on/before the last scheduled expiry weekday (icp_lib.SCHEDULE_WD) "
                            "because bmc_lib's rule picks weeklies for them in thin 2021-23 months",
        "re_dating_and_lots": "bmc_lib re-dating merges and lot repair (BANKNIFTY 2023-09/12 5->15; NIFTY "
                              "quarterlies 25->50); lot = the contract's own lot",
        "spot_rv": "NIFTY official close (yahoo_daily.pkl) with panel fallback; others underlying_panel close "
                   "(2021-23 put-call-parity reconstruction); RV20 = stdev of 1-session log returns in the last "
                   "20 sessions x sqrt(252), >= 15 valid returns required (gaps in FIN/MIDCP panels)",
        "iv": "Black-76, trading-day clock T = sessions/252 (sessions after d up to and including expiry), "
              "forward = put-call-parity forward of the monthly chain, discount 6.5% on calendar time; ATM = clean "
              "tradable strike nearest the forward within 1%; IV = mean of CE and PE IVs",
        "settlement": "expiry legs at FSP = expiring rows' settle on expiry day (index close fallback)",
        "calendar": "NIFTY option dates U Yahoo NIFTY dates (+2021-03-30, +2025-02-01), weekdays after data end",
    },
    "fixed_rules": {
        "entry": "first session inside the window on which: gate passes, all four legs pass the clean-price "
                 "screens (no-arb + put-call parity + volume>0 + OI>0) with volume >= 50 lots and OI >= 50 lots, "
                 "strikes within max(1.5 steps, 0.1 SD) of target, 0 < credit < width, one lot's max loss <= "
                 "Rs15,000 and the margin fits; fill at that day's settle with adverse slippage; never on the "
                 "last day of a run; decisions use day-d closes and enter at the day-d settle",
        "structure": "short call nearest S + s*SD, short put nearest S - (s + k)*SD, long wings nearest a further "
                     "0.5 SD out; SD = S * IV_td * sqrt(sessions/252)",
        "positions": "at most one open condor per index; index priority NIFTY > BANKNIFTY > FINNIFTY > MIDCPNIFTY",
        "re_entry": "policy 'once' = one entry per index per monthly cycle; 'after_pt' = after a profit-take, a new "
                    "entry from the next session if still inside the window and the gate passes again; never after "
                    "a stop",
        "exits": "checked at the close on clean marks from the day after entry, never on expiry day: profit-take "
                 "if credit - cost_to_close >= pt*credit; stop if cost_to_close - credit >= stop*credit; exit at the "
                 "day's settle with adverse slippage on all four legs; a day without clean marks for all legs -> "
                 "no check (next clean day decides); otherwise held to expiry and cash-settled at FSP",
        "slippage": "index max(1% of premium, Rs0.05) per leg per fill; 2x = max(2%, Rs0.10)",
        "charges": "per executed order: Rs20 + exchange + SEBI + stamp(buy) + GST 18% + option-sale STT (0.05% / "
                   "0.0625% from 2023-04 / 0.10% from 2024-10 / 0.15% from 2026-04 conservative); expiry: no orders, "
                   "STT 0.125% (0.15% from 2026-04) on exercised in-the-money long legs",
        "sizing": "lots = floor(15000 / ((width - credit) * lot)); 0 -> skip",
        "margin": "per condor = worst-side width x units + 2% of S x units per short leg (+2% per short leg on its "
                  "expiry day for expiries >= 2024-11-20, reserved at entry); projected peak of all open condors "
                  "(sum of base + largest same-expiry add-on) <= Rs1,80,000; lots reduced to fit, 0 -> skip and retry "
                  "on a later window day",
        "period_end": "positions open on the last day of a run are closed at that day's marks (IS: 2023-12-29; "
                      "OOS: 2026-09-18)",
    },
    "grid": {
        "lattice": "X {H, P50N, P50Y, P70N, P70Y} x W {E 9-21, L 4-8 sessions} x G {0,2,4} x S {1.0,1.25} x "
                   "K {0,0.25} x T {2,3} = 240 points",
        "fraction": "all 30 X x W x G cells, each with a complementary (S,K,T) pair; pair q = (iX + 2 iW + iG) mod 4 "
                    "over Q0 {(1.0,0,2),(1.25,0.25,3)} Q1 {(1.0,0,3),(1.25,0.25,2)} Q2 {(1.0,0.25,2),(1.25,0,3)} "
                    "Q3 {(1.0,0.25,3),(1.25,0,2)}",
        "neighbours": "one step on one lattice axis (configs.neighbours): X along H<->P70<->P50 keeping R, R N<->Y "
                      "(profit-take configs), W, G one step, S/K/T other level; neighbours outside the fraction "
                      "are run OOS post-pick for criterion 6",
    },
    "configs": {cid: {k: v for k, v in cfg.items() if k != "syms"} for cid, cfg in G.items()},
    "n_configs": len(G),
    "splits": {"IS": [CM.IS_FROM, CM.IS_TO], "OOS": [CM.OOS_FROM, CM.OOS_TO],
               "years_convention": "(end - start).days / 365.25: IS 2.995, OOS 2.713"},
    "selection_rule_IS": {
        "eligible": "ALL of: E1 IS win >= 70% (net of costs, 1x); E2 IS net >= 10%/yr of Rs2L; E3 IS net > 0 at 2x "
                    "slippage; E4 IS max DD (daily MTM) >= -Rs40k and worst month >= -Rs20k (worst of closed-trade "
                    "and MTM monthly P&L); E5 IS trades >= 20/yr; E6 at most one losing calendar year in 2021-2023",
        "pick": "eligible config with the highest IS net (1x); ties: higher win%, then better worst IS year",
        "fallback_if_none_eligible": "F1 best IS net among win >= 70% and net > 0; else F2 best IS net among net > 0; "
                                     "else F3 best IS net overall -- the fallback pick still gets the single OOS "
                                     "pass and is judged by the bar literally",
    },
    "pass_bar": {
        "1": "win rate >= 70% net of costs in IS AND OOS",
        "2": "net / 200000 / years >= 10% in IS AND OOS",
        "3": "net > 0 in >= 5 of the 6 calendar years 2021..2026 (exit-date basis; IS run for 2021-23, OOS run for "
             "2024-26)",
        "4": "max drawdown of daily mark-to-market equity >= -Rs40,000 AND worst calendar month >= -Rs20,000 "
             "(worst of closed-trade and MTM monthly P&L) in each period",
        "5": ">= 20 trades per year on average in each period",
        "6": "OOS net > 0 at 2x slippage AND more than half of the pick's lattice neighbours OOS net > 0 (post-pick)",
        "verdict": "PASS = all six; NEAR_MISS = criterion 1 holds and net > 0 in IS and OOS but some of 2-6 fail; "
                   "else FAIL",
    },
    "procedure": [
        "run_is.py: 60 configs x {1x, 2x} on IS only (no 2024+ dates visible) -> selection.json",
        "run_oos_pick.py: the ONE OOS pass for the pick (1x, 2x) -> oos_pick.json, trades.csv",
        "postpick.py (post-pick diagnostics, not for selection): whole grid on OOS (1x, 2x) + Spearman IS-vs-OOS; "
        "neighbours of the pick on OOS (criterion 6); sensitivities of the pick (t+1 entry, no expiry-day ELM "
        "add-on, NIFTY+BANKNIFTY only); entries dropped by the screens per index",
        "make_report.py: yearly.csv, monthly_last3y.csv, report.md (narrative.md prose inserted if present)",
        "--dry flags run the OOS/post-pick/report code paths on 2023 (IS) dates only, with dry_ files",
    ],
    "caveats": [
        "EOD data only: entries at the day's settle (last-30-minute VWAP); profit-takes and stops are checked at "
        "the close, never intraday and never on the entry day; intraday spikes through a stop that reverse, and "
        "gaps beyond the next close, are invisible.",
        "Decisions on day d use day-d closes/settles and enter at the day-d settle (round-3 convention); a live "
        "engine would decide on ~14:40-15:10 quotes.",
        "2021-23 spot/RV of BANKNIFTY, FINNIFTY and MIDCPNIFTY come from put-call-parity reconstructed closes "
        "(NIFTY uses the official close); FINNIFTY/MIDCPNIFTY panels have gaps in 2021-23, so their RV and entries "
        "are sparse in-sample.",
        "FINNIFTY/MIDCPNIFTY monthly contracts are identified by an NSE weekday schedule because bmc_lib's rule "
        "mislabels weeklies for them in 2021-23; their chains are thin, most of their entries are dropped by the "
        "screens, and they matter mostly out of sample -> IS and OOS books are not the same mix.",
        "Margin follows the task's conservative model (width x units, credit not netted, 2% exposure per short leg, "
        "+2% per short leg on expiry day from 2024-11-20, reserved at entry at the entry spot); real broker margins "
        "for hedged condors are usually lower. In 2025-26 one NIFTY/BANKNIFTY lot needs ~Rs1.6-1.8L, so about one "
        "condor fits at a time.",
        "Option-sale STT 0.15% and exercise STT 0.15% from 2026-04-01 are applied conservatively (not "
        "independently verified).",
        "Slippage is a proxy: bhavcopy has no bid/ask.",
        "Positions open at the end of a run are closed at that day's marks (IS 2023-12-29, OOS 2026-09-18).",
        "A profit-take closes all four legs (wings worth Rs0.05 still cost an order) -- slightly conservative.",
        "The Rs15k cap bounds the structural max loss (width - credit) x units; realised losses can exceed it "
        "slightly through exit slippage and charges.",
        "Trade counts are small; a few trades move each result.",
    ],
}
json.dump(pre, open(os.path.join(HERE, "prereg.json"), "w"), indent=1)
print("prereg.json written", pre["written_at"], "configs:", len(G))
for f, h in pre["code_sha256"].items():
    print(f"  {f}: {h[:16]}")
