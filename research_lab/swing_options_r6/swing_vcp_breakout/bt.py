import itertools, json, sys, numpy as np, pandas as pd
d = pd.read_pickle("panel.pkl")
IDX = {"NIFTY","BANKNIFTY","FINNIFTY","MIDCPNIFTY","NIFTYNXT50"}
cols = [c for c in d["C"].columns if c not in IDX]
C, O, H, L, V = (d[k][cols] for k in "COHLV"); N = d["N"]
dates = C.index; D, S = C.shape
CAP, SLOTS, NOT = 200000.0, 5, 40000.0
regime = (N > N.rolling(200).mean()).values
rs = (C / C.shift(126)).sub(N / N.shift(126), axis=0) > 0
trend = C > C.rolling(50).mean()
volr = V / V.shift(1).rolling(50, min_periods=40).mean()
dma10 = C.rolling(10).mean().values
tr = pd.concat([H - L, (H - C.shift()).abs(), (L - C.shift()).abs()]).groupby(level=0).max().reindex(dates)
atr = tr.rolling(14).mean().values
Cv, Ov = C.values, O.values

def signals(B, P, Vm):
    hh = H.shift(1).rolling(B).max(); ll = L.shift(1).rolling(B).min()
    W = (hh - ll) / C.shift(1)
    pr = W.rolling(251, min_periods=200).rank(pct=True)   # includes current value in 251 window
    sig = (C > hh) & (pr <= P / 100) & (volr >= Vm) & rs & trend & pd.DataFrame(np.repeat(regime[:, None], S, 1), index=dates, columns=cols)
    return sig.values, volr.values

def sim(sig, score, exit_rule, cost=0.002, rand=None, rng=None):
    pos = {}; trades = []; eq = np.zeros(D); realized = 0.0; opens = []
    for t in range(D - 1):
        # exits decided at close t -> fill open t+1
        for s in list(pos):
            e = pos[s]; c = Cv[t, s]
            if np.isnan(c): continue
            e["hi"] = max(e["hi"], c); held = t - e["t0"] + 1
            if exit_rule == "dma10": x = c < dma10[t, s]
            else: x = c < e["hi"] - (2 if exit_rule == "atr2" else 3) * e["atr"]
            if x or held >= 20:
                px = Ov[t + 1, s]
                if np.isnan(px): px = c
                sh = NOT / e["px"]; pnl = sh * (px - e["px"]) - cost * NOT - cost * sh * px
                realized += pnl; trades.append((dates[e["t0"]], dates[t + 1], cols[s], pnl)); del pos[s]
        free = SLOTS - len(pos)
        if free > 0:
            if rand is None:
                cand = [s for s in np.where(sig[t])[0] if s not in pos and not np.isnan(Ov[t + 1, s])]
                cand = sorted(cand, key=lambda s: -score[t, s])[:free]
            else:
                k = rand.get(t, 0)
                elig = [s for s in np.where(~np.isnan(Cv[t]) & ~np.isnan(Ov[t + 1]) & ~np.isnan(atr[t]))[0] if s not in pos]
                cand = list(rng.choice(elig, min(k, len(elig), free), replace=False)) if k and regime[t] else []
            for s in cand:
                pos[s] = dict(t0=t + 1, px=Ov[t + 1, s], hi=Ov[t + 1, s], atr=atr[t, s]); opens.append(t)
        mtm = sum(NOT / e["px"] * (Cv[t + 1, s] - e["px"]) for s, e in pos.items() if not np.isnan(Cv[t + 1, s]))
        eq[t + 1] = realized + mtm
    tr_ = pd.DataFrame(trades, columns=["entry", "exit", "sym", "pnl"])
    return tr_, pd.Series(eq, index=dates), opens

def stats(tr_, eq, a, b):
    t = tr_[(tr_.entry >= a) & (tr_.entry <= b)]
    yrs = (pd.Timestamp(b) - pd.Timestamp(a)).days / 365.25
    w, l = t.pnl[t.pnl > 0].sum(), -t.pnl[t.pnl <= 0].sum()
    e = eq[a:b] - eq[a:b].iloc[0] + CAP
    m = t.groupby(t.exit.dt.to_period("M")).pnl.sum()
    return dict(trades=len(t), pct_yr=round(100 * t.pnl.sum() / CAP / yrs, 2), pf=round(w / l, 3) if l else 99,
                win=round(100 * (t.pnl > 0).mean(), 1) if len(t) else 0, rs_yr=round(t.pnl.sum() / yrs),
                maxdd=round(100 * ((e - e.cummax()) / e.cummax()).min(), 2), worst_m=round(m.min()) if len(m) else 0)
