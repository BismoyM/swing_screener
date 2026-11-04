"""
diagnostics_dev.py -- DEV-only diagnostics AFTER the pre-registered grid failed (not used for selection).
Why does the bounce lose? Measures the raw drift of the picked names from the entry open to the 15:15 close
(no stop, no target, gross, before costs) against a same-bar random control, and splits it by market
context, decision time and depth. Writes diagnostics_dev.out.
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ob_core as ob  # noqa: E402

kit = ob.kit
SQ = kit.close_slot("1515")


def drift_bps(data, d, s, e):
    o = float(data.O[d, e, s])
    c = np.asarray(data.C[d, e:SQ + 1, s], dtype=float)
    c = c[np.isfinite(c)]
    if not (np.isfinite(o) and o > 0 and len(c)):
        return np.nan
    return 1e4 * (c[-1] / o - 1)


def mfe_mae(data, d, s, e):
    o = float(data.O[d, e, s])
    h = np.asarray(data.H[d, e:SQ + 1, s], dtype=float)
    l = np.asarray(data.L[d, e:SQ + 1, s], dtype=float)
    return 1e4 * (np.nanmax(h) / o - 1), 1e4 * (np.nanmin(l) / o - 1)


def main():
    data = kit.load()
    rng = np.random.default_rng(7)
    rows = []
    for d in kit.days(data, "DEV"):
        f = ob.day_features(data, d)
        for trig in ("R25", "V2", "V3"):
            for X in (0.02, 0.03, 0.04):
                for cf in ("none", "green"):
                    k, picks = ob.decide(f, trig, X, cf)
                    if k is None:
                        continue
                    # random control: 2 liquid names tradable at the same bar
                    ok = (f["base"] & np.isfinite(f["C"][k]) & (f["H"][k] > f["L"][k])
                          & np.isfinite(np.asarray(data.O[d, k + 1], dtype=float)))
                    pool = np.where(ok)[0]
                    ctrl = rng.choice(pool, size=min(2, len(pool)), replace=False) if len(pool) else []
                    for s in picks:
                        mfe, mae = mfe_mae(data, d, s, k + 1)
                        rows.append(dict(date=data.dates[d], trig=trig, X=X, conf=cf, k=k, kind="pick",
                                         z=float(f["z"][k][s]), nret=float(f["nret"][k]),
                                         ret=float(f["ret"][k][s]), drift=drift_bps(data, d, s, k + 1),
                                         mfe=mfe, mae=mae, atr=float(f["atr"][k][s])))
                    for s in ctrl:
                        rows.append(dict(date=data.dates[d], trig=trig, X=X, conf=cf, k=k, kind="random",
                                         z=float(f["z"][k][s]), nret=float(f["nret"][k]),
                                         ret=float(f["ret"][k][s]), drift=drift_bps(data, d, s, k + 1),
                                         mfe=np.nan, mae=np.nan, atr=float(f["atr"][k][s])))
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(HERE, "diagnostics_dev_rows.csv.gz"), index=False)
    out = []
    pd.set_option("display.width", 200)

    def t(x):
        x = x.dropna()
        return round(x.mean() / (x.std(ddof=1) / np.sqrt(len(x))), 2) if len(x) > 2 else np.nan

    g = df.groupby(["trig", "X", "conf", "kind"])["drift"]
    tab = pd.DataFrame({"n": g.size(), "mean_bps": g.mean().round(1), "median_bps": g.median().round(1),
                        "up%": g.apply(lambda x: round(100 * (x > 0).mean(), 1)), "t": g.apply(t)}).unstack("kind")
    out.append("D1. Drift entry-open -> 15:15 close, gross bps (no stop/target, before ~14 bps costs):\n"
               "    picks vs. 2 random liquid names at the same decision bar\n" + tab.to_string())
    p = df[(df.kind == "pick") & (df.trig == "V2") & (df.X == 0.03) & (df.conf == "none")].copy()
    p["nifty_bucket"] = pd.cut(p["nret"], [-0.005, 0.0, 0.005, 1.0], labels=["-0.5..0%", "0..+0.5%", ">+0.5%"])
    p["time"] = np.where(p["k"] == ob.K0, "11:00 (window open)", "after 11:00")
    p["zb"] = pd.cut(p["z"], [-99, -4, -3, -2], labels=["z<=-4", "-4<z<=-3", "-3<z<=-2"])
    p["yr"] = np.where(p["date"] <= "2023-10-31", "DEV-y1", "DEV-y2")
    for col in ("nifty_bucket", "time", "zb", "yr"):
        gg = p.groupby(col, observed=True)["drift"]
        out.append(f"D2. V2_X3_none picks, drift by {col}:\n" + pd.DataFrame(
            {"n": gg.size(), "mean_bps": gg.mean().round(1), "up%": gg.apply(lambda x: round(100 * (x > 0).mean(), 1)),
             "t": gg.apply(t)}).to_string())
    q = df[df.kind == "pick"]
    out.append("D3. Excursions of all picks (bps from entry): median MFE %.0f, median MAE %.0f, median ATR %.0f bps; "
               "share reaching +1 ATR: %.1f%%, share hitting -3 ATR: %.1f%%" % (
                   q["mfe"].median(), q["mae"].median(), 1e4 * q["atr"].median(),
                   100 * (q["mfe"] >= 1e4 * q["atr"]).mean(), 100 * (q["mae"] <= -3e4 * q["atr"]).mean()))
    txt = "\n\n".join(out)
    open(os.path.join(HERE, "diagnostics_dev.out"), "w").write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
