"""
independent_verify_timing.py -- skeptic re-implementation (timing / look-ahead lens) of the
LOCKED selective-strength rule, written WITHOUT sel_core and without the dense panel.

For every day d the decision is computed from a PREFIX of each symbol's raw bar stream cut
strictly before d 10:30:00 IST (bar-start label), so nothing at or after the 10:30 bar can
leak into the decision. The trade is then simulated from the raw bars of day d.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 \
      independent_verify_timing.py is|fresh

Read-only on all inputs; writes only *_verify_timing.* files in this folder.
"""
import os
import sys
import glob
import math

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
from intraday_paper_engine import calculate_intraday_charges  # noqa: E402

CACHE = os.path.join(REPO, "backtest_stockfi", "cache_5m")
YAHOO = os.path.join(REPO, "research_lab", "intraday_early_strength", "fresh_oos", "yahoo_5m.pkl")

RS, RVOL, K, ATRM = 0.04, 3.0, 2, 3.0
DEPLOY = 198_000.0
DEC_MIN = 10 * 60 + 25          # decision bar = 10:25 bar (its close = 10:30)
ENT_MIN = 10 * 60 + 30          # entry bar = 10:30 bar open
SQ_MIN = 15 * 60 + 10           # 15:10 bar close = 15:15 square-off
NS = pd.Timedelta(0)


def sess_filter(df):
    t = df.index.hour * 60 + df.index.minute
    ok = (t >= 555) & (t <= 925) & (df.index.minute % 5 == 0) & (df.index.second == 0)
    df = df[ok]
    return df[~df.index.duplicated(keep="last")].sort_index()


def load(kind):
    if kind == "is":
        out = {}
        for p in sorted(glob.glob(os.path.join(CACHE, "*.pkl"))):
            s = os.path.basename(p)[:-4]
            df = pd.read_pickle(p).copy()
            df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
            out["__NIFTY__" if s == "__NIFTY50__" else s] = df
        out = {k: v for k, v in out.items() if not (k.startswith("__") and k != "__NIFTY__")}
        return out, ("2026-03-18", "2026-09-17")
    raw = pd.read_pickle(YAHOO)
    return dict(raw), ("2026-09-19", "2026-11-02")


class Sym:
    """Raw bar arrays of one symbol restricted to NIFTY trading days <= end."""

    def __init__(self, df, dayset):
        df = sess_filter(df)
        dates = df.index.normalize()
        keep = dates.isin(dayset)
        df = df[keep]
        self.ts = df.index.values
        self.day = df.index.normalize().values
        self.mins = (df.index.hour * 60 + df.index.minute).values
        self.O = df["Open"].values.astype(float)
        self.H = df["High"].values.astype(float)
        self.L = df["Low"].values.astype(float)
        self.C = df["Close"].values.astype(float)
        self.V = df["Volume"].values.astype(float)
        self.rng = (self.H - self.L) / self.C


def decide_features(sy, days, d_i, cutoff):
    """All features for day days[d_i] from bars with ts < cutoff ONLY."""
    n = int(np.searchsorted(sy.ts, cutoff, side="left"))    # prefix length
    if n == 0:
        return None
    ts, day, mins = sy.ts[:n], sy.day[:n], sy.mins[:n]
    O, H, L, C, V, rng = sy.O[:n], sy.H[:n], sy.L[:n], sy.C[:n], sy.V[:n], sy.rng[:n]
    assert ts[-1] < cutoff
    today = days[d_i]
    prev = days[d_i - 1] if d_i >= 1 else None
    # today's bars (all < 10:30)
    tmask = day == today
    if not tmask.any():
        return None
    t_mins = mins[tmask]
    if t_mins[0] != 555:                       # need the 09:15 bar (gap guard uses its open)
        return None
    if t_mins[-1] != DEC_MIN:                  # decision bar must exist
        return None
    O0 = O[tmask][0]
    Ck, Hk, Lk = C[tmask][-1], H[tmask][-1], L[tmask][-1]
    cumv = V[tmask].sum()
    # prior close: last bar of the previous NIFTY session for THIS symbol
    if prev is None:
        return None
    pmask = day == prev
    if not pmask.any():
        return None
    pc = C[pmask][-1]
    # median 5-min turnover over the previous 10 NIFTY sessions (>= 3 sessions exist)
    lo = max(0, d_i - 10)
    if d_i - lo < 3:
        return None
    win_days = days[lo:d_i]
    wmask = np.isin(day, win_days)
    to = C[wmask] * V[wmask]
    med_to = np.median(to) if len(to) else np.nan
    # RVOL: same-window (09:15..10:25 bars) cumulative volume over previous 10 NIFTY sessions,
    # sessions with >= 8 of the 15 bars, need >= 5 sessions
    hist = []
    for dd in win_days:
        m = (day == dd) & (mins <= DEC_MIN)
        if m.sum() >= 8:
            hist.append(V[m].sum())
    if len(hist) < 5 or np.mean(hist) <= 0:
        return None
    rvol = cumv / np.mean(hist)
    # ATR% = mean (H-L)/C of the last 14 existing bars (continuous across sessions)
    rv = rng[np.isfinite(rng)]
    if len(rv) < 14:
        return None
    atr = rv[-14:].mean()
    return dict(O0=O0, Ck=Ck, Hk=Hk, Lk=Lk, pc=pc, med_to=med_to, rvol=rvol, atr=atr, n_prefix=n)


def simulate(sy, today, entry_cut, stop_frac_atr, notional):
    m = (sy.day == today) & (sy.mins >= ENT_MIN) & (sy.mins <= SQ_MIN)
    idx = np.where(m)[0]
    if len(idx) == 0 or sy.mins[idx[0]] != ENT_MIN:
        return None                                   # no 10:30 bar -> no fill (as reference)
    entry = sy.O[idx[0]]
    shares = int(notional // entry)
    if shares < 1:
        return None
    stop = round(max(entry * (1 - ATRM * stop_frac_atr), entry * 0.95), 2)
    if stop >= entry:
        return None
    exit_px, reason, last_c = None, None, None
    for i in idx:
        if not np.isfinite(sy.C[i]):
            continue
        if sy.L[i] <= stop:
            exit_px, reason = min(stop, sy.O[i]), "stop"
            break
        last_c = sy.C[i]
    if exit_px is None:
        exit_px, reason = last_c, "eod"
    return entry, exit_px, shares, stop, reason


def main(kind):
    data, (w0, w1) = load(kind)
    nifty = sess_filter(data.pop("__NIFTY__"))
    ndays = sorted(set(nifty.index.normalize()))
    ndays = np.array([d for d in ndays if d <= pd.Timestamp(w1)], dtype="datetime64[ns]")
    dayset = pd.DatetimeIndex(ndays)
    nmin = nifty.index.hour * 60 + nifty.index.minute
    nd = nifty.index.normalize()
    syms = {s: Sym(df, dayset) for s, df in data.items() if len(df)}
    rows, audit = [], []
    for d_i, today in enumerate(ndays):
        tday = pd.Timestamp(today)
        if not (pd.Timestamp(w0) <= tday <= pd.Timestamp(w1)) or d_i == 0:
            continue
        cutoff = np.datetime64(tday + pd.Timedelta(minutes=ENT_MIN))       # strictly before 10:30 bar
        prevday = pd.Timestamp(ndays[d_i - 1])
        nprev = nifty[(nd == prevday)]
        ntoday = nifty[(nd == tday) & (nmin == DEC_MIN)]
        if len(nprev) == 0 or len(ntoday) == 0:
            continue
        assert ntoday.index[-1] < tday + pd.Timedelta(minutes=ENT_MIN)
        n_ret = ntoday["Close"].iloc[-1] / nprev["Close"].iloc[-1] - 1
        if not n_ret > 0:
            continue
        cands = []
        for s, sy in syms.items():
            f = decide_features(sy, ndays, d_i, cutoff)
            if f is None:
                continue
            r_pc = f["Ck"] / f["pc"] - 1
            gap = f["O0"] / f["pc"] - 1
            rel = r_pc - n_ret
            if (f["pc"] > 100 and f["med_to"] >= 50e5 and abs(gap) < 0.20 and r_pc < 0.18
                    and f["Hk"] > f["Lk"] and rel >= RS and f["rvol"] >= RVOL):
                cands.append((rel, s, f))
        cands.sort(key=lambda x: -x[0])
        picks = cands[:K]
        for rel, s, f in picks:
            sim = simulate(syms[s], today, cutoff, f["atr"], DEPLOY / len(picks))
            if sim is None:
                continue
            entry, ex, sh, stop, reason = sim
            row = dict(date=str(tday.date()), sym=s, entry=round(entry, 2), exit=round(ex, 2), shares=sh,
                       stop0=stop, reason=reason, rel=round(rel, 4), rvol=round(f["rvol"], 2),
                       atr=round(f["atr"], 5), n_ret=round(n_ret, 5), gross=sh * (ex - entry))
            for sl in (0.0, 0.0003, 0.0006):
                ef, xf = entry * (1 + sl), ex * (1 - sl)
                ch = calculate_intraday_charges(ef, xf, sh)["total"]
                row[f"net_{sl}"] = sh * (xf - ef) - ch
            rows.append(row)
    tr = pd.DataFrame(rows)
    out = os.path.join(HERE, f"trades_{kind.upper()}_independent_verify_timing.csv")
    tr.to_csv(out, index=False)
    net = tr["net_0.0003"]
    pf = net[net > 0].sum() / -net[net < 0].sum()
    print(f"{kind}: n={len(tr)} days={tr.date.nunique()} gross={tr.gross.sum():.0f} net0={tr['net_0.0'].sum():.0f} "
          f"net@0.03={net.sum():.0f} net@0.06={tr['net_0.0006'].sum():.0f} PF={pf:.3f} "
          f"ex-top3={np.sort(net.values)[:-3].sum():.0f}")
    ref = pd.read_csv(os.path.join(HERE, f"trades_{'IS' if kind == 'is' else 'FRESH'}_t1030_rs4_rv3_k2_atr3_up.csv"))
    a = tr.set_index(["date", "sym"])
    b = ref.set_index(["date", "sym"])
    common = a.index.intersection(b.index)
    j = a.loc[common].join(b.loc[common], rsuffix="_ref")
    same = (np.isclose(j.entry, j.entry_ref, atol=0.011) & np.isclose(j.exit, j.exit_ref, atol=0.011)
            & (j.reason == j.reason_ref) & (j.shares == j.shares_ref))
    print(f"  vs researcher trades: mine {len(a)} ref {len(b)} common {len(common)} identical fills {int(same.sum())}")
    print("  only mine:", list(a.index.difference(b.index)))
    print("  only ref :", list(b.index.difference(a.index)))
    if (~same).any():
        print(j.loc[~same, ["entry", "entry_ref", "exit", "exit_ref", "reason", "reason_ref", "shares", "shares_ref"]])
    print(f"  net diff on common: {(j['net_0.0003'] - j['net_0.0003_ref']).sum():.1f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "fresh")
