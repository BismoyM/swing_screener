"""
grid_is.py -- IS-only grid, staged exactly as in PREREGISTRATION.txt. Every config evaluated
is appended to configs_tried.csv (the honest count). Never touches fresh data.

  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 grid_is.py --stage A|B|C
"""
import os
import json
import argparse
import pandas as pd
import common as C

LOG = os.path.join(C.HERE, "configs_tried.csv")
STEP = {"open": 0.1, "twap": 0.05}
STOPS = [0.25, 0.35, 0.5, 0.75, 1.0]


def load():
    nifty = C.load_is_nifty()
    days = sorted(set(nifty.index.normalize()))
    feats = C.daily_features(days)
    arr = [(d, C.day_arrays(nifty[nifty.index.normalize() == d])) for d in days]
    return arr, feats


def evaluate(arr, feats, cfg, stage):
    t1 = C.run(arr, feats, cfg)
    t2 = C.run(arr, feats, cfg, slip=2 * C.SLIP)
    s = C.stats(t1)
    s2 = C.stats(t2)
    row = {"stage": stage, "name": C.cfg_name(cfg), "cfg": json.dumps(cfg, sort_keys=True),
           "trades": s["trades"], "win%": s.get("win%"), "pf": s.get("pf"), "net": s["net"],
           "gross": s.get("gross"), "gross_bp": s.get("gross_bp"), "net_2xslip": s2["net"],
           "net_ex_top3": s.get("net_ex_top3"), "months_pos": s.get("months_pos"),
           "months": s.get("months"), "per_day_t": s.get("per_day_t"), "maxdd": s.get("maxdd"),
           "reasons": json.dumps(s.get("reasons", {}))}
    row["is_pass"] = bool(row["net"] > 0 and (row["pf"] or 0) > 1.10 and row["trades"] >= 60
                          and (row["months_pos"] or 0) >= 4 and row["net_2xslip"] > 0
                          and (row["net_ex_top3"] or -1) > 0)
    return row


def log_rows(rows):
    df = pd.DataFrame(rows)
    old = pd.read_csv(LOG) if os.path.exists(LOG) else pd.DataFrame()
    allr = pd.concat([old, df], ignore_index=True)
    allr = allr.drop_duplicates(subset=["cfg"], keep="first")
    allr.to_csv(LOG, index=False)
    return allr


def show(rows):
    cols = ["stage", "name", "trades", "win%", "pf", "net", "gross", "gross_bp", "net_2xslip",
            "net_ex_top3", "months_pos", "per_day_t", "is_pass"]
    with pd.option_context("display.width", 250, "display.max_columns", 30, "display.max_colwidth", 60):
        print(pd.DataFrame(rows)[cols].to_string(index=False))


def base(sig, k, trend):
    return {"sig": sig, "k": k, "trend": trend, "w0": "10:55", "w1": "13:55",
            "stop_k": 0.5, "tgt": "none", "max_trades": 1}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["A", "B", "C"], required=True)
    a = ap.parse_args()
    arr, feats = load()
    done = pd.read_csv(LOG) if os.path.exists(LOG) else pd.DataFrame(columns=["cfg"])
    done_cfgs = set(done["cfg"]) if len(done) else set()
    rows = []
    if a.stage == "A":
        cfgs = [base("open", k, tr) for k in (0.2, 0.3, 0.4) for tr in (False, True)] + \
               [base("twap", k, tr) for k in (0.10, 0.15, 0.20) for tr in (False, True)]
        rows = [evaluate(arr, feats, c, "A") for c in cfgs]
        allr = log_rows(rows)
        show(rows)
        A = allr[allr.stage == "A"]
        elig = A[A.trades >= 60]
        pick = (elig if len(elig) else A).sort_values("net", ascending=False).iloc[0]
        print("\nA* (max IS net with >=60 trades):", pick["name"], pick["cfg"])
        json.dump(json.loads(pick["cfg"]), open(os.path.join(C.HERE, "pick_A.json"), "w"))
    elif a.stage == "B":
        Astar = json.load(open(os.path.join(C.HERE, "pick_A.json")))
        cfgs = []
        for sk in (0.35, 0.5, 0.75):
            for tg in ("none", "twap", "R"):
                c = dict(Astar, stop_k=sk, tgt=tg)
                if tg == "R":
                    c["R"] = 1.0
                if json.dumps(c, sort_keys=True) not in done_cfgs:
                    cfgs.append(c)
        rows = [evaluate(arr, feats, c, "B") for c in cfgs]
        allr = log_rows(rows)
        show(rows)
        AB = allr[allr.stage.isin(["A", "B"])]
        ok = AB[AB.is_pass.astype(bool)]
        if len(ok):
            pick = ok.sort_values("net", ascending=False).iloc[0]
            print("\nB* (max IS net among configs passing ALL IS criteria):", pick["name"])
        else:
            pick = AB[AB.trades >= 60].sort_values("net", ascending=False).iloc[0]
            print("\nNO config passes all IS criteria; B* = max net with >= 60 trades (IS FAIL):", pick["name"])
        print(pick["cfg"])
        json.dump(json.loads(pick["cfg"]), open(os.path.join(C.HERE, "pick_B.json"), "w"))
    else:
        B = json.load(open(os.path.join(C.HERE, "pick_B.json")))
        neigh = []
        st = STEP[B["sig"]]
        for dk in (-st, st):
            k = round(B["k"] + dk, 3)
            if k > 0:
                neigh.append(dict(B, k=k))
        si = STOPS.index(B["stop_k"])
        for j in (si - 1, si + 1):
            if 0 <= j < len(STOPS):
                neigh.append(dict(B, stop_k=STOPS[j]))
        hhmm = lambda m: f"{m // 60:02d}:{m % 60:02d}"
        neigh.append(dict(B, w0=hhmm(C.hm(B["w0"]) - 30)))
        neigh.append(dict(B, w0=hhmm(C.hm(B["w0"]) + 30)))
        neigh.append(dict(B, w1=hhmm(C.hm(B["w1"]) - 30)))
        neigh.append(dict(B, w1=hhmm(C.hm(B["w1"]) + 30)))
        for tg in ("none", "twap", "R"):
            if tg != B["tgt"]:
                c = dict(B, tgt=tg)
                c.pop("R", None)
                if tg == "R":
                    c["R"] = 1.0
                neigh.append(c)
        rows = []
        for c in neigh:
            key = json.dumps(c, sort_keys=True)
            if key in done_cfgs:
                r = done[done.cfg == key].iloc[0].to_dict()
                r["stage"] = f"C(from {r['stage']})"
                rows.append(r)
            else:
                rows.append(evaluate(arr, feats, c, "C"))
        log_rows([r for r in rows if r["stage"] == "C"])
        show(rows)
        allpos = all(r["net"] > 0 for r in rows)
        print(f"\nPlateau ({len(rows)} one-step neighbours of {C.cfg_name(B)}): "
              f"{'ALL net-positive' if allpos else 'NOT all net-positive'}; "
              f"positive {sum(r['net'] > 0 for r in rows)}/{len(rows)}")
        pd.DataFrame(rows).to_csv(os.path.join(C.HERE, "plateau.csv"), index=False)
    print(f"\nconfigs tried so far: {len(pd.read_csv(LOG))}")


if __name__ == "__main__":
    main()
