"""
replay_noratchet.py -- mitigation check: with intraday_v2.USE_RATCHET=False (set in-memory in
this process only) the runner never moves a V2 stop, so the since-entry bar-extremes test is
correct.  Replays the lab's t1015_pc_all_k3_atr3 (no trail) trades through the live runner
code and compares.  OFFLINE; writes only into this folder.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import replay_exits as R          # module-level setup blocks sockets and stubs the feed
sys.path.insert(0, R.LAB)
import pandas as pd
import intraday_v2
import early_strength_lab as L

intraday_v2.USE_RATCHET = False


def main():
    data = L.Data()
    c = L.parse_name("t1015_pc_all_k3_atr3")
    tr = pd.concat([L.run(data, c, L.day_index(data, L.IS_RANGE)).assign(split="IS"),
                    L.run(data, c, L.day_index(data, L.OOS_RANGE)).assign(split="OOS")], ignore_index=True)
    out = []
    orig = R.runner._intrabar_extremes
    for v in ("live15_forming", "live15_done"):
        R.runner._intrabar_extremes = orig
        df = R.replay(tr, v)
        df.to_csv(os.path.join(HERE, "exit_replay_noratchet_%s.csv" % v), index=False)
        sm = R.summarize(df, "noratchet_" + v)
        out.append(sm)
        print(sm.to_string(index=False))
    pd.concat(out).to_csv(os.path.join(HERE, "exit_replay_noratchet_summary.csv"), index=False)


if __name__ == "__main__":
    main()
