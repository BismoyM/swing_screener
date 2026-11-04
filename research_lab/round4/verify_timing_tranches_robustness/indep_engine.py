"""
indep_engine.py -- verifier's INDEPENDENT re-implementation of the live monthly momentum rule written from
momentum_lab/momentum_paper.py (pick_targets / cmd_rebalance), NOT from tt_lib.simulate. Shares only the
round-3 cleaned Yahoo panel as input (momlib.load_yahoo). Momentum is the literal live window product.
Execution: rank at close of the ranking day, trade at next session's open (else its close, else last close).
Fractional shares (as the study). Used to cross-check a handful of schedules.

  PYTHONDONTWRITEBYTECODE=1 HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 indep_engine.py
"""
import os
import sys

sys.dont_write_bytecode = True
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "round3", "momentum_long_history")))
import momlib as ml  # noqa: E402   (data loading only)

CA_RATIOS = (0.5, 1 / 3, 2 / 3, 0.25, 0.4, 0.6, 0.2, 0.1)


def live_targets(px_np, cols, loc, nifty_ok, univ_row):
    """momentum_paper.pick_targets on rows [loc-252, loc] of the ffilled closes."""
    if not nifty_ok:
        return []
    w = px_np[loc - 252:loc + 1]                       # 253 rows
    rets = w[1:] / w[:-1] - 1                          # NaN where either side missing
    with np.errstate(invalid="ignore"):
        big = np.abs(rets) > 0.25
        snap = np.zeros_like(big)
        for f in CA_RATIOS:
            snap |= big & (np.abs((1 + rets) / f - 1) <= 0.03)
    clean = np.where(snap, 0.0, rets)
    clean = np.where(np.isnan(clean), 0.0, clean)
    mom = np.prod(1 + clean, axis=0) - 1
    elig = (np.mean(~np.isnan(w), axis=0) >= 0.95) & ~np.isnan(px_np[loc]) & univ_row
    cand = np.flatnonzero(elig)
    if len(cand) < 10:
        return []
    # pandas nlargest keeps first occurrence on ties; use a stable sort on -mom
    order = cand[np.argsort(-mom[cand], kind="stable")][:10]
    return list(order)


def run(close, opn, nifty, univ, rank_rows, cost):
    idx = close.index
    px = close.ffill(limit=3).values
    val = close.ffill().values
    o = opn.reindex(index=idx, columns=close.columns).values
    c = close.values
    exe = np.where(np.isnan(o), c, o)
    exe = np.where(np.isnan(exe), val, exe)
    n = nifty.reindex(idx).ffill(limit=3)
    ma = n.dropna().rolling(200).mean().reindex(idx)
    regime = ((n > ma) & n.notna() & ma.notna()).values
    N = len(idx)
    cash, sh = 1.0, {}
    eq = np.full(N, np.nan)
    rows = [r for r in rank_rows if r >= 252 and r + 1 < N]
    eq[:rows[0] + 1] = 1.0
    for j, loc in enumerate(rows):
        x = loc + 1
        p = exe[x]
        tg = live_targets(px, close.columns, loc, regime[loc], univ[loc])
        for s in list(sh):
            if s not in tg:
                v = sh.pop(s) * p[s]
                cash += v - v * cost
        equity = cash + sum(q * p[s] for s, q in sh.items())
        if tg:
            slot = equity / 10
            buys = []
            for s in tg:
                have = sh.get(s, 0.0) * p[s]
                d = slot - have
                if s in sh and abs(d) <= 0.05 * slot:
                    continue
                if d < 0:
                    cash += -d - (-d) * cost
                    sh[s] -= -d / p[s]
                else:
                    buys.append((s, d))
            need = sum(v * (1 + cost) for _, v in buys)
            scale = min(1.0, cash / need) if need > 0 else 1.0
            for s, v in buys:
                amt = v * scale / (1 + cost)
                cash -= amt * (1 + cost)
                sh[s] = sh.get(s, 0.0) + amt / p[s]
        end = rows[j + 1] + 1 if j + 1 < len(rows) else N
        for t in range(x, end):
            eq[t] = cash + sum(q * val[t, s] for s, q in sh.items())
    return pd.Series(eq, index=idx)


def sched_rows(idx, o):
    s = pd.Series(np.arange(len(idx)), index=idx)
    out = []
    for _, g in s.groupby(idx.to_period("M")):
        a = g.values
        out.append(a[-1] if o == "L" else a[min(int(o), len(a)) - 1])
    return out


if __name__ == "__main__":
    import pickle
    Y = ml.load_yahoo(clean=True)
    close, opn, vol = Y["close"], Y["open"], Y["volume"]
    tv = (close * vol).where(vol > 0)
    liq = tv.rolling(126, min_periods=100).mean().rank(axis=1, ascending=False)
    idx = close.index
    t0 = idx.get_loc(idx[idx.to_period("M") == pd.Period("2010-02", "M")][-1])
    t1 = idx.get_loc(idx[idx.to_period("M") == pd.Period("2026-10", "M")][-1])
    R = pickle.load(open(os.path.join(HERE, "rerun.pkl"), "rb"))["RUNS"]
    out = []
    for k in (150, 100):
        univ = (liq <= k).fillna(False).values
        for o in (["L", 5, 11, 16, 1, 10, 21] if k == 150 else ["L", 11]):
            for cost in ((0.002, 0.004) if k == 150 and o in ("L", 11) else (0.002,)):
                e = run(close, opn, Y["nifty"], univ, sched_rows(idx, o), cost)
                e = e.iloc[t0:t1 + 1] / e.iloc[t0]
                ref = R[(f"pit_top{k}", True, cost, str(o))]["e"]
                yrs = (e.index[-1] - e.index[0]).days / 365.25
                cg = e.iloc[-1] ** (1 / yrs) - 1
                cr = ref.iloc[-1] ** (1 / yrs) - 1
                dd = float((e / e.cummax() - 1).min())
                ddr = float((ref / ref.cummax() - 1).min())
                mx = float((e / ref - 1).abs().max())
                line = (f"pit_top{k} sched {o:>2} cost {cost:.4f}: indep CAGR {cg:.4%} vs tt_lib {cr:.4%} | "
                        f"maxDD {dd:.3%} vs {ddr:.3%} | max |equity ratio-1| {mx:.2e}")
                print(line, flush=True)
                out.append(line)
    open(os.path.join(HERE, "indep_engine.out"), "w").write("\n".join(out) + "\n")
