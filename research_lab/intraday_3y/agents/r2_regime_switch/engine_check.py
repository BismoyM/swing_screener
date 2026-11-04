"""Engine check (prereg): reproduce round 1 before the grid -- live long 661 / +30,531; short 263 / +111,022."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rs_core as rc

t0 = time.time()
ctx = rc.Ctx(rc.kit.load())
days = rc.period_days(ctx.data, "2022-11-01", "2026-11-03")
lt = rc.run_sleeve(ctx, "long", "T", True, days, frozen_guard=False)
st = rc.run_sleeve(ctx, "short", "H", True, days, frozen_guard=True)
ls, ss = rc.stats(lt), rc.stats(st)
print("long  (expect 661 / 30531):", ls)
print("short (expect 263 / 111022):", ss)
ok = ls["n"] == 661 and abs(ls["net"] - 30531) <= 2 and ss["n"] == 263 and abs(ss["net"] - 111022) <= 2
print("ENGINE CHECK", "PASS" if ok else "FAIL", f"({time.time() - t0:.0f}s)")
json.dump(dict(long=ls, short=ss, ok=bool(ok)), open(os.path.join(rc.HERE, "engine_check.json"), "w"), indent=1, default=float)
