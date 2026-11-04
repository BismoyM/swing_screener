import sys, importlib, traceback
sys.path.insert(0, '/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_3y/agents/r2_swing_pullback')
import sp_core as sp
import test_mechanics as tm
orig_ind, orig_stop, orig_sim = sp.indicators, sp.stop_scan, sp.simulate

def m1(pre, timing):   # look-ahead: timing C uses the FULL close RSI
    a = orig_ind(pre, timing)
    if timing == "C":
        b = orig_ind(pre, "O"); a.rsi = b.rsi
    return a
def m2(data, d, s, j0, j1, stop, fill_bar=None):   # stop ignores gaps
    r = orig_stop(data, d, s, j0, j1, stop, fill_bar)
    return None if r is None else (float(stop), r[1])
def m3(*a, **k):        # max hold 9
    k["max_hold"] = 9; return orig_sim(*a, **k)
def m4(pre, timing):    # market filter off
    a = orig_ind(pre, timing); a.market[:] = True; return a
def m5(pre, timing):    # no liquidity filter
    a = orig_ind(pre, timing); a.elig = a.elig | ((a.P > 100) & (a.P > a.sma200)); return a

tests = [tm.test_indicators, tm.test_timing_C_entry_exit, tm.test_timing_O_entry_exit_and_lookahead,
         tm.test_C_lookahead_after_1515, tm.test_limit_L, tm.test_stops, tm.test_max_hold_and_slots_and_market]
for name, patch in [("lookahead_rsi", ("indicators", m1)), ("gapless_stop", ("stop_scan", m2)),
                    ("hold9", ("simulate", m3)), ("no_market", ("indicators", m4)), ("no_liq", ("indicators", m5))]:
    setattr(sp, patch[0], patch[1])
    failed = []
    for t in tests:
        try:
            import io, contextlib
            with contextlib.redirect_stdout(io.StringIO()):
                t()
        except Exception as e:
            failed.append(t.__name__)
    setattr(sp, "indicators", orig_ind); setattr(sp, "stop_scan", orig_stop); setattr(sp, "simulate", orig_sim)
    print(f"mutation {name:14s}: killed by {failed if failed else 'NOTHING (survived!)'}")
