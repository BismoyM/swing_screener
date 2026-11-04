"""
vault_test.py -- FROZEN rule of the regime-switching family (agents/r2_regime_switch), selection.json pick
BR50_b0_T_gON. Self-contained: imports only kit; nothing here may be tuned.

FROZEN RULE
  Regime, known before the 09:15 open of day d (kit.daily closes of days < d only):
    liquid names = med_to[d] >= Rs50 lakh, pc[d] > Rs100, 50 finite daily closes on d-50..d-1 (need >= 50 names)
    x = share of liquid names whose close[d-1] > their own mean(close[d-50..d-1])  minus 0.5
    UP if x > 0 -> LONG sleeve;  DOWN if x < 0 -> SHORT sleeve;  x == 0 or undefined -> no trade.
  Common guards at the decision bar k: finite C[d,k], pc, O[d,0], RVOL; pc > 100; med_to >= 50e5;
    |O[d,0]/pc - 1| < 0.20; H[d,k] > L[d,k]. RVOL = cumv[d,k] / mean cumv[d',k] over the previous 10
    sessions with >= (k+1)/2 bars by slot k (>= 5 sessions, mean > 0). rel = C[d,k]/pc - 1 - (NC[d,k]/npc - 1).
  LONG (UP days): decision at the close of the 10:25 bar (slot 14), only if NIFTY is up since its prior close
    at that bar; day return < 18%; rel >= 4%; RVOL >= 3; top 2 by rel; buy at the 10:30 bar open.
  SHORT (DOWN days): decision at the close of the 10:10 bar (slot 11), only if NIFTY is down at that bar;
    day return > -18%; rel <= -3%; RVOL >= 3; top 1 by most negative rel; short at the 10:15 bar open.
  A pick whose entry bar is frozen (H == L) or lacks an entry price / ATR is skipped (no substitute).
  Size Rs1,98,000 / number of picks, not compounded. Stop 3 x ATR% (atr[d,k,s]) from entry, capped at 5%
    (long round(max(e(1-3a), 0.95e), 2); short round(min(e(1+3a), 1.05e), 2)); no target; exit at the 15:10
    bar close (15:15 square-off); fills and costs by kit.sim (net at 0.03%/side, net_2x at 0.06%/side).

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 vault_test.py \
      --panel <kit panel dir> --start YYYY-MM-DD [--end YYYY-MM-DD]
"""
import argparse
import os
import sys
import warnings

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
import kit  # noqa: E402

MIN_PRICE, MIN_TO, MAX_GAP, MAX_DAY_RET, MAX_STOP = 100.0, 50e5, 0.20, 0.18, 0.05
BR_LOOKBACK, BR_MIN_NAMES = 50, 50
RV_LOOKBACK, RV_MIN = 10, 5
KATR = 3.0
SLEEVE = {"long": dict(k=kit.close_slot("1030"), X=0.04, Y=3.0, top=2),
          "short": dict(k=kit.close_slot("1015"), X=0.03, Y=3.0, top=1)}
EXIT_SLOT = kit.close_slot("1515")


def breadth_state(data, dl):
    """+1 UP / -1 DOWN / 0 neutral (x == 0) / 9 undefined, per day, from days < d only."""
    C = np.asarray(dl.C, dtype=np.float64)
    st = np.full(data.D, 9, dtype=np.int8)
    xs = np.full(data.D, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for d in range(BR_LOOKBACK, data.D):
            w = C[d - BR_LOOKBACK:d]
            liq = (np.asarray(data.med_to[d]) >= MIN_TO) & (np.asarray(data.pc[d]) > MIN_PRICE) & np.isfinite(w).all(0)
            if liq.sum() >= BR_MIN_NAMES:
                x = float((C[d - 1, liq] > w[:, liq].mean(0)).mean()) - 0.5
                xs[d] = x
                st[d] = 1 if x > 0 else (-1 if x < 0 else 0)
    return st, xs


def rvol_slot(data, k):
    cv = np.asarray(data.cumv[:, k, :], dtype=np.float64)
    hist = np.where(np.asarray(data.nbar[:, k, :]) >= (k + 1) / 2.0, cv, np.nan)
    out = np.full((data.D, data.S), np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for i in range(1, data.D):
            blk = hist[max(0, i - RV_LOOKBACK):i]
            n, avg = (~np.isnan(blk)).sum(0), np.nanmean(blk, axis=0)
            ok = (n >= RV_MIN) & (avg > 0)
            out[i] = np.where(ok, cv[i] / np.where(ok, avg, 1.0), np.nan)
    return out


def picks(data, d, side, rv):
    p = SLEEVE[side]
    k = p["k"]
    npc, nck = float(data.npc[d]), float(data.NC[d, k])
    if not (np.isfinite(npc) and np.isfinite(nck) and npc > 0):
        return []
    n_ret = nck / npc - 1.0
    if (side == "long" and not n_ret > 0) or (side == "short" and not n_ret < 0):
        return []
    Ck, pc, O0 = (np.asarray(x, dtype=np.float64) for x in (data.C[d, k], data.pc[d], data.O[d, 0]))
    Hk, Lk, mto = (np.asarray(x, dtype=np.float64) for x in (data.H[d, k], data.L[d, k], data.med_to[d]))
    with np.errstate(all="ignore"):
        r = Ck / pc - 1.0
        rel = r - n_ret
        ok = (np.isfinite(Ck) & np.isfinite(pc) & np.isfinite(O0) & np.isfinite(rv[d]) & (pc > MIN_PRICE)
              & (mto >= MIN_TO) & (np.abs(O0 / pc - 1.0) < MAX_GAP) & (Hk > Lk) & (rv[d] >= p["Y"]))
        ok &= ((r < MAX_DAY_RET) & (rel >= p["X"])) if side == "long" else ((r > -MAX_DAY_RET) & (rel <= -p["X"]))
    idx = np.where(ok)[0]
    idx = idx[np.argsort(-rel[idx] if side == "long" else rel[idx], kind="stable")]
    return [(int(s), float(rel[s]), float(rv[d, s]), n_ret) for s in idx[: p["top"]]]


def one_trade(data, d, s, side, notional):
    k = SLEEVE[side]["k"]
    e = k + 1
    entry, a = float(data.O[d, e, s]), float(data.atr[d, k, s])
    if not (np.isfinite(entry) and entry > 0 and np.isfinite(a) and a > 0):
        return None
    h, l = float(data.H[d, e, s]), float(data.L[d, e, s])
    if np.isfinite(h) and np.isfinite(l) and not h > l:          # frozen entry bar: order would not fill
        return None
    if side == "long":
        stop = round(max(entry * (1 - KATR * a), entry * (1 - MAX_STOP)), 2)
        if stop >= entry:
            return None
    else:
        stop = round(min(entry * (1 + KATR * a), entry * (1 + MAX_STOP)), 2)
        if stop <= entry:
            return None
    t = kit.sim(data, d, s, side, e, stop=stop, target=None, notional=notional)
    if t:
        t.update(entry_slot=e, stop0=stop, atr_pct=round(a, 5))
    return t


def periods12(start, end):
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    out, a = [], s
    while a <= e:
        b = a + pd.DateOffset(years=1) - pd.Timedelta(days=1)
        out.append([a, min(b, e)])
        a = b + pd.Timedelta(days=1)
    if len(out) > 1 and (out[-1][1] - out[-1][0]).days < 31:
        out[-2][1] = out[-1][1]
        out.pop()
    return [(x.strftime("%Y-%m-%d"), y.strftime("%Y-%m-%d")) for x, y in out]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", default=None)
    args = ap.parse_args()
    data = kit.load(args.panel)
    end = args.end or data.dates[-1]
    dl = kit.daily(data)
    st, xs = breadth_state(data, dl)
    rv = {side: rvol_slot(data, SLEEVE[side]["k"]) for side in SLEEVE}
    days = [i for i, x in enumerate(data.dates) if args.start <= x <= end]
    rows = []
    for d in days:
        side = "long" if st[d] == 1 else ("short" if st[d] == -1 else None)
        if side is None:
            continue
        pk = picks(data, d, side, rv[side])
        for rank, (s, rel, rvv, nr) in enumerate(pk, 1):
            t = one_trade(data, d, s, side, kit.DEPLOY / len(pk))
            if t:
                t.update(rank=rank, n_picks=len(pk), rel=round(rel, 4), rvol=round(rvv, 2), n_ret=round(nr, 4),
                         breadth=round(xs[d] + 0.5, 4), regime="UP" if st[d] == 1 else "DOWN")
                rows.append(t)
    tr = pd.DataFrame(rows)
    pd.set_option("display.width", 220, "display.max_rows", 300)
    lab = {1: "UP", -1: "DOWN", 0: "NEUTRAL", 9: "UNDEF"}
    cnt = pd.Series([lab[int(st[d])] for d in days]).value_counts().to_dict()
    first_def = next((data.dates[d] for d in days if st[d] != 9), None)
    print(f"panel {args.panel}: {data.D} days {data.dates[0]}..{data.dates[-1]}, {data.S} symbols")
    print(f"FROZEN RULE BR50_b0_T_gON on {data.dates[days[0]]}..{data.dates[days[-1]]} ({len(days)} sessions); "
          f"regime days {cnt}; first day with a defined regime: {first_def}")
    if not len(tr):
        print("no trades")
        return
    s = kit.summary(tr)
    print("\nkit.summary (net at 0.03%/side; net_2x at 0.06%/side):")
    print(s)
    for side, reg in (("long", "UP"), ("short", "DOWN")):
        print(f"  {reg:4s} days, {side:5s}: {kit.summary(tr[tr['side'] == side])}")
    print("\nPER 12 MONTHS (anchored at --start; Rs2L fresh each period, Rs1.98L deployed per decision, not compounded)")
    yr = []
    for a, b in periods12(args.start, end):
        t = tr[(tr["date"] >= a) & (tr["date"] <= b)]
        ss = kit.summary(t)
        mpos = int((t.assign(m=t["date"].str[:7]).groupby("m")["net_0.0003"].sum() > 0).sum()) if len(t) else 0
        yr.append(dict(period=f"{a}..{b}", trades=ss["n"], win_pct=ss["win"], net=ss["net"], net_2x=ss.get("net_2x"),
                       months_traded=(t["date"].str[:7].nunique() if len(t) else 0), months_pos=mpos,
                       Rs2L_becomes=round(kit.CAPITAL + ss["net"])))
    print(pd.DataFrame(yr).to_string(index=False))
    print("\nMONTHLY (net after charges + 0.03%/side)")
    print(kit.monthly(tr).to_string())
    name = os.path.basename(os.path.normpath(args.panel))
    out = os.path.join(HERE, f"trades_{name}_{args.start}_{end}.csv")
    tr.to_csv(out, index=False)
    print(f"\ntrades -> {out}")


if __name__ == "__main__":
    main()
