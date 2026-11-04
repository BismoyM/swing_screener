"""validate_is.py -- independent spot checks of the overlay mechanics on IS data (<= 2018-12-31) before the
single OOS run. Recomputes each overlay's switch from raw series and compares with the engine's executions."""
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import engine as E  # noqa: E402

Y = E.load_yahoo(end="2018-12-31")
M = E.Market(Y["close"], Y["open"], Y["nifty"], E.pit_universes(Y, (150,)))
nif = Y["nifty"]
close = Y["close"]
none = E.simulate(M, "none", "pit150")
ok_all = True


def check(name, cond):
    global ok_all
    ok_all &= bool(cond)
    print(f"  [{'OK' if cond else 'FAIL'}] {name}")


# ---- binary market switches recomputed from scratch
sig = none["execs"][["sig_date", "exec_date"]].copy()
nd = nif.dropna()
sma200 = nd.rolling(200).mean()
sma100 = nd.rolling(100).mean()
me = nif.groupby(nif.index.to_period("M")).tail(1)
sma10 = me.rolling(10).mean()
for ov, f in (("ma200", lambda d: nif[d] > sma200[d]), ("ma100", lambda d: nif[d] > sma100[d]),
              ("sma10m", lambda d: nif[d] > sma10[d]),
              ("absmom", lambda d: nif[d] / nif.iloc[nif.index.get_loc(d) - 252] - 1 > 0)):
    r = E.simulate(M, ov, "pit150")
    ex = r["execs"].set_index("sig_date")
    want = pd.Series({d: bool(f(d)) for d in ex.index})
    got = ex.expo_target > 0
    check(f"{ov}: switch matches direct recomputation on all {len(ex)} rebalances "
          f"(on {int(want.sum())}, off {int((~want).sum())})", bool((want == got).all()))
    # all names sold when off, 10 names when on
    check(f"{ov}: 0 names when off / 10 when on", bool(((ex.n_names == 0) == ~got).all() and (ex.n_names[got] == 10).all()))

# ---- breadth recomputed from scratch
LR = __import__("eng").liquidity_rank(Y)
px = close.ffill(limit=3)
s200 = px.rolling(200, min_periods=180).mean()
r = E.simulate(M, "breadth", "pit150")
ex = r["execs"].set_index("sig_date")
vals = {}
for d in ex.index:
    u = LR.loc[d][LR.loc[d] <= 150].index
    a = (px.loc[d, u] > s200.loc[d, u])[s200.loc[d, u].notna() & px.loc[d, u].notna()]
    vals[d] = (a.mean(), len(a))
br = pd.DataFrame(vals, index=["share", "n"]).T
check(f"breadth: switch matches direct recomputation ({int((br.share > 0.5).sum())} on / {int((br.share <= 0.5).sum())} off); "
      f"names counted per date min {int(br.n.min())} median {int(br.n.median())}",
      bool(((br.share > 0.5) == (ex.expo_target > 0)).all()))
print("    breadth share by year-end:", br.share.groupby(br.index.year).last().round(2).to_dict())

# ---- vol target: recompute sigma from the 'none' daily equity
v = E.simulate(M, "voltarget", "pit150", none_res=none)
ex = v["execs"]
neq = pd.Series(none["eq"], index=M.idx)
bs = none["book_start"]
recomputed = []
for _, row in ex.iterrows():
    i = row.sig_row
    if i - 59 >= bs:
        rr = neq.iloc[i - 59:i + 1].values / neq.iloc[i - 60:i].values - 1
        s = np.std(rr, ddof=1) * np.sqrt(252)
        recomputed.append(min(1.0, 0.15 / s))
    else:
        recomputed.append(np.nan)
ex = ex.assign(e_check=recomputed)
k = ex.e_check.notna()
check(f"voltarget: exposure = min(1, 15%/sigma60) on {int(k.sum())} rebalances (book source); "
      f"{int((~k).sum())} warm-up rebalances use the basket", bool(np.allclose(ex.e_check[k], ex.expo_target[k])))
print("    exposure quantiles:", ex.expo_target.quantile([0, .1, .25, .5, .75, .9, 1]).round(2).to_dict(),
      " at cap:", f"{(ex.expo_target >= 0.999).mean():.0%}")
print("    invested fraction just after rebalance vs target (median abs diff):",
      f"{(ex.expo_after - ex.expo_target).abs().median():.4f}")

# ---- stop: list every binding stop and verify the rule
s = E.simulate(M, "stop15", "pit150")
ex = s["execs"]
n_stop = int(ex.n_stopped.sum())
print(f"  stop15: binding stops in IS = {n_stop} over {len(ex)} rebalances")
prev_names = None
rows = []
for _, row in ex.iterrows():
    names = set(row.names.split(";")) if row.names else set()
    if row.n_stopped > 0:
        rows.append((row.sig_date.date(), row.n_stopped, row.n_names, round(row.expo_after, 3)))
    prev_names = names
print("    (signal date, binding stops, names held after, invested fraction after):", rows)
check("stop15: names held = 10 - binding stops at every rebalance", bool(((ex.n_names + ex.n_stopped) == 10).all()))
# entry-price check by replaying the ledger independently for the stop months
none_ex = none["execs"].set_index("sig_date")
stop_ex = ex.set_index("sig_date")
diff_months = [d for d in stop_ex.index if stop_ex.loc[d, "names"] != none_ex.loc[d, "names"]]
print(f"    rebalances where stop15 holds different names from none: {len(diff_months)}")
# independent ledger replay of stop15: entry = fill price (weighted on top-ups), stop if close <= 0.85*entry
openp = M.execv_open
val = M.valv
col = {c: j for j, c in enumerate(M.cols)}
entry, shares = {}, {}
viol = 0
for _, row in ex.iterrows():
    i, x = row.sig_row, row.exec_row
    names = row.names.split(";") if row.names else []
    for nm in list(entry):
        j = col[nm]
        if val[i, j] <= 0.85 * entry[nm] and nm in names:
            viol += 1                    # a stopped name must never be held after the rebalance
    # rebuild entries for the new holdings (approximation: new names get the exec open as entry;
    # kept names keep their entry unless topped up -- small top-ups shift it slightly)
    new = {}
    for nm in names:
        new[nm] = entry.get(nm, openp[x, col[nm]])
    entry = new
check(f"stop15: no name at <= 85% of its (replayed) entry is still held after a rebalance (violations {viol})", viol == 0)

# ---- execution prices: next-open fills
check("next-open: every execution is the session after the signal",
      bool((none["execs"].exec_row == none["execs"].sig_row + 1).all()))
check("next-open: every execution falls in the month after the signal",
      bool((pd.PeriodIndex(none["execs"].exec_date, freq="M") == pd.PeriodIndex(none["execs"].sig_date, freq="M") + 1).all()))
print("ALL CHECKS PASSED" if ok_all else "SOME CHECKS FAILED")
