"""vvar.py -- variant engine on top of vlib.Book: execution lag/price choice and regime switch (verifier's own)."""
import numpy as np
import vlib as V


def run_var(book, days, cost, lag=1, price="open", regime=True, cap=None):
    N = len(book.idx)
    days = [int(x) for x in days if x >= V.LB and x + lag < N]
    if price == "open":
        PX = book.ex
    elif price == "close":
        PX = book.val
    elif price == "open_capped":
        o, c = book.o, book.c
        bad = np.isfinite(o) & np.isfinite(c) & (np.abs(o / c - 1) > cap)
        PX = np.where(bad, c, book.ex)
    eq = np.ones(N)
    q = np.zeros(len(book.cols))
    cash = 1.0
    nsell = np.zeros(N)
    saved_on = book.on
    if not regime:
        book.on = np.ones(N, dtype=bool)
    try:
        for k, d in enumerate(days):
            x = d + lag
            P = PX[x]
            tg = book.picks(d)
            tgs = set(tg)
            for s in np.flatnonzero(q > 0):
                if s not in tgs:
                    cash += q[s] * P[s] * (1 - cost)
                    q[s] = 0.0
                    nsell[x] += 1
            if tg:
                h = q > 0
                slot = (cash + float(np.dot(q[h], P[h]))) / V.NTOP
                buys = []
                for s in tg:
                    dl = slot - q[s] * P[s]
                    if q[s] > 0 and abs(dl) <= V.BAND * slot:
                        continue
                    if dl < 0:
                        cash += -dl * (1 - cost)
                        q[s] -= -dl / P[s]
                        nsell[x] += 1
                    else:
                        buys.append((s, dl))
                need = sum(v for _, v in buys) * (1 + cost)
                sc = min(1.0, cash / need) if need > 0 else 1.0
                for s, v in buys:
                    amt = v * sc / (1 + cost)
                    cash -= amt * (1 + cost)
                    q[s] += amt / P[s]
            end = days[k + 1] + lag if k + 1 < len(days) else N
            h = np.flatnonzero(q > 0)
            eq[x:end] = cash + (book.val[x:end][:, h] @ q[h] if len(h) else 0.0)
    finally:
        book.on = saved_on
    return eq, nsell
