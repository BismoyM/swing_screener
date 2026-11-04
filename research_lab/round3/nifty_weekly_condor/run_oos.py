"""
run_oos.py -- the ONE out-of-sample run for the IS pick (pick.json), plus the registered sensitivities.

ai_assisted: true

OOS = cycles with expiry 2024-01-04..2026-09-15.  Writes:
  trades.csv   the pick's trades 2021-01..2026-09 (IS + OOS, base costs, Rs2L sizing)
  monthly.csv  net by exit month, all months 2021-01..2026-09 (zero-trade months included)
  oos_result.json  IS/OOS/yearly stats + sensitivities (2% slippage, one-day delay)

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/round3/nifty_weekly_condor/run_oos.py
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nengine as ne  # noqa: E402

YEARS_ALL = ["2021", "2022", "2023", "2024", "2025", "2026"]
CAPITAL = 200_000.0


def summary(t, years):
    s = ne.stats(t, years)
    s["return_pct"] = round(100.0 * s["net"] / CAPITAL, 1)
    return s


def yearly(t):
    rows = []
    for y in YEARS_ALL:
        sub = t[t.exit_date.str[:4] == y]
        net = float(sub.net.sum()) if len(sub) else 0.0
        m = sub.groupby(sub.exit_date.str[:7]).net.sum() if len(sub) else pd.Series(dtype=float)
        rows.append(dict(year=y, trades=int(len(sub)),
                         win=round(100.0 * (sub.net > 0).mean(), 1) if len(sub) else 0.0,
                         net=net, end_value_on_2L=CAPITAL + net,
                         months_traded=int(len(m)), months_pos=int((m > 0).sum()),
                         worst_trade=float(sub.net.min()) if len(sub) else 0.0,
                         note=("partial: Jan-Sep 2026 (data ends 2026-09-18)" if y == "2026" else
                               ("first cycle 2021-01-14" if y == "2021" else ""))))
    return pd.DataFrame(rows)


def main():
    with open(os.path.join(HERE, "pick.json")) as fh:
        pk = json.load(fh)
    cfg = pk["cfg"]
    print(f"PICK: {pk['name']}  [{pk['status']}]")
    E = ne.Engine()

    t_is = E.run(cfg, *ne.IS_EXP)
    t_oos, sk_oos = E.run(cfg, *ne.OOS_EXP, log_skips=True)          # <- the single OOS run
    res = dict(pick=pk["name"], status=pk["status"], cfg=cfg)
    res["IS"] = summary(t_is, ["2021", "2022", "2023"])
    res["OOS"] = summary(t_oos, ["2024", "2025", "2026"])
    print("IS :", {k: res["IS"][k] for k in ("trades", "win", "pf", "net", "maxdd", "worst_month")})
    print("OOS:", {k: res["OOS"][k] for k in ("trades", "win", "pf", "net", "maxdd", "worst_month")})
    print("OOS skips:", sk_oos.reason.value_counts().to_dict())

    # ---- registered sensitivities
    sens = {}
    for label, upd in (("slip2", dict(slip=2.0)), ("lag1", dict(lag=1))):
        c = dict(cfg); c.update(upd)
        a = E.run(c, *ne.IS_EXP)
        b = E.run(c, *ne.OOS_EXP)
        sens[label] = dict(IS=summary(a, ["2021", "2022", "2023"]), OOS=summary(b, ["2024", "2025", "2026"]))
        print(f"{label:6s} IS n={sens[label]['IS']['trades']} win={sens[label]['IS']['win']} "
              f"pf={sens[label]['IS']['pf']} net={sens[label]['IS']['net']:,.0f} | OOS n={sens[label]['OOS']['trades']} "
              f"win={sens[label]['OOS']['win']} pf={sens[label]['OOS']['pf']} net={sens[label]['OOS']['net']:,.0f}")
    res["sensitivities"] = sens

    # ---- full trade list + monthly + yearly
    t_is = t_is.assign(period="IS")
    t_oos = t_oos.assign(period="OOS")
    full = pd.concat([t_is, t_oos], ignore_index=True).sort_values("entry_date")
    first = ["entry_date", "exit_date", "lots", "net", "reason", "period", "expiry", "signal_date"]
    full = full[first + [c for c in full.columns if c not in first]]
    full.to_csv(os.path.join(HERE, "trades.csv"), index=False)

    months = pd.period_range("2021-01", "2026-09", freq="M").astype(str)
    m = full.groupby(full.exit_date.str[:7]).agg(trades=("net", "size"), wins=("net", lambda s: int((s > 0).sum())),
                                                  net=("net", "sum"))
    m = m.reindex(months).fillna(0)
    m["trades"] = m.trades.astype(int); m["wins"] = m.wins.astype(int)
    m["cum_net"] = m.net.cumsum()
    m.index.name = "month"
    m.to_csv(os.path.join(HERE, "monthly.csv"))
    yr = yearly(full)
    res["yearly"] = yr.to_dict(orient="records")
    print(yr.to_string(index=False))

    # months positive among months with a closed trade, and over all calendar months
    traded = m[m.trades > 0]
    res["months"] = dict(
        IS_months_pos_pct_traded=round(100 * (traded.loc[traded.index < "2024-01", "net"] > 0).mean(), 1),
        OOS_months_pos_pct_traded=round(100 * (traded.loc[traded.index >= "2024-01", "net"] > 0).mean(), 1),
        IS_months_pos_pct_all=round(100 * (m.loc[m.index < "2024-01", "net"] > 0).mean(), 1),
        OOS_months_pos_pct_all=round(100 * (m.loc[m.index >= "2024-01", "net"] > 0).mean(), 1))
    # margin and overlap check
    full["entry_date"] = full["entry_date"].astype(str)
    overlap = 0
    srt = full.sort_values("entry_date").reset_index(drop=True)
    for i in range(1, len(srt)):
        if srt.loc[i, "entry_date"] < srt.loc[i - 1, "exit_date"]:
            overlap += 1
    res["capital"] = dict(max_margin_est=float(full.margin_est_rs.max()),
                          median_margin_est=float(full.margin_est_rs.median()),
                          max_loss_rs_max=float(full.max_loss_rs.max()),
                          median_max_loss_rs=float(full.max_loss_rs.median()),
                          overlapping_positions=overlap,
                          lots_by_year=full.groupby(full.exit_date.str[:4]).lots.agg(["min", "median", "max"]).to_dict(orient="index"),
                          min_entry_leg_volume_lots=float(full.min_entry_vol_lots.min()))
    with open(os.path.join(HERE, "oos_result.json"), "w") as fh:
        json.dump(res, fh, indent=2, default=float)
    print(json.dumps(res["months"]), json.dumps(res["capital"], default=float))


if __name__ == "__main__":
    main()
