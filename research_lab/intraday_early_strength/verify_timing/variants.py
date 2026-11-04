"""variants.py -- timing / look-ahead sensitivities for t1015_pc_all_k3_atr3_ratchet, built on
the independent re-derivation in rederive.py (raw UTC pickles, explicit IST bar-start labels).

Also replays the LIVE management loop (intraday_paper_runner._manage_open_positions as written:
5-min polls, LTP = last completed 5-min close, stop tested against the min LOW of all 15-min bars
whose start >= entry_time, ratchet on LTP) on the same picks, to measure what the live book would
book versus the backtest.  Writes only into verify_timing/.
"""
import os, sys, json
from datetime import time as T, timedelta
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rederive import (build, features, pick, simulate, metrics, split, day_groups,  # noqa: E402
                      NOTIONAL, SLIP, calculate_intraday_charges)

M5 = timedelta(minutes=5)


def at(d, t):
    return pd.Timestamp.combine(d.date(), t)


def simulate_live(picks, stocks, since_mode="entry", forming=True, live_sizing=False,
                  entry_sec=30, monday_skip=False, cal=None):
    """Replay of the live manage loop. since_mode='entry' = code as written (extremes over all
    15m bars with start >= entry_time); 'poll' = fixed (only the 5-min bar(s) completed since
    the previous poll, i.e. the stop in force during that bar)."""
    prev = {cal[i]: cal[i - 1] for i in range(1, len(cal))} if cal is not None else {}
    out, cache = [], {}
    for r in picks.itertuples():
        if monday_skip and (r.date - prev[r.date]).days > 2:
            continue                      # intraday_v2.fetch_5m(days=2) -> < 14 bars -> no ATR
        if r.sym not in cache:
            cache[r.sym] = day_groups(stocks[r.sym])
        g = cache[r.sym][r.date]
        g = g[g.index.time <= T(15, 10)]
        e = g[g.index.time == T(10, 15)]
        if e.empty or not np.isfinite(r.atr) or r.atr <= 0:
            continue
        entry = float(e["Open"].iloc[0])
        entry_time = at(r.date, T(10, 15)) + timedelta(seconds=entry_sec)
        stop = round(max(entry * (1 - 3 * r.atr), entry * 0.95), 2)
        init = stop
        R = entry - init
        if R <= 0:
            continue
        if live_sizing:
            shares = max(0, min(int(2000.0 / R), int(66_000.0 / entry)))
        else:
            shares = int(NOTIONAL // entry)
        if shares < 1:
            continue
        ex = why = None
        P = at(r.date, T(10, 20))
        last_P = None
        while P <= at(r.date, T(15, 10)):
            done = g[g.index + M5 <= P]
            if done.empty:
                P += M5
                continue
            px = float(done["Close"].iloc[-1])
            if since_mode == "entry":
                sub = done[done.index >= entry_time]          # bars of 15m buckets starting >= entry
                # bucket start (15m grid anchored at 09:15)
                mins = (sub.index.hour * 60 + sub.index.minute - 555) // 15 * 15 + 555
                bstart = pd.to_datetime([at(r.date, T(m // 60, m % 60)) for m in mins]) if len(sub) else []
                if len(sub):
                    sub = sub[(np.array([b >= entry_time for b in bstart]))]
                    if not forming and len(sub):
                        mins = (sub.index.hour * 60 + sub.index.minute - 555) // 15 * 15 + 555
                        comp = np.array([at(r.date, T(m // 60, m % 60)) + timedelta(minutes=15) <= P for m in mins])
                        sub = sub[comp]
            else:  # 'poll': bars completed since the previous poll (first poll: the entry bar)
                lo_t = at(r.date, T(10, 15)) if last_P is None else last_P
                sub = done[done.index + M5 > lo_t]
            if len(sub):
                low, high = float(sub["Low"].min()), float(sub["High"].max())
            else:
                low = high = px
            if low <= stop:
                ex, why = (min(stop, high) if len(sub) else px), "stop"
                break
            if px >= entry + 1.6 * R:
                stop = max(stop, round(entry + 0.8 * R, 2))
            elif px >= entry + 1.0 * R:
                stop = max(stop, round(entry, 2))
            if px <= stop:
                ex, why = px, "stop_ltp"
                break
            last_P = P
            P += M5
        if ex is None:
            ex, why = float(g["Close"].iloc[-1]), "eod"        # 15:15 squareoff at LTP ~ 15:10-bar close
        ef, xf = entry * (1 + SLIP), ex * (1 - SLIP)
        ch = calculate_intraday_charges(ef, xf, shares)["total"]
        out.append(dict(date=r.date.strftime("%Y-%m-%d"), sym=r.sym, entry=round(entry, 2), exit=round(ex, 2),
                        shares=shares, stop0=init, reason=why, gross=shares * (ex - entry),
                        net=shares * (xf - ef) - ch, ret_gross_bps=1e4 * (ex / entry - 1)))
    return pd.DataFrame(out)


def show(name, tr, res):
    a, b = split(tr)
    ma, mb = metrics(a), metrics(b)
    res[name] = {"IS": ma, "OOS": mb}
    f = lambda m: (f"n={m.get('n',0):4d} pf={m.get('pf',0):.3f} net={m.get('net',0):>8.0f} "
                   f"gross={m.get('gross',0):>8.0f} bps={m.get('bps',0):>6.1f} ex3={m.get('ex_top3',0):>8.0f}")
    print(f"{name:<58} IS  {f(ma)}")
    print(f"{'':<58} OOS {f(mb)}")


if __name__ == "__main__":
    nifty, stocks, cal = build()
    feat = pd.read_pickle(os.path.join(HERE, "feat_base.pkl"))
    picks = pick(feat)
    res = {}
    show("BASE re-derived (lab rules)", simulate(picks, stocks), res)

    # ---- backtest timing sensitivities
    show("look-ahead probe: ratchet applied on SAME bar close", simulate(picks, stocks, ratchet_next_bar=False), res)
    show("optimistic probe: stop not checked on entry bar", simulate(picks, stocks, stop_from_entry_bar=False), res)
    show("latency: fill at 10:15-bar CLOSE (~10:20), manage after", simulate(picks, stocks, entry_px="close"), res)
    show("latency: fill at 10:20-bar OPEN", simulate(picks, stocks, entry_lbl=T(10, 20)), res)
    show("square-off at 15:05-bar close (~15:10)", simulate(picks, stocks, last_lbl=T(15, 5)), res)

    # ---- prior-close definition (live uses Angel quote 'close' = official close)
    prev = {cal[i]: cal[i - 1] for i in range(1, len(cal))}
    po = pd.read_pickle(os.path.join(HERE, "pc_official.pkl"))
    pm = {(d, s): v for d, s, v in zip(po.date, po.sym, po.pc_off)}
    nl = {d: float(g["Close"].iloc[-1]) for d, g in day_groups(nifty).items()}
    f2 = feat.copy()
    f2["prev"] = f2.date.map(prev)
    pc_off = np.array([pm.get((p, s), np.nan) for p, s in zip(f2.prev, f2.sym)])
    npc_lab = f2.prev.map(nl).values
    npc_off = np.array([pm.get((p, "__NIFTY50__"), np.nan) for p in f2.prev])
    print("official-close coverage of candidate rows:", round(np.isfinite(pc_off).mean(), 3))
    f2["pc"] = np.where(np.isfinite(pc_off), pc_off, f2.pc)
    f2["n_ret"] = (1 + f2.n_ret) * npc_lab / np.where(np.isfinite(npc_off), npc_off, npc_lab) - 1
    p2 = pick(f2)
    show("prior close = official close (daily-cache reconstruction)", simulate(p2, stocks), res)
    ov = picks.merge(p2, on=["date", "sym"], how="inner")
    print(f"   picks overlap with base: {len(ov)}/{len(picks)}")
    fv = features(nifty, stocks, cal, pc_mode="vwap30")
    fv.to_pickle(os.path.join(HERE, "feat_vwap30.pkl"))
    show("prior close = 15:00-15:30 VWAP proxy (pre-08-03)", simulate(pick(fv), stocks), res)

    # ---- universe exactly as live (stock's own last 10 sessions)
    fu = features(nifty, stocks, cal, uni_mode="per_stock")
    show("universe per-stock last-10 sessions (live turnover_universe)", simulate(pick(fu), stocks), res)

    # ---- live management loop replay
    show("LIVE replay: manage loop AS WRITTEN (15m since entry, forming bar)",
         simulate_live(picks, stocks, "entry", True, cal=cal), res)
    show("LIVE replay: as written, completed 15m bars only",
         simulate_live(picks, stocks, "entry", False, cal=cal), res)
    show("LIVE replay: FIXED (bars since previous poll)",
         simulate_live(picks, stocks, "poll", cal=cal), res)
    show("LIVE replay: as written + Monday/after-holiday no-ATR skip",
         simulate_live(picks, stocks, "entry", True, monday_skip=True, cal=cal), res)
    show("LIVE replay: as written + Monday skip + live 1%-risk sizing",
         simulate_live(picks, stocks, "entry", True, live_sizing=True, monday_skip=True, cal=cal), res)
    show("LIVE replay: FIXED + Monday skip",
         simulate_live(picks, stocks, "poll", monday_skip=True, cal=cal), res)
    show("BASE minus Monday/after-holiday days",
         simulate(picks[[(d - prev[d]).days <= 2 for d in picks.date]], stocks), res)
    with open(os.path.join(HERE, "variants_results.json"), "w") as fh:
        json.dump(res, fh, indent=1, default=float)
