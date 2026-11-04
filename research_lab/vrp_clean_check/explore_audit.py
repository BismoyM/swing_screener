"""explore_audit.py -- EXPLORATORY: look at the original trades through the clean layer.
ai_assisted: true"""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pandas as pd                    # noqa: E402
import vcc_lib as L                    # noqa: E402
import vcc_audit as A                  # noqa: E402
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
pd.set_option("display.max_colwidth", 200)
for sym in ("BANKNIFTY",):
    D = L.Data(sym)
    for sp, (a, z) in L.SPLITS.items():
        tr, daily, det = L.simulate(D, {}, a, z, record=True)
        au = A.audit(D, det)
        print(f"\n===== {sym} {sp}: {len(au)} entries")
        print(au.category.value_counts().to_string())
        print(au[["entry_date", "expiry", "dte", "atm_k", "atm_CE_px", "atm_PE_px", "atm_CE_vol", "atm_PE_vol",
                  "atm_CE_pcpdev_pct", "atm_bad", "atm_untraded", "iv_orig", "iv_clean", "vrp_orig", "vrp_clean",
                  "gate_clean_pass", "legs_bad", "legs_untraded", "credit_used", "credit_fair", "net",
                  "category"]].to_string())
