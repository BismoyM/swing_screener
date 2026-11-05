"""
configs.py -- the pre-registered 60-config fractional grid of the round-5 index monthly condor book.

ai_assisted: true

LATTICE (240 points)
  X exit/re-entry : H    = hold to expiry (stop only), one entry per index per monthly cycle
                    P50N = profit-take at 50% of credit, no re-entry      P50Y = ... re-entry after a profit-take
                    P70N = profit-take at 70% of credit, no re-entry      P70Y = ... re-entry after a profit-take
                    (re-entry: from the next session, inside the window, if the gate passes again; never after a stop)
  W window        : E = 9-21 sessions before expiry,  L = 4-8 sessions before expiry
  G gate          : IV_td - RV20 >= 0 / 2 / 4 vol points
  S short strikes : 1.0 / 1.25 SD          K put skew : put short 0 / +0.25 SD further out than the call short
  T stop          : loss >= 2x / 3x credit (cost to close >= 3x / 4x credit)
  wings +0.5 SD beyond each short, all four indices, one open condor per index, shared Rs1.8L margin.

FRACTION (60 configs): all 30 cells X x W x G; inside each cell a complementary pair of (S, K, T)
  combinations (each of S, K, T takes both levels once per cell -> their main effects are balanced and
  orthogonal to X, W, G). Pair q = (iX + 2 iW + iG) mod 4:
    Q0 {(1.0,0,2),(1.25,0.25,3)}  Q1 {(1.0,0,3),(1.25,0.25,2)}  Q2 {(1.0,0.25,2),(1.25,0,3)}  Q3 {(1.0,0.25,3),(1.25,0,2)}
  (H, L, g4) gets Q0, so the live-rule analogue H-L-g4-s1-k0-t2 is in the grid.

NEIGHBOURS (criterion 6, post-pick): one step on one axis of the lattice -- X along H <-> P70 <-> P50 (keeping
  R; H has no R), R N <-> Y (profit-take configs only), W E <-> L, G 0 <-> 2 <-> 4, S, K, T to their other
  level. Neighbours outside the 60-config fraction are run (OOS only, post-pick) for that criterion.
"""
INDICES = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"]
XS = ["H", "P50N", "P50Y", "P70N", "P70Y"]
WS = {"E": ("E", 9, 21), "L": ("L", 4, 8)}
GS = [0, 2, 4]
PAIRS = [
    [(1.0, 0.0, 2.0), (1.25, 0.25, 3.0)],
    [(1.0, 0.0, 3.0), (1.25, 0.25, 2.0)],
    [(1.0, 0.25, 2.0), (1.25, 0.0, 3.0)],
    [(1.0, 0.25, 3.0), (1.25, 0.0, 2.0)],
]
COMMON = dict(mode="r5", syms=INDICES, win_unit="sess", wing_sd=0.5, sizing="cap", cap=15_000.0,
              margin_cap=180_000.0, expiry_extra=True, exposure_pct=0.02, min_vol=50.0, min_oi_lots=50.0)
SLIP_1X = (1.0, 0.05)      # index: max(1% of premium, Rs0.05) per leg per fill
SLIP_2X = (2.0, 0.10)


def cid_of(x, w, g, s, k, t):
    return f"{x}-{w}-g{g:g}-s{s:g}-k{k:g}-t{t:g}"


def parse(cid):
    x, w, g, s, k, t = cid.split("-")
    return x, w, int(g[1:]), float(s[1:]), float(k[1:]), float(t[1:])


def make_cfg(x, w, g, s, k, t):
    pt = None if x == "H" else (0.5 if x.startswith("P50") else 0.7)
    policy = "after_pt" if x.endswith("Y") else "once"
    return dict(COMMON, windows=[WS[w]], gate=g / 100.0, short_sd=s, put_extra=k, stop_mult=t, pt=pt,
                policy=policy, axes=dict(X=x, W=w, G=g, S=s, K=k, T=t))


def grid():
    out = {}
    for ix, x in enumerate(XS):
        for iw, w in enumerate(["E", "L"]):
            for ig, g in enumerate(GS):
                q = (ix + 2 * iw + ig) % 4
                for s, k, t in PAIRS[q]:
                    out[cid_of(x, w, g, s, k, t)] = make_cfg(x, w, g, s, k, t)
    return out


def neighbours(cid):
    x, w, g, s, k, t = parse(cid)
    out = []
    pt = x[:3] if x != "H" else "H"
    r = x[3:] if x != "H" else "N"
    order = ["H", "P70", "P50"]
    i = order.index(pt)
    for j in (i - 1, i + 1):
        if 0 <= j < len(order):
            nx = order[j] if order[j] == "H" else order[j] + r
            out.append(cid_of(nx, w, g, s, k, t))
    if x != "H":
        out.append(cid_of(pt + ("Y" if r == "N" else "N"), w, g, s, k, t))
    out.append(cid_of(x, "L" if w == "E" else "E", g, s, k, t))
    gi = GS.index(g)
    for j in (gi - 1, gi + 1):
        if 0 <= j < len(GS):
            out.append(cid_of(x, w, GS[j], s, k, t))
    out.append(cid_of(x, w, g, 1.25 if s == 1.0 else 1.0, k, t))
    out.append(cid_of(x, w, g, s, 0.25 if k == 0.0 else 0.0, t))
    out.append(cid_of(x, w, g, s, k, 3.0 if t == 2.0 else 2.0))
    return out


def cfg_of(cid):
    return make_cfg(*parse(cid))


if __name__ == "__main__":
    G = grid()
    print(len(G), "configs")
    for c in G:
        print(c, "neighbours:", neighbours(c))
