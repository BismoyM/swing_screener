"""
sec_lib.py -- stock-option event-premium (IV crush) family, round 5.   ai_assisted: true

Signal (point-in-time, day-d data): R = front-monthly ATM IV / next-monthly ATM IV (kit features,
Black-76, trading-day clock); front expiry 6..25 sessions away; symbol in the top-40 liquid universe
(ok.liquid_universe, sessions strictly before d); no corporate action on the front contract (kit
rejects, plus a +/-1 day guard).  Structures (per unit): short iron fly (ATM shorts, wings at w x implied
move, w in {0.75, 1.0}) or iron condor (shorts at +/-0.5 SD, wings a further 0.5 SD).  Implied move =
fwd_front x iv_front x sqrt(nsess_front/252).  Exit: first session (after entry) with R < rx or held >= N
sessions, at the first day all legs have clean marks; stop 2x credit at the close; kit forced exit 4
sessions before expiry.
"""
import os, sys, math, json, hashlib
import numpy as np, pandas as pd
KIT = '/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit'
sys.path.insert(0, KIT)
import optkit as ok  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
THRS = [1.10, 1.20, 1.30]
STRUCTS = ['fly075', 'fly100', 'condor']
REXITS = [1.00, 1.05]
HOLDS = [5, 10]
NSESS = (6, 25)
UNIV_N = 40
RISK_BUDGET = 10000.0
STOP_MULT = 2.0


def cfg_id(t, s, rx, n):
    return f"R{int(round(t*100))}_{s}_X{int(round(rx*100))}_H{n}"


def grid():
    return [dict(id=cfg_id(t, s, rx, n), thr=t, struct=s, rexit=rx, hold=n)
            for t in THRS for s in STRUCTS for rx in REXITS for n in HOLDS]


def sha256_files(files=('sec_lib.py', 'run_grid.py', 'write_prereg.py')):
    return {f: hashlib.sha256(open(os.path.join(HERE, f), 'rb').read()).hexdigest() for f in files}


_UNIV = {}


def universe(d):
    if d not in _UNIV:
        _UNIV[d] = set(ok.liquid_universe(d, n=UNIV_N)['symbol'])
    return _UNIV[d]


def signal_days(sym, feats, start, end):
    f = feats[(feats.date >= start) & (feats.date <= end)].copy()
    f['R'] = f.iv_front / f.iv_next
    m = (f.nsess_front.between(*NSESS) & np.isfinite(f.R) & (f.R >= min(THRS)) & ~f.glitch.astype(bool)
         & ~f.ca_front.astype(bool))
    f = f[m]
    return f[[sym in universe(d) for d in f.date]]


def build_legs(ch, row, struct):
    d, e = row.date, row.front
    day = ch.day(d, e)
    if day is None or len(day) == 0:
        return None
    F = float(row.fwd_front); mv = F * float(row.iv_front) * math.sqrt(float(row.nsess_front) / 252.0)
    if not (np.isfinite(mv) and mv > 0):
        return None
    pk = lambda o, K, beyond=None, dr=0: ok.pick_strike(day, o, target_strike=K, kind='stock', beyond=beyond, direction=dr)
    if struct.startswith('fly'):
        w = 0.75 if struct == 'fly075' else 1.0
        c = pk(0, F)
        if c is None:
            return None
        K0 = float(c.K)
        p = pk(1, K0)
        if p is None or float(p.K) != K0:
            return None
        cw = pk(0, K0 + w * mv, K0, +1); pw = pk(1, K0 - w * mv, K0, -1)
        if cw is None or pw is None:
            return None
        legs = [(e, K0, 'CE', -1), (e, K0, 'PE', -1), (e, float(cw.K), 'CE', +1), (e, float(pw.K), 'PE', +1)]
    else:
        sc = pk(0, F + 0.5 * mv, F, +1); sp = pk(1, F - 0.5 * mv, F, -1)
        if sc is None or sp is None:
            return None
        cw = pk(0, float(sc.K) + 0.5 * mv, float(sc.K), +1); pw = pk(1, float(sp.K) - 0.5 * mv, float(sp.K), -1)
        if cw is None or pw is None:
            return None
        legs = [(e, float(sc.K), 'CE', -1), (e, float(sp.K), 'PE', -1), (e, float(cw.K), 'CE', +1), (e, float(pw.K), 'PE', +1)]
    return legs, mv


def planned_exit(ch, feats_idx, d0, e, legs, rexit, hold, window_end):
    """First session after d0 with R < rexit (same front expiry) or held >= hold sessions, then the first day
    from there on with clean marks for all legs.  Returns (date, label) or (None, None) if beyond data."""
    dates = ch.dates
    i0 = dates.index(d0) if isinstance(dates, list) else int(np.searchsorted(dates, d0))
    trig, lab = None, None
    for k, t in enumerate(dates[i0 + 1:], start=1):
        if t > window_end:
            return window_end, 'end'
        r = feats_idx.get(t)
        if r is not None and r[1] == e and np.isfinite(r[0]) and r[0] < rexit:
            trig, lab = k, 'r_exit'
        elif k >= hold:
            trig, lab = k, 'time'
        if trig is not None:
            for t2 in dates[i0 + trig:]:
                if t2 > window_end:
                    return window_end, 'end'
                if all(ch.mark(t2, e, K, o) is not None for (_, K, o, _) in legs):
                    return t2, lab
            return None, None
    return None, None


def ca_guard(ch, e, d0):
    """+/-1 day corporate-action guard (kit limitation note)."""
    ds = ch.ca_dates(e)
    if not ds:
        return False
    lo = ok.shift_session(d0, -1) or d0
    hi = ok.shift_session(e, -ok.STOCK_FORCED_EXIT + 1) or e
    return any(lo <= c <= hi for c in ds)


def run_symbol(sym, start, end, slip_mult=1.0):
    """All sims for one symbol in one window: list of dicts (sim + struct/rexit/hold/R)."""
    feats = ok.load_features(sym)
    sig = signal_days(sym, feats, start, end)
    if sig.empty:
        return [], []
    ch = ok.Chain(sym)
    fi = {r.date: (r.iv_front / r.iv_next if r.iv_next else np.nan, r.front) for r in feats.itertuples()}
    out, tail = [], []
    adj = feats.set_index('date').spot_adj
    for row in sig.itertuples():
        d0, e = row.date, row.front
        # tail diagnostic: realised move to the forced-exit day vs implied move to expiry
        fe = ok.shift_session(e, -ok.STOCK_FORCED_EXIT)
        built = {}
        for s in STRUCTS:
            b = build_legs(ch, row, s)
            if b is not None:
                built[s] = b
        mvp = float(row.iv_front) * math.sqrt(float(row.nsess_front) / 252.0)
        hz = adj[(adj.index > d0) & (adj.index <= min(fe or e, end))]
        tail.append(dict(symbol=sym, date=d0, expiry=e, R=row.R, implied_move_pct=mvp,
                         max_abs_move_pct=float(np.max(np.abs(np.log(hz.values / adj[d0])))) if len(hz) and d0 in adj.index else np.nan,
                         end_abs_move_pct=float(abs(np.log(hz.values[-1] / adj[d0]))) if len(hz) and d0 in adj.index else np.nan))
        if ca_guard(ch, e, d0):
            continue
        for s, (legs, mv) in built.items():
            for rx in REXITS:
                for n in HOLDS:
                    pe, lab = planned_exit(ch, fi, d0, e, legs, rx, n, end)
                    if pe is None:
                        continue
                    rules = dict(stop_mult=STOP_MULT, end_date=pe, slip_mult=slip_mult, require_credit=True)
                    cand = dict(entry_date=d0, legs=legs, priority=-float(row.R), group=(sym, e),
                                tag=s, meta=dict(R=float(row.R), implied_move=mv, struct=s, rexit=rx, hold=n))
                    r = ok.simulate(ch, [cand], rules)[0]
                    if not r['ok']:
                        continue
                    if r['exit_reason'] == 'end' and r['exit_date'] == pe and lab != 'end':
                        r['exit_reason'] = lab
                    r.update(struct=s, rexit=rx, hold=n, R=float(row.R))
                    out.append(r)
    del ch
    return out, tail


def all_symbols_in_window(start, end):
    syms = set()
    for d in ok.data_dates(start, end):
        syms |= universe(d)
    return sorted(syms)


def allocate_cfg(sims, cfg, start, end):
    sel = [s for s in sims if s['struct'] == cfg['struct'] and s['rexit'] == cfg['rexit']
           and s['hold'] == cfg['hold'] and s['R'] >= cfg['thr'] - 1e-12]
    return ok.allocate(sel, start=start, end=end, sizing='max_loss', risk_budget=RISK_BUDGET,
                       one_per_underlying=True)


def bar_period(st):
    return dict(win=st['win_pct'] >= 70, pct=st['pct_per_year'] >= 10, dd=st['max_dd'] <= 40000,
                wm=min(st.get('worst_month_mtm', 0), st.get('worst_month_realized', 0)) >= -20000,
                tpy=st['trades_per_year'] >= 20)
