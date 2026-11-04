"""
portfolio_engine.py -- Rs2L portfolios P1..P5 built from the momentum sleeve (monthly series) and the
BANKNIFTY condor sleeve (condor_engine.run with a margin-capacity callback).  ai_assisted: true

Rules: prereg.json.  Conventions:
  * months are 'YYYY-MM'; the momentum return of month m covers last trading day of m-1 -> last trading day of m
  * condor P&L is booked in the month of the trade's exit
  * a 'period' starts with a value split by the portfolio's target fractions; calendar runs start every period at
    Rs2L, the 3-year run carries value from one period (calendar year) to the next
"""
import numpy as np
import pandas as pd

import condor_engine as ce

CAP = 200_000.0
RISK_FRAC = 0.075
SPECS = {
    "P1": dict(fm=1.0, fc=0.0, kind="sep", name="Momentum only",
               short="100% momentum (10 stocks x ~Rs20k), cash when NIFTY < 200-day average"),
    "P2": dict(fm=0.0, fc=1.0, kind="sep", name="Condor only",
               short="Rs2L cash as margin for the VRP-gated BANKNIFTY iron condor"),
    "P3": dict(fm=0.5, fc=0.5, kind="sep", name="Half and half",
               short="Rs1L momentum (10 x ~Rs10k) + Rs1L cash as condor margin"),
    "P4": dict(fm=1.0, fc=0.0, kind="pot", name="Momentum + condors with idle cash",
               short="Rs2L momentum; in months the momentum book is in cash, that cash is condor margin"),
    "P5": dict(fm=0.5, fc=0.5, kind="sep_idle", name="Half and half + idle cash",
               short="Rs1L momentum + Rs1L cash as condor margin; in months the momentum half is in cash, "
                     "that cash is extra condor margin"),
}


def month_add(m, k=1):
    p = pd.Period(m, "M") + k
    return str(p)


def months_between(a, b):
    out, m = [], a
    while m <= b:
        out.append(m)
        m = month_add(m)
    return out


class Mom:
    """Momentum sleeve monthly series."""

    def __init__(self, mon, month_end, cost):
        mon = mon.copy()
        mon.index = mon.index.astype(str)
        self.mon = mon
        self.ret = mon["ret"].astype(float).to_dict()
        self.risk_on = {k: bool(v) for k, v in mon["risk_on"].items()}
        self.picks = mon["picks"].to_dict()
        self.winners = mon["winners"].to_dict()
        self.rebalance = mon["rebalance"].to_dict() if "rebalance" in mon else {}
        self.month_end = month_end
        self.cost = cost

    def r(self, m):
        return self.ret.get(m, 0.0)

    def on(self, m):
        return self.risk_on.get(m, True)


def calendar_periods(first=2021, last=2026, last_month="2026-09"):
    out = []
    for y in range(first, last + 1):
        b = f"{y}-12" if y < last else last_month
        out.append((f"{y}-01", b, CAP))
    return out


def three_year_periods():
    return [("2023-11", "2023-12", CAP), ("2024-01", "2024-12", None), ("2025-01", "2025-12", None),
            ("2026-01", "2026-09", None)]


def roll(spec, mom, periods, cpnl, upto=None, cash_yield=0.0):
    """Month-by-month values. cpnl: dict month -> condor P&L booked that month.
    Returns list of month records; stops before month `upto` (returning state at its start) if given."""
    recs = []
    carry = None
    kind, fm, fc = spec["kind"], spec["fm"], spec["fc"]
    for (a, b, v0) in periods:
        V0 = v0 if v0 is not None else carry
        Vm, Vc = fm * V0, fc * V0
        for m in months_between(a, b):
            if upto is not None and m == upto:
                return dict(Vm=Vm, Vc=Vc, period=(a, b), V0=V0, month=m)
            r = mom.r(m) if fm > 0 else 0.0
            on = mom.on(m)
            c = cpnl.get(m, 0.0)
            idle = (Vc if kind != "pot" else 0.0) + (0.0 if (on and fm > 0) else Vm)
            y_add = cash_yield / 12.0 * idle
            rec = dict(month=m, period=a, V_start=Vm + Vc, Vm_start=Vm, Vc_start=Vc, risk_on=on if fm > 0 else None,
                       mom_ret=r, mom_pnl=Vm * r, con_pnl=c, yield_pnl=y_add)
            Vm = Vm * (1 + r)
            if kind == "pot":
                Vm += c + y_add
            else:
                Vc += c + y_add
            rec["V_end"] = Vm + Vc
            rec["net"] = rec["V_end"] - rec["V_start"]
            recs.append(rec)
        carry = Vm + Vc
    if upto is not None:
        return None
    return recs


def make_capacity(spec, mom, periods):
    """Callback for condor_engine.run: (d, e, S, closed) -> (margin_capital, risk_target) or None."""
    kind = spec["kind"]
    starts = [p[0] for p in periods]

    def cap(d, e, S, closed):
        m = d[:7]
        if m < starts[0] or m > periods[-1][1]:
            return None
        cp = {}
        for t in closed:
            mm = t["exit_date"][:7]
            cp[mm] = cp.get(mm, 0.0) + t["net"]
        st = roll(spec, mom, periods, cp, upto=m)
        if st is None:
            return None
        sofar = cp.get(m, 0.0)
        on = mom.on(m)
        me = mom.month_end.get(m, f"{m}-31")
        if kind == "pot":
            if on or e > me:
                return None
            capital = st["Vm"] * (1 + mom.r(m)) + sofar
        else:
            capital = st["Vc"] + sofar
            if kind == "sep_idle" and (not on) and e <= me:
                capital += st["Vm"] * (1 + mom.r(m))
            if capital <= 0:
                return None
        return capital, RISK_FRAC * capital
    return cap


def condor_run(data, spec, mom, periods, date_from, date_to, margin_model="conservative", slippage=1.0,
               keep_daily=True):
    if spec["fc"] == 0 and spec["kind"] != "pot":
        return pd.DataFrame(), pd.DataFrame(), None
    capf = make_capacity(spec, mom, periods)
    return ce.run(data, date_from, date_to, slippage=slippage, lot_mode="real", settle_src="fsp", vol_screen=True,
                  ex_stt=True, capacity_fn=capf, margin_model=margin_model, keep_daily=keep_daily)


def cpnl_by_month(tr, a=None, b=None):
    if tr is None or len(tr) == 0:
        return {}
    t = tr.copy()
    t["m"] = t["exit_date"].str[:7]
    if a is not None:
        t = t[(t["m"] >= a) & (t["m"] <= b)]
    return t.groupby("m")["net"].sum().to_dict()


def mom_trades_in(trm, cost, a_date, b_date, rebase_col=None):
    """Momentum round trips with exit date in [a_date, b_date] (Timestamps). Net win after costs."""
    if trm is None or len(trm) == 0:
        return pd.DataFrame(columns=["symbol", "entry", "exit", "ret", "net_ret", "win"])
    t = trm[(trm["exit"] >= a_date) & (trm["exit"] <= b_date)].copy()
    r = t["ret"].astype(float)
    if rebase_col is not None and rebase_col in t:
        r = t[rebase_col].where(t[rebase_col].notna(), r)
    t["ret_used"] = r
    t["net_ret"] = (1 + r) * (1 - cost) / (1 + cost) - 1
    t["win"] = t["net_ret"] > 0
    return t


def daily_values(spec, mom, recs, dly, cdaily, run_first_date):
    """Daily portfolio value for the months in recs. dly: momentum daily equity (relative, may be None);
    cdaily: condor daily DataFrame (date, realized, open_mtm) or None."""
    if not recs:
        return pd.Series(dtype=float)
    kind = spec["kind"]
    rec_by_m = {r["month"]: r for r in recs}
    dates = set()
    if dly is not None:
        dates |= set(dly.index)
    if cdaily is not None:
        dates |= set(pd.to_datetime(cdaily["date"]))
    m0, m1 = recs[0]["month"], recs[-1]["month"]
    lo = pd.Timestamp(run_first_date)
    hi = pd.Period(m1, "M").end_time
    dates = sorted(x for x in dates if lo <= x <= hi and m0 <= str(x.to_period("M")) <= m1)
    if cdaily is not None:
        cd = cdaily.copy()
        cd["date"] = pd.to_datetime(cd["date"])
        cd = cd.set_index("date")
        cd["m"] = cd.index.to_period("M").astype(str)
        cd["real_cum_m"] = cd.groupby("m")["realized"].cumsum()
        cd = cd.reindex(dates).ffill()
        # a carried-forward row from an earlier month must not leak realized P&L into a new month
        cd["m_now"] = [str(x.to_period("M")) for x in cd.index]
        cd.loc[cd["m"] != cd["m_now"], "real_cum_m"] = 0.0
    out = []
    for t in dates:
        m = str(t.to_period("M"))
        r = rec_by_m[m]
        # momentum part
        mv = r["Vm_start"]
        if r["Vm_start"] > 0 and dly is not None and r["risk_on"] is not False:
            ed = pd.Timestamp(mom.rebalance.get(m)) if m in mom.rebalance else None
            if ed is not None and ed in dly.index:
                sub = dly.loc[:t]
                mv = r["Vm_start"] * float(sub.iloc[-1]) / float(dly.loc[ed])
        elif r["Vm_start"] > 0:
            mv = r["Vm_start"] * (1 + r["mom_ret"])        # cash month: value after the sell cost
        cv = r["Vc_start"]
        if cdaily is not None:
            row = cd.loc[t]
            cv = cv + float(row["real_cum_m"] if np.isfinite(row["real_cum_m"]) else 0.0) + \
                float(row["open_mtm"] if np.isfinite(row["open_mtm"]) else 0.0)
        out.append((t, mv + cv))
    s = pd.Series(dict(out)).sort_index()
    return s


def maxdd(values, start_value):
    if len(values) == 0:
        return 0.0
    s = pd.concat([pd.Series([start_value]), pd.Series(np.asarray(values, float))], ignore_index=True)
    return float((s / s.cummax() - 1).min())
