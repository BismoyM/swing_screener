"""
volspike_study.py -- event study of extreme daily volume spikes on NSE stocks.

Spike day = Volume >= THRESH x the average volume of the previous 20 sessions.
For each spike we record the spike-day candle (return, close location, gap) and
forward returns from the NEXT day's open (realistic entry) to the close N days later.
Baseline = the same forward-return stat over every stock-day, so the edge is
measured against the market drift, not zero.

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 backtest_volspike/volspike_study.py [--thresh 8]
"""
import os, glob, argparse
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(os.path.dirname(HERE), "ohlcv_cache")
HORIZONS = [1, 3, 5, 10, 20]
COST = 0.25          # % round trip (delivery STT + charges + slippage)
MIN_PRICE = 20.0
MIN_AVG_TURNOVER = 5e6   # Rs 50 lakh/day 20d avg turnover -> skip untradeable illiquids


def load():
    f = sorted(glob.glob(os.path.join(CACHE, "ohlcv_450d_1d_*.pkl")))[-1]
    return pd.read_pickle(f), os.path.basename(f)


def events_for(sym, df, thresh):
    df = df.dropna(subset=["Open", "Close", "Volume"])
    if len(df) < 60:
        return [], []
    o, h, l, c, v = (df[k].astype(float) for k in ("Open", "High", "Low", "Close", "Volume"))
    avg20 = v.shift(1).rolling(20, min_periods=20).mean()
    ratio = v / avg20
    turn = (c * v).shift(1).rolling(20, min_periods=20).mean()
    pc = c.shift(1)
    fwd = {n: (c.shift(-n) / o.shift(-1) - 1) * 100 for n in HORIZONS}  # buy next open
    rng = (h - l).replace(0, np.nan)
    base = pd.DataFrame({f"r{n}": fwd[n] for n in HORIZONS})
    base = base[(turn >= MIN_AVG_TURNOVER) & (c >= MIN_PRICE)]
    ev = []
    for i in np.where((ratio >= thresh) & (turn >= MIN_AVG_TURNOVER) & (c >= MIN_PRICE))[0]:
        d = df.index[i]
        row = dict(sym=sym, date=d.date(), ratio=round(ratio.iloc[i], 1),
                   day_ret=round((c.iloc[i] / pc.iloc[i] - 1) * 100, 2),
                   gap=round((o.iloc[i] / pc.iloc[i] - 1) * 100, 2),
                   clv=round((c.iloc[i] - l.iloc[i]) / rng.iloc[i], 2) if rng.iloc[i] == rng.iloc[i] else np.nan,
                   above_50d=bool(c.iloc[i] > c.iloc[max(0, i - 50):i].mean()))
        for n in HORIZONS:
            row[f"r{n}"] = fwd[n].iloc[i]
        ev.append(row)
    return ev, [base]


def summarize(t, label):
    out = {"group": label, "n": len(t)}
    for n in HORIZONS:
        s = t[f"r{n}"].dropna()
        out[f"avg{n}d"] = round(s.mean(), 2) if len(s) else np.nan
        out[f"win{n}d"] = round((s > 0).mean() * 100, 0) if len(s) else np.nan
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--thresh", type=float, default=8.0)
    a = ap.parse_args()
    data, fname = load()
    evs, bases = [], []
    for sym, df in data.items():
        e, b = events_for(sym, df, a.thresh)
        evs += e; bases += b
    t = pd.DataFrame(evs)
    base = pd.concat(bases)
    t.to_csv(os.path.join(HERE, f"spikes_{int(a.thresh)}x.csv"), index=False)
    print(f"source {fname}  stocks={len(data)}  threshold={a.thresh}x 20d avg  "
          f"events={len(t)}  (fwd returns = next-day open -> close N days later, before {COST}% cost)\n")

    rows = [summarize(base, "BASELINE all stock-days")]
    rows.append(summarize(t, f"ALL spikes >= {a.thresh}x"))
    rows.append(summarize(t[t.day_ret > 0], "spike day UP close"))
    rows.append(summarize(t[t.day_ret <= 0], "spike day DOWN close"))
    rows.append(summarize(t[(t.day_ret > 5) & (t.clv >= 0.7)], "UP>5% & close near high"))
    rows.append(summarize(t[(t.day_ret > 0) & (t.clv < 0.4)], "UP but closed weak (upper wick)"))
    rows.append(summarize(t[t.gap > 5], "gapped up >5%"))
    rows.append(summarize(t[(t.day_ret > 0) & t.above_50d], "UP & above 50d avg"))
    rows.append(summarize(t[t.ratio >= 20], "monster >= 20x"))
    print(pd.DataFrame(rows).to_string(index=False))

    print("\nevents per month:")
    print(t.groupby(pd.to_datetime(t.date).dt.to_period("M")).size().to_string())
    print("\nlargest 15 spikes:")
    print(t.sort_values("ratio", ascending=False).head(15)[["sym", "date", "ratio", "day_ret", "gap", "clv", "r5", "r20"]].round(1).to_string(index=False))


if __name__ == "__main__":
    main()
