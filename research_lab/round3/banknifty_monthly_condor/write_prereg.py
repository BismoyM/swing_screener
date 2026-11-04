"""write_prereg.py -- writes prereg.json BEFORE any outcome is computed. ai_assisted: true"""
import hashlib
import json
from datetime import datetime

import configs

files = ["bmc_lib.py", "bmc_engine.py", "configs.py"]
sha = {f: hashlib.sha256(open(f, "rb").read()).hexdigest()[:16] for f in files}
grid = configs.grid()

prereg = {
    "written_at": datetime.now().isoformat(timespec="seconds"),
    "study": "VRP-gated iron condor on MONTHLY expiries (BANKNIFTY; optional NIFTY sleeve), Rs2L account",
    "code_sha256_16": sha,
    "seen_before_writing": [
        "structural statistics only (explore_structure.out): gate-pass frequency per DTE window, "
        "condor width / credit-to-width / 1-lot max loss / margin per lot, leg volume and OI",
        "smoke_test.out: entry counts, skip reasons, sizing and margin of 4 configs on IS "
        "(no P&L, no win rate, no exit reasons)",
        "earlier rounds' findings listed in the task (weekly-expiry results 2021-2026)",
    ],
    "data": {
        "options": "~/gamma_lab_data/parquet/by_symbol/{BANKNIFTY,NIFTY}.parquet (EOD settle = close)",
        "spot_rv": "underlying_panel.parquet close (2021-2023 = put-call-parity reconstruction, "
                   "2024+ published); RV = 20-day close-to-close stdev x sqrt(252)",
        "monthly_expiry": "per calendar month, the (re-dated) expiry label listed longest before expiry",
        "re_dating": "a label that stops trading before its expiry and is succeeded on the next "
                     "trading day by a label within 7 days is merged into the successor",
        "lot_size_fix": "a monthly whose lot differs from both neighbouring monthlies (which agree) "
                        "takes the neighbours' lot (BANKNIFTY 2023-09/12: 5->15; NIFTY quarterlies 25->50)",
        "settlement": "FSP = expiring contracts' settle on expiry day (= official close 2024+)",
    },
    "fixed_rule": {
        "gate": "clean ATM IV of the front monthly (mean CE/PE IV at the clean tradable strike "
                "nearest spot, within 1% of spot; T = calendar DTE/365) minus RV20 >= gate",
        "structure": "short call/put = nearest clean tradable strike to S +/- short_sd x SD; wings "
                     "nearest clean tradable strike beyond the short to a further 0.5 SD; "
                     "SD = S x IV x sqrt(DTE/365); skip if any strike is further than "
                     "max(1.5 strike steps, 0.1 SD) from its target (vrp_paper.py)",
        "liquidity": "every entry leg: settle>0, OI>0, passes no-arb + put-call-parity screens, "
                     "volume >= 50 lots and OI >= 50 lots on the entry day",
        "entry": "same-day settle (live engine enters 14:40-15:10), no entry on the last day of a run",
        "stop": "cost-to-close at clean marks - credit >= 2 x credit, checked at the close from the "
                "day after entry, never on expiry day; exit at marks with adverse slippage",
        "expiry": "cash-settled at FSP intrinsic, no slippage",
        "slippage": "1% (base) and 2% of premium per fill, minimum one tick (0.05)",
        "charges": "Rs20/order brokerage, exchange fee, SEBI fee, stamp (buy), GST 18%, option-sale "
                   "STT (dated: 0.05% / 0.0625% from 2023-04 / 0.10% from 2024-10 / 0.15% from "
                   "2026-04 [conservative, Budget-2026 change not independently verified]); STT on "
                   "exercised in-the-money LONG legs at expiry 0.125% of intrinsic (0.15% from 2026-04)",
        "sizing": "target max loss Rs20,000 per entry: lots = max(1, round(20000 / max_loss_per_lot)), "
                  "reduced until lots x max_loss_per_lot <= Rs25,000; 0 lots -> skip",
        "margin": "per condor = worst-side width x units (SPAN proxy, credit not netted) + exposure "
                  "margin 2% of notional on EACH of the two short legs; total margin of open condors "
                  "<= Rs2,00,000 (lots reduced to fit, 0 -> skip and retry later in the window)",
        "windows": {"W1": "front-monthly DTE 22-35", "W2": "15-21", "W3": "9-14", "W4": "2-8"},
    },
    "configs": {cid: {k: v for k, v in c.items()} for cid, c in grid.items()},
    "n_configs": len(grid),
    "baseline_task1": configs.BASELINE,
    "splits": {
        "IS": "entries 2021-01-01..2023-12-28, run ends 2023-12-29 (open condors force-closed at marks)",
        "OOS": "entries 2024-01-01..2026-09-17, run ends 2026-09-18 = data end (open condors "
               "closed at that day's marks, labelled data_end)",
        "procedure": "all 40 configs on IS (1% and 2% slippage) -> select ONE by the rule below -> "
                     "ONE out-of-sample pass that evaluates every config (reported for "
                     "transparency, not used for selection) plus the sensitivities below",
    },
    "selection_rule_IS": {
        "eligible": [
            "IS net > 0 at 1% AND at 2% slippage",
            "IS win rate >= 65% (1%)",
            "IS net >= 0 in each calendar year 2021, 2022, 2023 (by exit date, 1%)",
            "IS trades >= 30",
        ],
        "rank": "IS net / max(|IS max drawdown of daily mark-to-market equity|, Rs5,000), 1% slippage; "
                "tie -> higher IS net",
        "if_none_eligible": "take the best rank among configs with >= 30 IS trades and declare "
                            "that no config met the IS bar",
    },
    "own_bar_OOS": [
        "OOS net > 0 at 2% slippage",
        "OOS win rate >= 65% (1%)",
        "OOS profit factor >= 1.3 (1%)",
        "OOS net >= 0 in each calendar year 2024, 2025, 2026 (partial) (1%)",
        "OOS max drawdown of daily MTM equity no worse than -Rs40,000 (1%)",
        "OOS trades >= 20",
        "OOS net >= 7% of Rs2L per year (FD-equivalent, ~Rs38k over 2.72 years) (1%)",
    ],
    "sensitivities_after_selection": {
        "applies_to": "the selected config and the baseline, IS and OOS windows",
        "t_plus_1": "signal at t close, fill at t+1 settle with the same strikes",
        "exposure_one_leg": "exposure margin on one short leg only (lighter margin)",
        "paper_sizing": "vrp_paper.py sizing: Rs15k, lots = max(1, round(15000/max_loss_per_lot)), no cap",
    },
    "reporting": "trades.csv (selected config, IS+OOS, 1%), trades_all_configs.csv, monthly.csv, "
                 "is_results.csv, oos_results.csv, report.txt; yearly = calendar years by exit date, "
                 "Rs2L + that year's net (not compounded)",
}
with open("prereg.json", "w") as f:
    json.dump(prereg, f, indent=1)
print("prereg.json written:", prereg["written_at"], "configs:", len(grid), sha)
