"""
verify_timing/rederive.py -- INDEPENDENT re-derivation of the chosen config
(t1015_pc_all_k3_atr3_ratchet) straight from the raw UTC pickles, using explicit
IST bar-start labels instead of panel.npz slot arithmetic, plus timing variants.

Read-only on the research data. Writes only into this verify_timing/ folder.
"""
import os, sys, glob, json, warnings
from datetime import time as T, timedelta
import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
from intraday_paper_engine import calculate_intraday_charges  # noqa: E402

CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m"
NOTIONAL, SLIP = 66_000.0, 0.0003
IS_RANGE = ("2026-03-18", "2026-06-17")
OOS_RANGE = ("2026-06-18", "2026-09-17")
SESSION_LO, SESSION_HI = T(9, 15), T(15, 25)      # bar-start labels kept (same as the lab)


def load(path):
    df = pd.read_pickle(path)
    assert str(df.index.tz) == "UTC", (path, df.index.tz)
    df = df.copy()
    df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    t = df.index.time
    df = df[(t >= SESSION_LO) & (t <= SESSION_HI) & (df.index.minute % 5 == 0)]
    df = df[~df.index.duplicated(keep="last")]
    return df


def build():
    nifty = load(os.path.join(CACHE, "__NIFTY50__.pkl"))
    stocks = {}
    for f in sorted(glob.glob(os.path.join(CACHE, "*.pkl"))):
        s = os.path.basename(f)[:-4]
        if s == "__NIFTY50__":
            continue
        stocks[s] = load(f)
    cal = sorted(set(nifty.index.normalize()) | set().union(*[set(d.index.normalize()) for d in stocks.values()]))
    return nifty, stocks, cal


def day_groups(df):
    return {d: g for d, g in df.groupby(df.index.normalize())}


def official_close_proxy(g):
    """Pre-2026-08-03 NSE official close ~ VWAP of 15:00-15:30 trades; from 2026-08-03 the
    cache shows a closing auction (single print stamped 15:25), which is used as-is."""
    if g.index[0] >= pd.Timestamp("2026-08-03"):
        return float(g["Close"].iloc[-1])
    w = g[g.index.time >= T(15, 0)]
    if w.empty or w["Volume"].sum() <= 0:
        return float(g["Close"].iloc[-1])
    tp = (w["High"] + w["Low"] + w["Close"]) / 3
    return float((tp * w["Volume"]).sum() / w["Volume"].sum())


def features(nifty, stocks, cal, dec=T(10, 10), ent=T(10, 15), pc_mode="last",
             atr_mode="bars", uni_mode="calendar"):
    """Per (date, symbol) decision-time features. Only data with bar label <= dec on the
    decision day, and complete prior sessions, are touched -- except o_ent (entry price)."""
    ci = {d: i for i, d in enumerate(cal)}
    ng = day_groups(nifty)
    n_last = {d: float(g["Close"].iloc[-1]) for d, g in ng.items()}
    if pc_mode == "vwap30":       # index has no volume: TWAP of the last 30 min as the proxy
        n_last = {d: (float(g["Close"].iloc[-1]) if d >= pd.Timestamp("2026-08-03")
                      else float(g[g.index.time >= T(15, 0)]["Close"].mean())) for d, g in ng.items()}
    nrows = {}
    for d, g in ng.items():
        i = ci[d]
        if i == 0:
            continue
        prev = cal[i - 1]
        b = g[g.index.time == dec]
        if b.empty or prev not in n_last:
            continue
        nrows[d] = float(b["Close"].iloc[0]) / n_last[prev] - 1
    rows = []
    for s, df in stocks.items():
        g = day_groups(df)
        last = {d: (official_close_proxy(x) if pc_mode == "vwap30" else float(x["Close"].iloc[-1]))
                for d, x in g.items()}
        if pc_mode == "c1510":
            last = {d: float(x[x.index.time <= T(15, 10)]["Close"].iloc[-1]) for d, x in g.items()
                    if (x.index.time <= T(15, 10)).any()}
        to = {d: (x["Close"] * x["Volume"]).values for d, x in g.items()}
        rng = ((df["High"] - df["Low"]) / df["Close"])
        for d, x in g.items():
            i = ci[d]
            if i == 0 or d not in nrows:
                continue
            prev = cal[i - 1]
            if prev not in last:
                continue
            b = x[x.index.time == dec]
            e = x[x.index.time == ent]
            if b.empty or e.empty:
                continue
            # liquidity: prior 10 calendar sessions (lab: needs >= 3 calendar sessions)
            if uni_mode == "calendar":
                if i < 3:
                    continue
                win = [cal[k] for k in range(max(0, i - 10), i)]
            else:                       # live: stock's own last 10 sessions, >= 3 of them
                own = [dd for dd in g if dd < d][-10:]
                if len(own) < 3:
                    continue
                win = own
            vals = np.concatenate([to[w] for w in win if w in to]) if any(w in to for w in win) else np.array([])
            if vals.size == 0:
                continue
            med = float(np.nanmedian(vals))
            # ATR%: last 14 completed bars up to and including the decision bar
            cut = pd.Timestamp.combine(d.date(), dec)
            r = rng[rng.index <= cut]
            if atr_mode == "bars":
                r = r.tail(14)
                atr = float(r.mean()) if len(r) >= 10 else np.nan
            else:
                raise ValueError(atr_mode)
            rows.append(dict(date=d, sym=s, pc=last[prev], o0=float(x["Open"].iloc[0]),
                             c_dec=float(b["Close"].iloc[0]), h_dec=float(b["High"].iloc[0]),
                             l_dec=float(b["Low"].iloc[0]), o_ent=float(e["Open"].iloc[0]),
                             med_to=med, atr=atr, n_ret=nrows[d], first_bar=x.index[0]))
    return pd.DataFrame(rows)


def pick(feat, k=3):
    f = feat.copy()
    f["r_pc"] = f.c_dec / f.pc - 1
    f["gap"] = f.o0 / f.pc - 1
    f["rel"] = f.r_pc - f.n_ret
    ok = (f.pc > 100) & (f.med_to >= 50e5) & (f.gap.abs() < 0.20) & (f.r_pc < 0.18) \
         & (f.h_dec > f.l_dec) & (f.rel > 0) & f.rel.notna()
    f = f[ok].sort_values(["date", "rel", "sym"], ascending=[True, False, True])
    return f.groupby("date").head(k)


def simulate(picks, stocks, entry_lbl=T(10, 15), last_lbl=T(15, 10), stop_from_entry_bar=True,
             ratchet_next_bar=True, k_atr=3.0, ratchet=True, entry_px="open"):
    out = []
    cache = {}
    for r in picks.itertuples():
        if r.sym not in cache:
            cache[r.sym] = day_groups(stocks[r.sym])
        g = cache[r.sym][r.date]
        bars = g[(g.index.time >= entry_lbl) & (g.index.time <= last_lbl)]
        if bars.empty:
            continue
        b0 = bars.iloc[0]
        if bars.index[0].time() != entry_lbl:
            continue
        entry = float(b0["Open"]) if entry_px == "open" else float(b0["Close"])
        if entry_px == "close":         # filled at the close of the entry bar -> manage from next bar
            bars = bars.iloc[1:]
        shares = int(NOTIONAL // entry)
        if shares < 1 or not np.isfinite(r.atr) or r.atr <= 0:
            continue
        stop = max(entry * 0.95, entry * (1 - k_atr * r.atr))
        if stop >= entry:
            continue
        R = entry - stop
        init = stop
        ex, why, last_c = None, None, None
        it = list(bars.itertuples())
        if not stop_from_entry_bar and entry_px == "open":
            # first bar: only allow ratchet via close, not stop check (optimistic variant)
            pass
        for j, b in enumerate(it):
            check = stop_from_entry_bar or j > 0 or entry_px == "close"
            if not ratchet_next_bar and ratchet:          # look-ahead variant: ratchet same bar
                if b.Close >= entry + 1.6 * R:
                    stop = max(stop, entry + 0.8 * R)
                elif b.Close >= entry + R:
                    stop = max(stop, entry)
            if check and b.Low <= stop:
                ex, why = min(stop, b.Open), "stop"
                break
            last_c = b.Close
            if ratchet and ratchet_next_bar:
                if b.Close >= entry + 1.6 * R:
                    stop = max(stop, entry + 0.8 * R)
                elif b.Close >= entry + R:
                    stop = max(stop, entry)
        if ex is None:
            if last_c is None:
                continue
            ex, why = float(last_c), "eod"
        ef, xf = entry * (1 + SLIP), ex * (1 - SLIP)
        ch = calculate_intraday_charges(ef, xf, shares)["total"]
        out.append(dict(date=r.date.strftime("%Y-%m-%d"), sym=r.sym, entry=round(entry, 2), exit=round(ex, 2),
                        shares=shares, stop0=round(init, 2), reason=why, gross=shares * (ex - entry),
                        net=shares * (xf - ef) - ch, ret_gross_bps=1e4 * (ex / entry - 1)))
    return pd.DataFrame(out)


def metrics(tr):
    if len(tr) == 0:
        return dict(n=0)
    net = tr["net"].values
    pos, neg = net[net > 0].sum(), -net[net < 0].sum()
    return dict(n=len(tr), win=round(100 * (net > 0).mean(), 1), pf=round(pos / neg, 3) if neg else np.inf,
                net=round(net.sum()), gross=round(tr["gross"].sum()), bps=round(tr["ret_gross_bps"].mean(), 1),
                ex_top3=round(np.sort(net)[:-3].sum()))


def split(tr):
    d = tr["date"]
    return (tr[(d >= IS_RANGE[0]) & (d <= IS_RANGE[1])], tr[(d >= OOS_RANGE[0]) & (d <= OOS_RANGE[1])])


if __name__ == "__main__":
    nifty, stocks, cal = build()
    print("calendar", len(cal), cal[0].date(), cal[-1].date())
    feat = features(nifty, stocks, cal)
    feat.to_pickle(os.path.join(HERE, "feat_base.pkl"))
    picks = pick(feat)
    tr = simulate(picks, stocks)
    tr.to_csv(os.path.join(HERE, "rederived_trades.csv"), index=False)
    for nm, t in zip(("IS", "OOS"), split(tr)):
        print(nm, metrics(t))
    # trade-by-trade comparison with the lab output
    lab = pd.concat([pd.read_csv(os.path.join(LAB, f"trades_{s}_t1015_pc_all_k3_atr3_ratchet.csv")) for s in ("IS", "OOS")])
    m = lab.merge(tr, on=["date", "sym"], how="outer", suffixes=("_lab", "_re"), indicator=True)
    print(m["_merge"].value_counts().to_dict())
    both = m[m["_merge"] == "both"]
    print("entry diff max", (both.entry_lab - both.entry_re).abs().max(),
          "exit diff max", (both.exit_lab - both.exit_re).abs().max(),
          "stop0 diff max", (both.stop0_lab - both.stop0_re).abs().max(),
          "reason mismatches", int((both.reason_lab != both.reason_re).sum()))
    m.to_csv(os.path.join(HERE, "compare_lab_vs_rederived.csv"), index=False)
    print(m[m["_merge"] != "both"][["date", "sym", "_merge", "net_lab", "net_re"]].to_string())
