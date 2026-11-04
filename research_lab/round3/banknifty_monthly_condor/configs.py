"""configs.py -- the pre-registered config grid (40 configs). ai_assisted: true"""

SCHEDULES = {
    # live rule as it runs today on monthly-only BANKNIFTY: front-monthly DTE 2-8, one open
    # condor per index, re-entry allowed while flat (vrp_paper.py behaviour)
    "L": dict(windows=["W4"], mode="single", per_window=None),
    # several entries per monthly cycle (one per window), overlapping, margin permitting
    "A": dict(windows=["W1", "W2", "W3", "W4"], mode="overlap", per_window=1),
    "B": dict(windows=["W3", "W4"], mode="overlap", per_window=1),          # late cycle 2-14 DTE
    "C": dict(windows=["W1", "W2"], mode="overlap", per_window=1),          # early cycle 15-35 DTE
    # any window, but one open condor per index at a time
    "D": dict(windows=["W1", "W2", "W3", "W4"], mode="single", per_window=1),
}
UNDERLYINGS = {"BN": ["BANKNIFTY"], "NF": ["NIFTY"], "BOTH": ["BANKNIFTY", "NIFTY"]}
COMMON = dict(wing_sd=0.5, stop_mult=2.0, budget=20_000.0, cap=25_000.0, min_vol=50.0, min_oi_lots=50.0)


def grid():
    out = {}
    for u in ("BN", "NF", "BOTH"):
        for s in ("L", "A", "B", "C", "D"):
            for g in (3, 5):
                for ssd in ((1.0, 1.25) if u == "BN" else (1.0,)):
                    cid = f"{u}-{s}-g{g}-s{ssd:g}"
                    cfg = dict(COMMON, syms=UNDERLYINGS[u], gate=g / 100.0, short_sd=ssd, **SCHEDULES[s])
                    out[cid] = cfg
    return out


BASELINE = "BN-L-g5-s1"          # task part (1): the live rule restricted to monthly expiries

if __name__ == "__main__":
    g = grid()
    print(len(g))
    for k in g:
        print(k)
