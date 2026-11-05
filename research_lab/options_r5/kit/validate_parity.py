"""
validate_parity.py -- validation (c): put-call-parity residual distribution for 5 liquid stocks
(the top 5 by option premium turnover over 2021-26 among stocks), on the front and next monthly
contracts.  residual = (C - P + K disc) / PCP-spot - 1 per strike quoted on both sides.  Also: the
implied carry of the PCP forward against the PUBLISHED spot (2024+), a check of the forward itself.
No P&L.

ai_assisted: true
"""
import os
import sys

import numpy as np
import pandas as pd

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import optkit as ok                                          # noqa: E402

OUT = os.path.join(KIT, "validation")


def main():
    os.makedirs(OUT, exist_ok=True)
    t = ok._turnover_frame()
    stocks = [s for s in t.columns if s not in ok.INDICES]
    top = t[stocks].fillna(0).mean().sort_values(ascending=False).head(5).index.tolist()
    lines = ["VALIDATION (c): put-call-parity residuals, 5 most liquid stock option chains", "ai_assisted: true",
             f"symbols (top 5 by mean option premium turnover 2021-26): {top}", "",
             "residual per strike = (C - P + K disc) / PCP spot - 1 (both sides quoted, settle > 0, OI > 0);",
             "PCP spot = median over the <= 5 strikes with smallest |C-P| traded on both sides (bmc rule);",
             "screen: |residual| <= 1%.  Front/next monthly contracts, days with >= 5 sessions to expiry.", ""]
    rows = []
    carry = []
    for sym in top:
        c = ok.clean_chain(sym, columns=["d", "e", "K", "o", "settle", "vol", "fwd", "s_pcp", "nsess", "dte",
                                         "pcp_dev", "has_pair", "pcp_ok", "monthly", "noarb"])
        f = ok.load_features(sym)[["date", "front", "next", "spot_raw", "spot_src"]]
        fr = c.merge(f, left_on="d", right_on="date")
        fr = fr[((fr["e"] == fr["front"]) | (fr["e"] == fr["next"])) & fr["has_pair"] & (fr["nsess"] >= 5)]
        ce = fr[fr["o"] == 0][["d", "e", "K", "vol", "pcp_dev", "fwd", "s_pcp", "spot_raw", "spot_src", "dte", "front"]]
        pe = fr[fr["o"] == 1][["d", "e", "K", "vol"]]
        pr = ce.merge(pe, on=["d", "e", "K"], suffixes=("_c", "_p"))
        pr["absdev"] = pr["pcp_dev"].abs()
        pr["era"] = np.where(pr["d"] < "2024-01-01", "2021-23", "2024-26")
        pr["liq"] = np.where((pr["vol_c"] > 0) & (pr["vol_p"] > 0), "both traded", "one/none traded")
        pr["mny"] = pd.cut(np.abs(np.log(pr["K"] / pr["fwd"])), [0, 0.02, 0.05, 0.10, 0.20, 9],
                           labels=["<2%", "2-5%", "5-10%", "10-20%", ">20%"], include_lowest=True)
        pr["which"] = np.where(pr["e"] == pr["front"], "front", "next")
        pr["sym"] = sym
        rows.append(pr[["sym", "era", "liq", "mny", "which", "absdev", "pcp_dev"]])
        g = fr.drop_duplicates(["d", "e"])
        g = g[(g["spot_src"] == "published") & (g["e"] == g["front"]) & (g["dte"] >= 7)]
        if len(g):
            T = g["dte"] / 365.0
            carry.append(pd.DataFrame({"sym": sym, "carry": np.log(g["fwd"] / g["spot_raw"]) / T,
                                       "spcp_vs_spot": g["s_pcp"] / g["spot_raw"] - 1}))
        del c, fr, pr
    r = pd.concat(rows, ignore_index=True)

    def q(s):
        return pd.Series({"n": len(s), "p50": s.quantile(.5), "p90": s.quantile(.9), "p95": s.quantile(.95),
                          "p99": s.quantile(.99), "fail_gt_1pct": (s > 0.01).mean()})
    pd.set_option("display.width", 200)
    for by in (["sym"], ["sym", "era"], ["liq"], ["mny"], ["which"], ["era", "liq"]):
        tab = r.groupby(by, observed=True)["absdev"].apply(q).unstack()
        tab[["p50", "p90", "p95", "p99"]] = (tab[["p50", "p90", "p95", "p99"]] * 100).round(3)
        tab["fail_gt_1pct"] = (tab["fail_gt_1pct"] * 100).round(2)
        tab["n"] = tab["n"].astype(int)
        lines.append(f"|residual| in % of spot, by {by}:")
        lines.append(tab.to_string())
        lines.append("")
    lines.append(f"signed residual mean {r['pcp_dev'].mean() * 100:.4f}% (median {r['pcp_dev'].median() * 100:.4f}%) "
                 "-- by construction centred on the near-ATM strikes")
    if carry:
        cr = pd.concat(carry)
        lines.append("")
        lines.append("PCP forward vs PUBLISHED spot (2024+, front monthly, >= 7 calendar days to expiry):")
        lines.append("  annualised carry ln(F/S)/T (r - dividend yield; r = 6.5% is assumed for discounting):")
        lines.append((cr.groupby("sym")["carry"].describe(percentiles=[.05, .5, .95])[["count", "5%", "50%", "95%"]]
                      * [1, 100, 100, 100]).round(2).to_string())
        lines.append("  PCP spot / published spot - 1 (%):")
        lines.append((cr.groupby("sym")["spcp_vs_spot"].describe(percentiles=[.05, .5, .95])[["5%", "50%", "95%"]]
                      * 100).round(3).to_string())
    txt = "\n".join(lines)
    with open(os.path.join(OUT, "parity_validation.txt"), "w") as fh:
        fh.write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
