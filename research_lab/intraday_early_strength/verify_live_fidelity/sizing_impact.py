"""
sizing_impact.py -- re-price the backtest trades with the LIVE sizing rule from
intraday_paper_runner._build_plan_v2 (shares = min(1% of initial capital / risk-per-share,
33% of initial capital / price, cash / price), entries in rank order deducting cash), using
the real pool state (initial 2,00,000; cash 1,68,938.95 read from the live DB read-only).
Exits are either the backtest's or the live-replay's (exit_replay_live15_forming.csv).
OFFLINE, read-only; writes only into this folder.
"""
import os, sys, sqlite3
HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
import pandas as pd
from intraday_paper_engine import calculate_intraday_charges

SLIP = 0.0003
con = sqlite3.connect("file:/root/Bismoy_new/bismoy/intraday_paper_trading.db?mode=ro", uri=True)
CASH0 = float(con.execute("SELECT cash FROM id_portfolio WHERE id=1").fetchone()[0])
INIT = float(con.execute("SELECT value FROM id_settings WHERE key='initial_capital'").fetchone()[0])
con.close()


def net_of(entry, exit_, shares):
    if shares < 1:
        return 0.0
    ef, xf = entry * (1 + SLIP), exit_ * (1 - SLIP)
    return shares * (xf - ef) - calculate_intraday_charges(ef, xf, shares)["total"]


def live_shares(entry, stop, cash, init=INIT, risk_pct=0.01, max_pos=0.33):
    rps = entry - stop
    return max(0, min(int(init * risk_pct / rps), int(init * max_pos / entry), int(cash / entry)))


def pf(x):
    p, n = x[x > 0].sum(), -x[x < 0].sum()
    return round(p / n, 3) if n > 0 else float("inf")


def run(tr, exit_col, cash_mode):
    out = []
    cash_carry = CASH0
    for day, g in tr.groupby("date", sort=True):
        cash = CASH0 if cash_mode == "static" else (INIT if cash_mode == "full" else cash_carry)
        day_net = 0.0
        for _, r in g.iterrows():                      # CSV row order == rank order
            sh = live_shares(r.entry, r.stop0, cash)
            cash -= sh * r.entry
            n = net_of(r.entry, r[exit_col], sh)
            day_net += n
            out.append(dict(split=r.split, date=day, sym=r.sym, bt_shares=r.shares, live_shares=sh,
                            bt_notional=r.shares * r.entry, live_notional=sh * r.entry, live_net=n,
                            bt_net_same_exit=net_of(r.entry, r[exit_col], int(r.shares))))
        cash_carry += day_net
    return pd.DataFrame(out)


def main():
    tr = pd.concat([pd.read_csv(os.path.join(LAB, "trades_IS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="IS"),
                    pd.read_csv(os.path.join(LAB, "trades_OOS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="OOS")],
                   ignore_index=True)
    ex = pd.read_csv(os.path.join(HERE, "exit_replay_live15_forming.csv"))
    tr["live_exit"] = ex["live_exit"].values
    assert (ex.sym.values == tr.sym.values).all()
    tr["rank"] = tr.groupby("date").cumcount()
    print("pool: initial %.0f cash %.2f" % (INIT, CASH0))
    res = []
    for exit_col in ("exit", "live_exit"):
        for cash_mode in ("full", "static", "carry"):
            d = run(tr, exit_col, cash_mode)
            for sp in ("IS", "OOS", "ALL"):
                x = d if sp == "ALL" else d[d.split == sp]
                res.append(dict(exits=exit_col, cash=cash_mode, split=sp, n=len(x),
                                net_bt_sizing=round(x.bt_net_same_exit.sum()), pf_bt_sizing=pf(x.bt_net_same_exit),
                                net_live_sizing=round(x.live_net.sum()), pf_live_sizing=pf(x.live_net),
                                avg_notional_live=round(x.live_notional.mean()),
                                frac_undersized=round((x.live_notional < 0.95 * x.bt_notional).mean(), 3)))
            if exit_col == "exit" and cash_mode == "static":
                d["rank"] = tr["rank"].values
                print("avg live notional by rank (static cash):",
                      d.groupby("rank").live_notional.mean().round().to_dict(),
                      " bt:", d.groupby("rank").bt_notional.mean().round().to_dict())
                print("bt net by rank:", d.groupby("rank").bt_net_same_exit.sum().round().to_dict(),
                      " live-sized net by rank:", d.groupby("rank").live_net.sum().round().to_dict())
    r = pd.DataFrame(res)
    r.to_csv(os.path.join(HERE, "sizing_impact.csv"), index=False)
    print(r.to_string(index=False))


if __name__ == "__main__":
    main()
