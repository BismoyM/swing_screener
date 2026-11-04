"""POST-HOC (after the freeze; never used to choose): does any slow regime sort each sleeve's P&L the same way
in A and in B? For every indicator (band 0 and band b), the long sleeve (gate ON) on UP vs DOWN days and the
short sleeve (gate ON) on DOWN vs UP days, packages T and H. Net at 0.03%/side."""
import os, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rs_core as rc

data = rc.kit.load(); dl = rc.kit.daily(data); ctx = rc.Ctx(data, dl); X = rc.regime_x(data, dl)
days = rc.period_days(data, rc.A_PERIOD[0], rc.B_PERIOD[1])
rows = []
for pkg in ("T", "H"):
    L = rc.run_sleeve(ctx, "long", pkg, True, days); S = rc.run_sleeve(ctx, "short", pkg, True, days)
    for ind in rc.INDICATORS:
        for banded in (False, True):
            st = rc.regime_state(X[ind], rc.BANDS[ind] if banded else 0.0)
            r = dict(pkg=pkg, ind=ind, band=banded)
            for per, (a, b) in (("A", rc.A_PERIOD), ("B", rc.B_PERIOD)):
                for nm, tr, code in (("L_up", L, rc.UP), ("L_dn", L, rc.DOWN), ("S_dn", S, rc.DOWN), ("S_up", S, rc.UP)):
                    t = rc.sel(tr, a, b); t = t[st[t["di"].values] == code]
                    r[f"{per}_{nm}"] = round(float(t["net_0.0003"].sum())) if len(t) else 0
                    r[f"{per}_{nm}_n"] = len(t)
            rows.append(r)
g = pd.DataFrame(rows)
g["long_sorts_A"] = g["A_L_up"] / g["A_L_up_n"].clip(lower=1) > g["A_L_dn"] / g["A_L_dn_n"].clip(lower=1)
g["long_sorts_B"] = g["B_L_up"] / g["B_L_up_n"].clip(lower=1) > g["B_L_dn"] / g["B_L_dn_n"].clip(lower=1)
g["short_sorts_A"] = g["A_S_dn"] / g["A_S_dn_n"].clip(lower=1) > g["A_S_up"] / g["A_S_up_n"].clip(lower=1)
g["short_sorts_B"] = g["B_S_dn"] / g["B_S_dn_n"].clip(lower=1) > g["B_S_up"] / g["B_S_up_n"].clip(lower=1)
g.to_csv(os.path.join(rc.HERE, "posthoc_regime_sort.csv"), index=False)
pd.set_option("display.width", 260, "display.max_columns", 50)
cols = ["pkg", "ind", "band", "A_L_up", "A_L_dn", "B_L_up", "B_L_dn", "A_S_dn", "A_S_up", "B_S_dn", "B_S_up",
        "long_sorts_A", "long_sorts_B", "short_sorts_A", "short_sorts_B"]
print(g[cols].to_string(index=False))
print("\nper-trade sorting consistent in BOTH halves -- long:", int((g.long_sorts_A & g.long_sorts_B).sum()), "of", len(g),
      "| short:", int((g.short_sorts_A & g.short_sorts_B).sum()), "of", len(g))
print("trade counts (T, band 0):")
print(g[(g.pkg == "T") & (~g.band)][["ind"] + [c for c in g.columns if c.endswith("_n")]].to_string(index=False))
