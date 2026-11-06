"""opt_trend_debit engine. ai_assisted: true"""
import sys, itertools, random
import numpy as np, pandas as pd
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit")
import optkit as ok

SYMS = ["NIFTY", "BANKNIFTY"]
GRID = [dict(exp=e, w=w, pt=p, stop=s) for e, w, p, s in
        itertools.product(["W", "M"], [1, 2, 3], [0.5, 0.8], [0.4, None])]
def cid(c): return f"{c['exp']}|w{c['w']}|pt{c['pt']}|s{c['stop']}"
def neighbours(c):
    out = []
    for k, vals in (("exp", ["W", "M"]), ("w", [1, 2, 3]), ("pt", [0.5, 0.8]), ("stop", [0.4, None])):
        for v in vals:
            if v != c[k] and (k != "w" or abs(v - c[k]) == 1):
                d = dict(c); d[k] = v; out.append(d)
    return out

def signals(f):
    f = f.sort_values("date").reset_index(drop=True)
    s = f["spot_adj"].astype(float)
    d20, d50 = s.rolling(20).mean(), s.rolling(50).mean()
    m10 = s / s.shift(10) - 1
    sig = np.where((s > d20) & (d20 > d50) & (m10 > 0), 1, np.where((s < d20) & (d20 < d50) & (m10 < 0), -1, 0))
    return dict(zip(f["date"], sig))

def expiries_on(ch, d):
    return sorted(e for (dd, e) in ch.idx_de if dd == d)

def build_cand(ch, d, direction, c):
    if c["exp"] == "W":
        es = [e for e in expiries_on(ch, d) if ok.n_sessions(d, e) >= 5]
    else:
        es = [e for e in ch.monthly if e > d and ok.n_sessions(d, e) >= 10]
    if not es: return None
    e = es[0]
    day = ch.day(d, e)
    o = 0 if direction > 0 else 1
    r = ok.tradable_rows(day, "index")
    r = r[r["o"].values == o]
    if r.empty: return None
    fwd = float(np.nanmedian(day["fwd"].values))
    Ks = np.sort(r["K"].values.astype(float))
    kl = Ks[np.argmin(np.abs(Ks - fwd))]
    beyond = Ks[Ks > kl] if direction > 0 else Ks[Ks < kl][::-1]
    if len(beyond) < c["w"]: return None
    ks = beyond[c["w"] - 1]
    ot = "CE" if o == 0 else "PE"
    return dict(entry_date=d, legs=[(e, float(kl), ot, +1), (e, float(ks), ot, -1)], priority=0,
                tag=ch.symbol, meta=dict(direction=int(direction)))

def rules(c, slip=1.0):
    return dict(pt=c["pt"], stop_mult=c["stop"], time_exit=1, slip_mult=slip)

_cache = {}
def chain(sym):
    if sym not in _cache:
        _cache[sym] = (ok.Chain(sym), signals(ok.load_features(sym)))
    return _cache[sym]

def sims_for(c, start, end, slip=1.0):
    out = []
    for sym in SYMS:
        ch, sig = chain(sym)
        cands = [x for d in ch.dates if start <= d <= end and sig.get(d, 0) != 0
                 for x in [build_cand(ch, d, sig[d], c)] if x]
        out += ok.simulate(ch, cands, rules(c, slip))
    return out

def run_alloc(sims, start, end):
    return ok.allocate(sims, start=start, end=end, capital=2e5, margin_cap=1.8e5, max_loss_cap=6000,
                       sizing="max_loss", one_per_underlying=True)

def stats(tr, daily, start, end):
    yrs = (pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25
    n = len(tr)
    if n == 0: return dict(trades=0, net=0, pct_yr=0, pf=0, win=0, max_dd=0, worst_month=0)
    net = tr["net"].astype(float)
    gw, gl = net[net > 0].sum(), -net[net < 0].sum()
    eq = daily.set_index("date")["equity"].astype(float)
    dd = (eq - eq.cummax()).min()
    tr2 = tr.assign(m=tr["exit_date"].str[:7])
    wm = tr2.groupby("m")["net"].sum().min()
    return dict(trades=n, net=round(net.sum()), pct_yr=round(net.sum() / 2e5 / yrs * 100, 2),
                pf=round(gw / gl, 2) if gl > 0 else 99, win=round((net > 0).mean() * 100, 1),
                max_dd=round(dd), worst_month=round(wm), avg_win=round(net[net > 0].mean() if gw else 0),
                avg_loss=round(net[net < 0].mean() if gl else 0))
