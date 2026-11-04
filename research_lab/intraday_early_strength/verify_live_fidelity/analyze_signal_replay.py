"""
analyze_signal_replay.py -- score the live get_signals() picks from replay_signals.py with the
lab's own sim_trade (backtest exits/costs), so the only difference vs the backtest is WHICH
names the live code picked.  Also compares the live universe size with the backtest universe
per day.  OFFLINE; writes only into this folder.
"""
import os, sys, json, socket
def _b(*a, **k):
    raise RuntimeError("network blocked")
socket.socket.connect = _b
socket.create_connection = _b
HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
sys.path.insert(0, LAB)
import numpy as np
import pandas as pd
import early_strength_lab as L

CFG = L.parse_name("t1015_pc_all_k3_atr3_ratchet")


def main():
    data = L.Data()
    si = {s: i for i, s in enumerate(data.syms)}
    bt_uni = (data.pc > L.MIN_PRICE) & (data.med_to >= L.MIN_MED_TURNOVER)
    for var in ("asis", "ltp_open"):
        p = os.path.join(HERE, "signal_replay_%s.csv" % var)
        if not os.path.exists(p):
            continue
        df = pd.read_csv(p).fillna("")
        rows = []
        for _, r in df.iterrows():
            d = data.dates.index(r.date)
            live = [s for s in str(r.live_syms).split(",") if s]
            uni = json.load(open(os.path.join(HERE, "uni_%s.json" % r.date)))["symbols"]
            b = set(np.array(data.syms)[bt_uni[d]])
            net = 0.0
            for s in live:
                t = L.sim_trade(data, d, si[s], CFG)
                net += t["net"] if t else 0.0
            rows.append(dict(date=r.date, split=r.split, live_net=net, n_live=len(live),
                             uni_live=len(uni), uni_bt=len(b), uni_overlap=len(b & set(uni)),
                             same_order=bool(r.same_order), same_set=bool(r.same_set)))
        x = pd.DataFrame(rows)
        tr = pd.concat([pd.read_csv(os.path.join(LAB, "trades_IS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="IS"),
                        pd.read_csv(os.path.join(LAB, "trades_OOS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="OOS")])
        for sp in ("IS", "OOS"):
            xx = x[x.split == sp]
            print("%-8s %s days=%d same_order=%d same_set=%d | live picks net (backtest exits) %+.0f vs backtest %+.0f | "
                  "universe: live mean %.1f, backtest mean %.1f, overlap mean %.1f, days with any difference %d" % (
                      var, sp, len(xx), xx.same_order.sum(), xx.same_set.sum(), xx.live_net.sum(),
                      tr[tr.split == sp].net.sum(), xx.uni_live.mean(), xx.uni_bt.mean(), xx.uni_overlap.mean(),
                      int(((xx.uni_live != xx.uni_bt) | (xx.uni_overlap != xx.uni_bt)).sum())))
        x.to_csv(os.path.join(HERE, "signal_replay_scored_%s.csv" % var), index=False)


if __name__ == "__main__":
    main()
