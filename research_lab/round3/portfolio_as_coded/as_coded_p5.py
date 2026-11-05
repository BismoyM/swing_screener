"""
as_coded_p5.py -- backtest the P5 portfolio EXACTLY as it now runs in the paper books (2026-11-04), next to
the researched P5 it came from.  ai_assisted: true

Researched P5 (../portfolio, run_all.py): Rs1L momentum + Rs1L condor cash margin; in a momentum-cash month the
momentum value is extra condor margin for condors expiring that month; base = idle cash earns 0%; the 3-year
window restores the 50/50 split every January.
As coded (momentum_lab/momentum_paper.py + vrp_lab/vrp_paper.py):
  1. only the MOMENTUM book's idle cash earns the liquid-fund yield (6%/yr, credited to the momentum book);
     the condor sleeve's margin cash earns nothing
  2. idle momentum cash counts as condor margin after a 10% collateral haircut
  3. no January restore of the split (one compounding period over the 3-year window)
Calendar years are shown "each year on its own" (each starts at Rs2L, 50/50), as in the report.

Re-uses run_all.py's definitions without running its configuration loop (that file has no main guard).
  cd research_lab/round3/portfolio_as_coded
  HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 -B as_coded_p5.py orig|coded
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = os.path.join(HERE, "..", "portfolio")
sys.path.insert(0, PORT)
src = open(os.path.join(PORT, "run_all.py")).read()
cut = src.index("# ------------------------------------------------------------------------------------------- runs")
ns = {"__file__": os.path.join(PORT, "run_all.py"), "__name__": "run_all_defs"}
exec(compile(src[:cut], ns["__file__"], "exec"), ns)
pe = ns["pe"]

HAIRCUT = 0.10
YIELD = 0.06


def roll_coded(spec, mom, periods, cpnl, upto=None, cash_yield=0.0):
    """pe.roll with the yield on the momentum book's idle cash only, credited to the momentum book."""
    recs, carry = [], None
    kind, fm, fc = spec["kind"], spec["fm"], spec["fc"]
    assert kind != "pot"
    for (a, b, v0) in periods:
        V0 = v0 if v0 is not None else carry
        Vm, Vc = fm * V0, fc * V0
        for m in pe.months_between(a, b):
            if upto is not None and m == upto:
                return dict(Vm=Vm, Vc=Vc, period=(a, b), V0=V0, month=m)
            r = mom.r(m) if fm > 0 else 0.0
            on = mom.on(m)
            c = cpnl.get(m, 0.0)
            # compounded like momentum_paper.accrue_interest (6%/yr by elapsed time), not 6%/12 simple
            y_add = ((1 + cash_yield) ** (1 / 12) - 1) * (Vm if (fm > 0 and not on) else 0.0)
            rec = dict(month=m, period=a, V_start=Vm + Vc, Vm_start=Vm, Vc_start=Vc, risk_on=on if fm > 0 else None,
                       mom_ret=r, mom_pnl=Vm * r, con_pnl=c, yield_pnl=y_add)
            Vm = Vm * (1 + r) + y_add
            Vc += c
            rec["V_end"] = Vm + Vc
            rec["net"] = rec["V_end"] - rec["V_start"]
            recs.append(rec)
        carry = Vm + Vc
    return None if upto is not None else recs


def make_capacity_coded(spec, mom, periods):
    """pe.make_capacity ("sep_idle") with idle momentum value counted after the collateral haircut."""
    starts = [p[0] for p in periods]

    def cap(d, e, S, closed):
        m = d[:7]
        if m < starts[0] or m > periods[-1][1]:
            return None
        cp = {}
        for t in closed:
            cp[t["exit_date"][:7]] = cp.get(t["exit_date"][:7], 0.0) + t["net"]
        st = pe.roll(spec, mom, periods, cp, upto=m)
        if st is None:
            return None
        capital = st["Vc"] + cp.get(m, 0.0)
        if (not mom.on(m)) and e <= mom.month_end.get(m, f"{m}-31"):
            capital += (1 - HAIRCUT) * st["Vm"] * (1 + mom.r(m))
        if capital <= 0:
            return None
        return capital, pe.RISK_FRAC * capital
    return cap


def main(variant):
    import pandas as pd
    cy = 0.0
    if variant == "coded":
        pe.roll = roll_coded
        pe.make_capacity = make_capacity_coded
        pe.three_year_periods = lambda: [("2023-11", "2026-09", pe.CAP)]
        cy = YIELD
    out = ns["evaluate"]("P5", "base", "conservative", 1.0, cy)
    pd.set_option("display.width", 220)
    y = out["years"]
    cols = [c for c in ("year", "trades", "wins", "win_pct", "mom_net", "con_net", "yield_pnl", "net", "end_value",
                        "pos_months", "worst_month_pct", "maxdd_month_end") if c in y.columns]
    print(f"=== P5 {variant}: calendar years, each on its own Rs2L ===")
    print(y[cols].to_string(index=False))
    w = out["w3"]
    print(f"\n=== P5 {variant}: last 3 years (Rs2L at 31-Oct-2023, compounding"
          f"{', no January restore' if variant == 'coded' else ', split restored each January'}) ===")
    for k in ("months", "trades", "wins", "win_pct", "mom_trades", "mom_wins", "condor_trades", "condor_wins",
              "pos_months", "pos_months_pct", "end_value", "cagr", "worst_month_pct", "worst_month", "maxdd_month_end",
              "maxdd_daily", "condor_skipped_margin"):
        print(f"  {k:22s} {w.get(k)}")
    tab = out["w3_table"]
    keep = ["month", "trades_closed", "winning_trades", "momentum_rs", "condor_rs", "cash_yield_rs", "net_rs",
            "running_value", "risk_on"]
    print(tab[keep].round(0).to_string(index=False))
    y.to_csv(os.path.join(HERE, f"years_{variant}.csv"), index=False)
    tab.to_csv(os.path.join(HERE, f"last3y_monthly_{variant}.csv"), index=False)
    pd.DataFrame([w]).to_csv(os.path.join(HERE, f"last3y_summary_{variant}.csv"), index=False)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "coded")
