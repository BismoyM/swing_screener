"""
early_strength_lab.py -- Early-session relative-strength continuation (LONG ONLY).

At a fixed decision time (bar CLOSE at 09:45 / 10:15 / 10:45 IST) rank liquid
NIFTY-500 stocks by return since the open (or since prior close) relative to
NIFTY over the same window; buy the top-K at the NEXT bar's OPEN; exit at the
15:15 square-off (price = close of the 15:10 bar) or on a stop.

Fits the intraday paper engine: long only, <=3 concurrent, <=4 entries/day,
~Rs 66,000 notional per trade, stop/target set at entry (stop wins ties),
optional stop trailing, forced 15:15 square-off.

Costs: intraday_paper_engine.calculate_intraday_charges (both legs) on the
slipped fills + 0.03% adverse slippage per side.

Usage:
  python early_strength_lab.py --stage A           # IS only, signal grid
  python early_strength_lab.py --stage B --base <cfg_name>   # IS only, exit grid
  python early_strength_lab.py --final <cfg_name> --neighbours n1,n2,...
LOCAL DATA ONLY. Writes only into this folder.
"""
import os, sys, json, math, argparse, time
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
from intraday_paper_engine import calculate_intraday_charges  # noqa: E402

# ------------------------------------------------------------------ constants
NOTIONAL = 66_000.0
SLIP = 0.0003                 # 0.03% adverse per side
MIN_PRICE = 100.0             # prior close > 100
MIN_MED_TURNOVER = 50e5       # median 5-min turnover over prior 10 sessions >= Rs 50 lakh
TO_LOOKBACK = 10
TO_MIN_SESS = 3
MAX_UP_FROM_PC = 0.18         # tradeability: skip names within reach of a 20% upper band
MAX_ABS_GAP = 0.20            # corporate-action / bad-print guard
DISASTER_STOP = 0.05          # every trade carries at least a 5% hard stop
SQ_SLOT = 71                  # 15:10 bar; its CLOSE is the 15:15 square-off price
ATR_N = 14
DEC_SLOTS = {"0945": 5, "1000": 8, "1015": 11, "1030": 14, "1045": 17}   # bar whose CLOSE is the decision time

IS_RANGE = ("2026-03-18", "2026-06-17")
OOS_RANGE = ("2026-06-18", "2026-09-17")          # 2026-09-18 is truncated in the cache


# ------------------------------------------------------------------ data
class Data:
    def __init__(self):
        z = np.load(os.path.join(HERE, "panel.npz"))
        self.O, self.H, self.L, self.C, self.V = z["O"], z["H"], z["L"], z["C"], z["V"]
        self.NO, self.NH, self.NL, self.NC = z["NO"], z["NH"], z["NL"], z["NC"]
        self.dates = [str(d) for d in z["dates"]]
        self.syms = [str(s) for s in z["syms"]]
        D, T, S = self.C.shape
        self.D, self.T, self.S = D, T, S
        # prior-session last close (stocks + NIFTY)
        lastC = np.full((D, S), np.nan)
        for d in range(D):
            c = self.C[d]
            ok = ~np.isnan(c)
            # last non-nan slot per symbol
            idx = np.where(ok.any(0), T - 1 - np.argmax(ok[::-1], axis=0), -1)
            lastC[d] = np.where(idx >= 0, c[np.clip(idx, 0, T - 1), np.arange(S)], np.nan)
        self.pc = np.vstack([np.full((1, S), np.nan), lastC[:-1]])
        nlast = np.array([self.NC[d][~np.isnan(self.NC[d])][-1] if (~np.isnan(self.NC[d])).any()
                          else np.nan for d in range(D)])
        self.npc = np.concatenate([[np.nan], nlast[:-1]])
        # trailing median 5-min turnover over prior sessions (no look-ahead)
        TO = self.C * self.V
        med = np.full((D, S), np.nan)
        for d in range(D):
            lo = max(0, d - TO_LOOKBACK)
            if d - lo < TO_MIN_SESS:
                continue
            block = TO[lo:d].reshape(-1, S)
            with np.errstate(all="ignore"):
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    med[d] = np.nanmedian(block, axis=0)
        self.med_to = med
        # ATR% : mean of (H-L)/C over last ATR_N completed 5-min bars (continuous)
        rng = ((self.H - self.L) / self.C).reshape(D * T, S)
        atr = pd.DataFrame(rng).rolling(ATR_N, min_periods=10).mean().values
        self.atr_pct = atr.reshape(D, T, S)
        # running day low up to each slot
        Lf = np.where(np.isnan(self.L), np.inf, self.L)
        self.daylow = np.minimum.accumulate(Lf, axis=1)
        self.daylow[np.isinf(self.daylow)] = np.nan


def day_index(data, rng):
    return [i for i, d in enumerate(data.dates) if rng[0] <= d <= rng[1]]


# ------------------------------------------------------------------ selection
def pick(data, d, cfg):
    dec = DEC_SLOTS[cfg["t"]]
    e = dec + 1
    O0 = data.O[d, 0]
    Cd = data.C[d, dec]
    pc = data.pc[d]
    Oe = data.O[d, e]
    if np.isnan(data.npc[d]) or np.isnan(data.NC[d, dec]) or np.isnan(data.NO[d, 0]):
        return []
    n_ret_open = data.NC[d, dec] / data.NO[d, 0] - 1
    n_ret_pc = data.NC[d, dec] / data.npc[d] - 1
    if cfg["mkt"] == "up" and not (n_ret_pc > 0):
        return []
    with np.errstate(all="ignore"):
        r_open = Cd / O0 - 1
        r_pc = Cd / pc - 1
        gap = O0 / pc - 1
    ok = (~np.isnan(Cd)) & (~np.isnan(O0)) & (~np.isnan(pc)) & (~np.isnan(Oe))
    ok &= pc > MIN_PRICE
    ok &= data.med_to[d] >= MIN_MED_TURNOVER
    ok &= np.abs(gap) < MAX_ABS_GAP
    ok &= r_pc < MAX_UP_FROM_PC
    ok &= data.H[d, dec] > data.L[d, dec]          # decision bar actually traded
    if cfg["win"] == "open":
        rel = r_open - n_ret_open
    elif cfg["win"] == "pc":
        rel = r_pc - n_ret_pc
    elif cfg["win"] == "openz":   # vol-normalised strength since open
        rel = (r_open - n_ret_open) / data.atr_pct[d, dec]
    else:
        raise ValueError(cfg["win"])
    ok &= rel > 0                                   # must be outperforming NIFTY
    ok &= ~np.isnan(rel)
    idx = np.where(ok)[0]
    if len(idx) == 0:
        return []
    order = idx[np.argsort(-rel[idx], kind="stable")]
    return list(order[: cfg["k"]])


# ------------------------------------------------------------------ simulation
def sim_trade(data, d, s, cfg):
    dec = DEC_SLOTS[cfg["t"]]
    e = dec + 1
    entry_raw = float(data.O[d, e, s])
    shares = int(NOTIONAL // entry_raw)
    if shares < 1:
        return None
    disaster = entry_raw * (1 - DISASTER_STOP)
    stop_mode = cfg["stop"]
    if stop_mode == "none":
        stop = disaster
    elif stop_mode == "daylow":
        stop = max(disaster, float(data.daylow[d, dec, s]) * (1 - 0.001))
    elif stop_mode.startswith("atr"):
        k = float(stop_mode[3:])
        a = float(data.atr_pct[d, dec, s])
        if not np.isfinite(a) or a <= 0:
            return None
        stop = max(disaster, entry_raw * (1 - k * a))
    else:
        raise ValueError(stop_mode)
    if stop >= entry_raw:          # opened below the intended stop -> no trade
        return None
    init_stop = stop
    R = entry_raw - init_stop
    trail = cfg.get("trail", "none")
    atr_entry = float(data.atr_pct[d, dec, s]) * entry_raw
    hh = -np.inf
    exit_raw, reason, exit_slot = None, None, None
    last_close = None
    for j in range(e, SQ_SLOT + 1):
        o, h, l, c = data.O[d, j, s], data.H[d, j, s], data.L[d, j, s], data.C[d, j, s]
        if np.isnan(c):
            continue
        if l <= stop:
            exit_raw = min(stop, o) if not np.isnan(o) else stop
            reason, exit_slot = "stop", j
            break
        last_close = c
        hh = max(hh, h)
        # trailing (applied from the next bar)
        if trail == "ratchet":
            if c >= entry_raw + 1.6 * R:
                stop = max(stop, entry_raw + 0.8 * R)
            elif c >= entry_raw + 1.0 * R:
                stop = max(stop, entry_raw)
        elif trail.startswith("chand"):
            kk = float(trail[5:])
            stop = max(stop, hh - kk * atr_entry)
    if exit_raw is None:
        if last_close is None:
            return None
        exit_raw = float(last_close)
        reason, exit_slot = "eod", SQ_SLOT
    entry_fill = entry_raw * (1 + SLIP)
    exit_fill = exit_raw * (1 - SLIP)
    charges = calculate_intraday_charges(entry_fill, exit_fill, shares)["total"]
    gross = shares * (exit_raw - entry_raw)
    net = shares * (exit_fill - entry_fill) - charges
    return dict(date=data.dates[d], sym=data.syms[s], entry=round(entry_raw, 2),
                exit=round(exit_raw, 2), shares=shares, stop0=round(init_stop, 2),
                reason=reason, exit_slot=exit_slot, gross=gross, charges=charges,
                slip_cost=shares * (entry_fill - entry_raw) + shares * (exit_raw - exit_fill),
                net=net, ret_gross_bps=1e4 * (exit_raw / entry_raw - 1))


def run(data, cfg, days):
    rows = []
    for d in days:
        for s in pick(data, d, cfg):
            t = sim_trade(data, d, s, cfg)
            if t is not None:
                rows.append(t)
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ metrics
def metrics(tr):
    if tr is None or len(tr) == 0:
        return dict(n=0, win=0, pf=0, net=0, avg=0, gross=0, gross_pf=0, maxdd=0,
                    net_ex_top3=0, avg_gross_bps=0, days=0)
    net = tr["net"].values
    pos, neg = net[net > 0].sum(), -net[net < 0].sum()
    g = tr["gross"].values
    gp, gn = g[g > 0].sum(), -g[g < 0].sum()
    daily = tr.groupby("date")["net"].sum().sort_index()
    eq = daily.cumsum()
    dd = (eq - np.maximum.accumulate(np.concatenate([[0.0], eq.values]))[1:]).min()
    ex3 = np.sort(net)[:-3].sum() if len(net) > 3 else 0.0
    return dict(n=int(len(tr)), win=round(100 * (net > 0).mean(), 1),
                pf=round(pos / neg, 3) if neg > 0 else float("inf"),
                net=round(net.sum(), 0), avg=round(net.mean(), 1),
                gross=round(g.sum(), 0), gross_pf=round(gp / gn, 3) if gn > 0 else float("inf"),
                maxdd=round(min(dd, 0.0), 0), net_ex_top3=round(ex3, 0),
                avg_gross_bps=round(tr["ret_gross_bps"].mean(), 1),
                days=int(tr["date"].nunique()))


def monthly(tr):
    if tr is None or len(tr) == 0:
        return {}
    m = tr.assign(month=tr["date"].str[:7]).groupby("month")["net"].sum().round(0)
    return {k: float(v) for k, v in m.items()}


def cfg_name(c):
    s = f"t{c['t']}_{c['win']}_{c['mkt']}_k{c['k']}_{c['stop']}"
    if c.get("trail", "none") != "none":
        s += f"_{c['trail']}"
    return s


def parse_name(n):
    p = n.split("_")
    c = dict(t=p[0][1:], win=p[1], mkt=p[2], k=int(p[3][1:]), stop=p[4],
             trail=p[5] if len(p) > 5 else "none")
    return c


# ------------------------------------------------------------------ grids
def stage_a():
    g = []
    for t in ["0945", "1015", "1045"]:
        for win in ["open", "pc"]:
            for mkt in ["all", "up"]:
                g.append(dict(t=t, win=win, mkt=mkt, k=3, stop="none", trail="none"))
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default=None)
    ap.add_argument("--configs", default=None, help="comma list of config names (IS only)")
    ap.add_argument("--final", default=None)
    ap.add_argument("--neighbours", default="")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    t0 = time.time()
    data = Data()
    is_days, oos_days = day_index(data, IS_RANGE), day_index(data, OOS_RANGE)
    print(f"loaded in {time.time()-t0:.1f}s  IS days={len(is_days)} OOS days={len(oos_days)}")

    if a.stage or a.configs:
        grid = stage_a() if a.stage == "A" else [parse_name(n) for n in a.configs.split(",")]
        out = []
        for c in grid:
            tr = run(data, c, is_days)
            m = metrics(tr)
            m["name"] = cfg_name(c)
            m["months_pos"] = sum(v > 0 for v in monthly(tr).values())
            out.append(m)
            print(f"{m['name']:<40} n={m['n']:4d} win={m['win']:5.1f} pf={m['pf']:.3f} "
                  f"net={m['net']:>9.0f} avg={m['avg']:>7.1f} gross={m['gross']:>9.0f} "
                  f"gpf={m['gross_pf']:.3f} bps={m['avg_gross_bps']:>6.1f} dd={m['maxdd']:>8.0f} "
                  f"ex3={m['net_ex_top3']:>8.0f} mpos={m['months_pos']}")
        tag = a.tag or (a.stage or "custom")
        pd.DataFrame(out).to_csv(os.path.join(HERE, f"is_grid_{tag}.csv"), index=False)
        print(f"done {time.time()-t0:.1f}s")
        return

    if a.final:
        names = [a.final] + [n for n in a.neighbours.split(",") if n]
        res = {}
        for n in names:
            c = parse_name(n)
            r = {}
            for split, days in (("IS", is_days), ("OOS", oos_days)):
                tr = run(data, c, days)
                m = metrics(tr)
                m["monthly"] = monthly(tr)
                r[split] = m
                if n == a.final:
                    tr.to_csv(os.path.join(HERE, f"trades_{split}_{n}.csv"), index=False)
            full = pd.concat([run(data, c, is_days), run(data, c, oos_days)])
            r["FULL_monthly"] = monthly(full)
            r["FULL"] = metrics(full)
            res[n] = r
            for split in ("IS", "OOS"):
                m = r[split]
                print(f"{split:3s} {n:<40} n={m['n']:4d} win={m['win']:5.1f} pf={m['pf']:.3f} "
                      f"net={m['net']:>9.0f} avg={m['avg']:>7.1f} gross={m['gross']:>9.0f} "
                      f"gpf={m['gross_pf']:.3f} bps={m['avg_gross_bps']:>6.1f} dd={m['maxdd']:>8.0f} "
                      f"ex3={m['net_ex_top3']:>8.0f}")
            print("    monthly:", r["FULL_monthly"])
        with open(os.path.join(HERE, f"final_{a.tag or a.final}.json"), "w") as f:
            json.dump(res, f, indent=1, default=float)
        print(f"done {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
