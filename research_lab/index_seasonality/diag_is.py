"""
diag_is.py -- IN-SAMPLE ONLY (2021-01-01 .. 2023-12-31) descriptive scan of calendar
effects in NIFTY / BANKNIFTY futures. Used to design the rule grid; it never reads
OOS rows (hard slice below).

  HOME=/root/Bismoy_new/bismoy swing_screener/venv/bin/python3 research_lab/index_seasonality/diag_is.py
"""
import numpy as np
import pandas as pd

from seasonality_lib import IS, SYMS, build, load_raw

pd.set_option("display.width", 250)


def bucket(d, key, cols=("r_cc", "r_on", "r_id")):
    out = []
    for k, g in d.groupby(key):
        row = {"bucket": k, "n": len(g)}
        for c in cols:
            x = g[c].dropna()
            row[f"{c}_bp"] = x.mean() * 1e4
            row[f"{c}_t"] = x.mean() / x.std() * np.sqrt(len(x)) if len(x) > 2 and x.std() > 0 else np.nan
        row["hit%"] = (g["r_cc"] > 0).mean() * 100
        out.append(row)
    return pd.DataFrame(out).set_index("bucket").round(2)


def main():
    df = load_raw()
    for sym in SYMS:
        d = build(sym, df)
        d = d.loc[IS[0]:IS[1]].copy()                      # IS ONLY
        assert d.index.max() <= IS[1]
        d["year"] = d.index.year
        print(f"\n================ {sym}  IS {d.index.min().date()} -> {d.index.max().date()}  n={len(d)}")
        print("\n-- A. overnight vs intraday (all days, by year)")
        print(bucket(d.assign(all="all"), "all"))
        print(bucket(d, "year"))
        print("\n-- B. day of week (0=Mon)")
        print(bucket(d, "dow"))
        print("\n-- C. turn of month: pos_end (-1 = last day) / pos_start (+1 = first day)")
        tom = d["pos_end"].where(d["pos_end"] >= -6)
        tom = tom.fillna(d["pos_start"].where(d["pos_start"] <= 6))
        print(bucket(d.assign(tom=tom.fillna(99)), "tom"))
        print("\n-- D. holidays")
        lab = np.where(d.pre_hol, "pre_hol", np.where(d.post_hol, "post_hol", "other"))
        print(bucket(d.assign(h=lab), "h"))
        print("\n-- E. monthly expiry: to_exp (0 = expiry day) / from_exp (+1 = day after)")
        ex = d["to_exp"].where(d["to_exp"] >= -6)
        ex = ex.fillna(d["from_exp"].where(d["from_exp"] <= 5))
        print(bucket(d.assign(ex=ex.fillna(99)), "ex"))


if __name__ == "__main__":
    main()
