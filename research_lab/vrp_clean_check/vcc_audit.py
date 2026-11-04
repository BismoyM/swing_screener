"""
vcc_audit.py -- per-entry audit of the ORIGINAL engine's trades against the cleaned chain.

ai_assisted: true

For every original entry (raw replica == vrp_backtest.simulate, verified in vcc_run.py):
  * ATM: the strike the original used, its CE/PE prints, volume, PCP deviation, no-arb flag;
    original IV/VRP vs the CLEAN ATM IV/VRP -> does the 5-pt gate still pass?
  * legs: each print's volume / PCP / no-arb flag and a smile-consistent fair price
    (IV interpolated from clean, traded OTM neighbours) -> credit as used vs credit with
    every non-clean leg replaced by its fair price.
  * exit: stop marks clean?  expiry settled at panel close vs FSP.
Classification
  GATE_BAD_PRINT   : the original ATM IV used a print failing PCP (>1%) or no-arb, AND the
                     clean gate fails (clean VRP < gate or no clean ATM)  -> gate depended on it
  GATE_ILLIQUID    : ATM print had volume 0 (theoretical settle) AND the clean gate fails
  CREDIT_BAD_PRINT : >= 1 entry leg fails PCP (>1%) or no-arb
  CREDIT_ILLIQUID  : >= 1 entry leg had volume 0 (theoretical settle, not a fill)
"""
import math

import numpy as np
import pandas as pd

import vcc_lib as L


def _leg_tag(k, o, s):
    return f"{'S' if s < 0 else 'L'}{'C' if o == 0 else 'P'}{k:g}"


def audit(D, detail, vrp_min=0.05, slip=1.0):
    rows = []
    for dd in detail:
        rec, pos = dd["rec"], dd["pos"]
        d, e = pos["entry_date"], pos["expiry"]
        S = float(D.spot[d])
        T = max(L.dte(d, e), 1) / 365.0
        rv = pos["rv"]
        r = dict(entry_date=d, expiry=e, exit_date=rec["exit_date"], reason=rec["reason"],
                 net=rec["net"], spot=round(S, 1), dte=L.dte(d, e), rv=round(rv, 4),
                 iv_orig=round(pos["iv"], 4), vrp_orig=round(pos["vrp"], 4))
        c = D.clean(d, e)
        r["pcp_fwd_vs_spot_pct"] = round(100 * (c["F"] / S - 1), 3) if np.isfinite(c["F"]) else np.nan
        # ---------------- ATM
        ka = pos["atm_k"]
        r["atm_k"] = ka
        atm_bad, atm_illiq = [], []
        for o, ot in ((0, "CE"), (1, "PE")):
            f = D.flags(d, e, ka, o)
            r[f"atm_{ot}_px"] = f["px"]
            r[f"atm_{ot}_vol"] = f["vol"]
            r[f"atm_{ot}_pcpdev_pct"] = round(100 * f["pcp_dev"], 3)
            r[f"atm_{ot}_noarb"] = f["noarb"]
            if not (f["noarb"] and f["pcp"]):
                atm_bad.append(ot)
            if f["vol"] <= 0:
                atm_illiq.append(ot)
        a = D.atm_clean(d, e, S, T)
        if a is None:
            r["iv_clean"], r["atm_k_clean"], r["vrp_clean"] = np.nan, np.nan, np.nan
            gate_clean = False
        else:
            r["iv_clean"], r["atm_k_clean"] = round(a[0], 4), a[1]
            r["vrp_clean"] = round(a[0] - rv, 4)
            gate_clean = (a[0] - rv) >= vrp_min
        r["gate_clean_pass"] = gate_clean
        r["atm_bad"] = ",".join(atm_bad)
        r["atm_untraded"] = ",".join(atm_illiq)
        # ---------------- legs
        bad, illiq, notes = [], [], []
        credit_used, credit_fair = 0.0, 0.0
        for k, o, s, px in pos["legs"]:
            f = D.flags(d, e, k, o)
            fair, fiv = D.fair_px(d, e, k, o)
            tag = _leg_tag(k, o, s)
            good = f["noarb"] and f["pcp"] and f["vol"] > 0
            if not (f["noarb"] and f["pcp"]):
                bad.append(tag)
            if f["vol"] <= 0:
                illiq.append(tag)
            use_fair = (not good) and fair is not None
            p2 = fair if use_fair else px
            credit_used += -s * L.apply_slippage(px, slip, "SELL" if s < 0 else "BUY")
            credit_fair += -s * L.apply_slippage(p2, slip, "SELL" if s < 0 else "BUY")
            notes.append(f"{tag}:{px:.2f}(v{f['vol']:.0f},pcp{100*f['pcp_dev']:+.2f}%,"
                         f"{'ok' if f['noarb'] else 'ARB'},fair{(fair if fair is not None else float('nan')):.2f})")
        r["legs"] = " ".join(notes)
        r["legs_bad"] = ",".join(bad)
        r["legs_untraded"] = ",".join(illiq)
        r["credit_used"] = round(credit_used, 2)
        r["credit_fair"] = round(credit_fair, 2)
        r["credit_infl_pct"] = round(100 * (credit_used / credit_fair - 1), 1) if credit_fair > 0 else np.nan
        # ---------------- exit
        if rec["reason"] == "expiry":
            ST_p = D.spot.get(e)
            ST_f = D.fsp.get(e)
            r["settle_panel"] = round(ST_p, 2) if ST_p else np.nan
            r["settle_fsp"] = round(ST_f, 2) if ST_f else np.nan
            if ST_p and ST_f:
                u = pos["units"]
                dp = 0.0
                for k, o, s, px in pos["legs"]:
                    xp = L._intrinsic(k, o, ST_p)
                    xf = L._intrinsic(k, o, ST_f)
                    side = "BUY" if s < 0 else "SELL"
                    dp += s * u * (L.apply_slippage(xf, slip, side) - L.apply_slippage(xp, slip, side))
                r["fsp_minus_panel_pnl"] = round(dp, 0)
        else:
            stop_flags = []
            for k, o, s, px in pos["legs"]:
                f = D.flags(rec["exit_date"], e, k, o)
                stop_flags.append("ok" if (f and f["mark_ok"]) else "BAD")
            r["stop_marks"] = ",".join(stop_flags)
        cats = []
        if atm_bad and not gate_clean:
            cats.append("GATE_BAD_PRINT")
        if atm_illiq and not gate_clean and not atm_bad:
            cats.append("GATE_ILLIQUID")
        if not gate_clean and not atm_bad and not atm_illiq:
            cats.append("GATE_FAILS_CLEAN_OTHER")
        if bad:
            cats.append("CREDIT_BAD_PRINT")
        if illiq:
            cats.append("CREDIT_ILLIQUID")
        r["category"] = "|".join(cats) if cats else "CLEAN"
        rows.append(r)
    return pd.DataFrame(rows)
