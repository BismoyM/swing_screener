"""cap_sweep.py -- as-coded P5 at different capital / momentum-condor splits.  ai_assisted: true
  HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 -B cap_sweep.py CAP FM   (e.g. 400000 0.5)"""
import sys
import as_coded_p5 as a
pe, ns = a.pe, a.ns
cap, fm = float(sys.argv[1]), float(sys.argv[2])
pe.CAP = cap
for k in [k for k in pe.__dict__ if k.isupper() and isinstance(pe.__dict__[k], dict) and "P5" in pe.__dict__[k]]:
    pe.__dict__[k]["P5"].update(fm=fm, fc=1 - fm)
pe.roll, pe.make_capacity = a.roll_coded, a.make_capacity_coded
pe.three_year_periods = lambda: [("2023-11", "2026-09", pe.CAP)]
out = ns["evaluate"]("P5", "base", "conservative", 1.0, a.YIELD)
w, y = out["w3"], out["years"]
print(f"CAP {cap:,.0f} mom {fm:.2f} | end {w['end_value']:,.0f} cagr {w['cagr']:.1f}% trades {w['trades']} "
      f"win {w['win_pct']:.0f}% condor {w['condor_trades']}/{w['condor_wins']}w skips {w['condor_skipped_margin']} "
      f"posm {w['pos_months']}/{w['months']} worst {w['worst_month_pct']:.1f}% ddD {w['maxdd_daily']}")
print("years:", " ".join(f"{r.year}:{r.end_value/cap:.3f}x" for r in y.itertuples()))
