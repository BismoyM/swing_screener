"""
repro_baseline.py -- step 1: reproduce round 3's BN-L-g5-s1 baseline with the validated round-3 code.

ai_assisted: true

Imports research_lab/round3/banknifty_monthly_condor/{bmc_lib,bmc_engine,configs}.py READ-ONLY (python -B,
so no bytecode is written there) and re-runs the live rule on BANKNIFTY monthly expiries exactly as round 3's
oos_pass.py did (IS 2021-01-01..2023-12-29 force-closed at the split, OOS 2024-01-01..2026-09-18, 1% slippage).
Compares every trade with round 3's stored trades_baseline.csv.
Output: repro_baseline.out (stdout), repro_baseline_trades.csv.
"""
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R3 = os.path.abspath(os.path.join(HERE, "..", "..", "round3", "banknifty_monthly_condor"))
sys.path.insert(0, R3)
import bmc_engine as E  # noqa: E402
import bmc_lib as L  # noqa: E402
import configs  # noqa: E402

IS_FROM, IS_LAST = "2021-01-01", "2023-12-29"
OOS_FROM, OOS_LAST = "2024-01-01", "2026-09-18"


def main():
    cfg = configs.grid()[configs.BASELINE]
    print("baseline config", configs.BASELINE, cfg)
    datas = {"BANKNIFTY": L.MonthlyData("BANKNIFTY")}
    tri, eqi, mi = E.run(datas, cfg, IS_FROM, IS_LAST, 1.0, end_label="split_end")
    tro, eqo, mo = E.run(datas, cfg, OOS_FROM, OOS_LAST, 1.0, end_label="data_end")
    tr = pd.concat([tri.assign(split="IS"), tro.assign(split="OOS")], ignore_index=True)
    tr.drop(columns=["net_raw"]).to_csv(os.path.join(HERE, "repro_baseline_trades.csv"), index=False)
    ref = pd.read_csv(os.path.join(R3, "trades_baseline.csv"))
    print(f"reproduced trades: {len(tr)}   stored trades_baseline.csv: {len(ref)}")
    keys = ["split", "entry_date", "exit_date", "expiry", "lots", "units", "reason", "legs"]
    num = ["net", "gross", "charges", "credit", "width", "max_loss", "margin"]
    a = tr[keys + num].reset_index(drop=True)
    b = ref[keys + num].reset_index(drop=True)
    same_len = len(a) == len(b)
    if same_len:
        key_eq = (a[keys].astype(str).values == b[keys].astype(str).values).all(axis=1)
        num_diff = (a[num].astype(float) - b[num].astype(float)).abs().max(axis=1)
        print(f"trades with identical keys (dates, expiry, lots, units, reason, legs): {int(key_eq.sum())}/{len(a)}")
        print(f"max |difference| in net/gross/charges/credit/width/max_loss/margin over all trades: "
              f"{float(num_diff.max()):.4f}")
        for split in ("IS", "OOS"):
            m = a["split"] == split
            print(f"  {split}: trades {int(m.sum())}, net reproduced {a.loc[m, 'net'].sum():,.0f} vs stored "
                  f"{b.loc[m, 'net'].sum():,.0f}, win {100 * (a.loc[m, 'net'] > 0).mean():.1f}% vs "
                  f"{100 * (b.loc[m, 'net'] > 0).mean():.1f}%")
        ok = bool(key_eq.all()) and float(num_diff.max()) < 0.5
    else:
        ok = False
    print("MATCH" if ok else "MISMATCH")
    print("IS meta:", mi)
    print("OOS meta:", mo)


if __name__ == "__main__":
    main()
