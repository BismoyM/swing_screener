"""
backtest_3y.py -- the LIVE selective-strength rules (locked config t1030_rs4_rv3_k2_atr3_up) over 4 years of
Angel 5-minute data, month by month, plus what Rs2L would have become each year.

Uses the research engine (intraday2_selective_strength/sel_core.py), which live_replay.py showed the live
intraday_v2 code reproduces trade for trade. Entry at the 10:30 bar open, Rs1.98L split over the day's picks,
stop on every bar's low from the entry bar, exit at the 15:10 bar close (15:15 square-off), engine charges +
0.03%/side slippage (net) and 0.06%/side (net_2x).

Data: cache_5m/<SYM>__A.pkl (2023-10..2026-11) + __B.pkl (2022-10..2023-09), from fetch_hist.py.
Caveats: universe = TODAY's NIFTY 500 list (survivorship: names that dropped out are missing); prices are
split-adjusted, so the Rs100 floor applies to adjusted prices.

  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 backtest_3y.py [--build]
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "intraday2_selective_strength"))
import sel_core as sc                                          # noqa: E402

PANEL = os.path.join(HERE, "panel_4y.npz")
LOCKED = {"mode": "fixed", "t": "1030", "rs": 0.04, "rvol": 3, "k": 2, "atr": 3, "mkt": "up",
          "tgt": None, "size": "split"}
FIRST_DAY = "2022-11-01"            # October 2022 is lookback only
CAPITAL = 200_000.0


def load_frames(segments="AB"):
    frames = {}
    for p in glob.glob(os.path.join(HERE, "cache_5m", "*__A.pkl")):
        sym = os.path.basename(p)[:-len("__A.pkl")]
        parts = [pd.read_pickle(p)]
        b = p[:-len("__A.pkl")] + "__B.pkl"
        if "B" in segments and os.path.exists(b):
            parts.insert(0, pd.read_pickle(b))
        df = pd.concat([x for x in parts if len(x)]) if any(len(x) for x in parts) else parts[0]
        if len(df):
            frames[sym] = df[~df.index.duplicated(keep="last")].sort_index()
    nifty = frames.pop("__NIFTY__")
    return frames, nifty


def build(panel=PANEL, segments="AB"):
    frames, nifty = load_frames(segments)
    print(f"frames: {len(frames)} symbols; NIFTY {nifty.index.min()} .. {nifty.index.max()}")
    p = sc.build_panel(frames, nifty)
    sc.save_panel(p, panel)
    print(f"panel: {len(p['dates'])} days {p['dates'][0]}..{p['dates'][-1]}, {len(p['syms'])} symbols -> {panel}")


def monthly(tr, slip=0.0003):
    col, col2 = f"net_{slip}", f"net_{round(2 * slip, 6)}"
    t = tr.assign(month=tr["date"].str[:7], win=tr[col] > 0,
                  charges=tr["gross"] - tr[col] if col in tr else np.nan)
    g = t.groupby("month")
    out = pd.DataFrame({"days": g["date"].nunique(), "trades": g.size(), "wins": g["win"].sum(),
                        "win%": (100 * g["win"].mean()).round(1), "gross": g["gross"].sum().round(0),
                        "costs": g["charges"].sum().round(0), "net": g[col].sum().round(0),
                        "net@0.06%": g[col2].sum().round(0)})
    out["cum_net"] = out["net"].cumsum()
    return out


def yearly(tr, slip=0.0003, how="calendar"):
    col = f"net_{slip}"
    if how == "calendar":
        key = tr["date"].str[:4]
    else:                                   # 12-month periods ending October (the "last 3 years")
        d = pd.to_datetime(tr["date"])
        key = np.where(d.dt.month >= 11, d.dt.year + 1, d.dt.year).astype(str)
        key = pd.Series(["Nov%d-Oct%d" % (int(k) - 1, int(k)) for k in key], index=tr.index)
    t = tr.assign(y=key, win=tr[col] > 0)
    g = t.groupby("y")
    out = pd.DataFrame({"trades": g.size(), "win%": (100 * g["win"].mean()).round(1),
                        "net": g[col].sum().round(0)})
    out["months+"] = t.assign(m=t["date"].str[:7]).groupby(["y", "m"])[col].sum().gt(0).groupby(level=0).sum()
    out["months"] = t.assign(m=t["date"].str[:7]).groupby("y")["m"].nunique()
    out["end_of_year_on_2L"] = (CAPITAL + out["net"]).round(0)
    out["return%"] = (100 * out["net"] / CAPITAL).round(1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--first", default=FIRST_DAY, help="first trading day reported (earlier days = lookback)")
    ap.add_argument("--panel", default=PANEL)
    ap.add_argument("--segments", default="AB", help="AB = 4 years; A = 2023-10 onwards only")
    a = ap.parse_args()
    if a.build or not os.path.exists(a.panel):
        build(a.panel, a.segments)
    data = sc.Data(sc.load_panel(a.panel))
    days = [i for i, d in enumerate(data.dates) if d >= a.first]
    tr = sc.run(data, LOCKED, days)
    tr.to_csv(os.path.join(HERE, f"trades_locked_from_{a.first}.csv"), index=False)
    pd.set_option("display.width", 200)
    print(f"LOCKED config {sc.cfg_name(LOCKED)}: {data.dates[days[0]]}..{data.dates[days[-1]]}, "
          f"{len(days)} sessions, {data.S} symbols")
    print(json.dumps(sc.metrics(tr), default=float))
    print("\nMONTHLY (net = after charges + 0.03%/side slippage)")
    print(monthly(tr).to_string())
    print("\nCALENDAR YEARS on Rs2L (fixed Rs1.98L per day, not compounded)")
    print(yearly(tr).to_string())
    print("\nLAST 3 YEARS (12 months to October)")
    print(yearly(tr, how="oct").to_string())


if __name__ == "__main__":
    main()
