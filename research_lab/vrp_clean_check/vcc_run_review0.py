"""
vcc_run.py -- is the live BANKNIFTY VRP condor's same-day edge real, or partly an artefact
of bad option prints?  End-to-end run (local data only, nothing outside this directory is
written, no existing file is modified).

ai_assisted: true

Run:
  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 -B \
      vcc_run.py > vcc_run.out

Variants (rule = live condor: VRP>=5 pts, nearest expiry 2-8 cal days, short +/-1.0 SD,
wings +0.5 SD, stop at loss 2x credit, else expiry; 1% slippage/fill; option_charges;
sizing held fixed at the original's risk_rs=5000 / mode-lot so only the DATA changes):
  1    original engine as-is (vrp_lab/vrp_backtest.simulate, imported unmodified)
  1r   vcc_lib replica of 1 (must match trade-for-trade; supplies the daily-MTM Sharpe)
  2g   clean ATM-IV gate only (legs, marks, settlement as original)
  2c   clean legs/marks only (gate as original)
  2p   clean gate + clean legs, expiry settled at the panel close (as original)
  2    clean gate + clean legs, expiry settled at the true FSP          <- VARIANT 2
  2s   2 with the strict no-arb tolerance (1 pt + 2%)
  3    clean, signal day t, fill t+1 settle (legs fixed at t), same-day stop, FSP  <- VARIANT 3
  3s   3 with stops also executed the next day (short_vol_variants protocol)
  3r   3 but legs re-selected from t+1 data (only the GATE is from day t)
  4    2 with the VRP gate at 3/4/5/6/7 pts                             <- VARIANT 4
"""
import os
import sys
import math
import time
import functools

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SS = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, SS)

import numpy as np                      # noqa: E402
import pandas as pd                     # noqa: E402

import vcc_lib as L                     # noqa: E402
import vcc_audit as A                   # noqa: E402

pd.set_option("display.width", 260)
pd.set_option("display.max_columns", 80)
pd.set_option("display.max_rows", 500)
pd.set_option("display.max_colwidth", 400)

SYMS = ("BANKNIFTY", "NIFTY")
GATES = (0.03, 0.04, 0.05, 0.06, 0.07)

VARIANTS = [
    ("1r", "replica of original (raw, same-day, panel settle)", dict()),
    ("2g", "clean ATM-IV gate only; raw legs; panel settle", dict(gate_src="clean")),
    ("2c", "clean legs/marks only; raw gate; panel settle", dict(leg_src="clean")),
    ("2p", "clean gate+legs; panel settle", dict(gate_src="clean", leg_src="clean")),
    ("2", "clean gate+legs; FSP settle  [VARIANT 2]", dict(gate_src="clean", leg_src="clean", settle_src="fsp")),
    ("2s", "= 2 with strict no-arb tol (1pt+2%)", dict(gate_src="clean", leg_src="clean", settle_src="fsp", _tol=(1.0, 0.02))),
    ("3", "clean; signal t -> fill t+1 (legs fixed at t); same-day stop; FSP  [VARIANT 3]",
     dict(gate_src="clean", leg_src="clean", settle_src="fsp", entry_lag=1)),
    ("3s", "= 3 + stop executed next day", dict(gate_src="clean", leg_src="clean", settle_src="fsp", entry_lag=1, stop_lag=1)),
    ("3r", "= 3 but legs re-selected from t+1 data (gate from t)",
     dict(gate_src="clean", leg_src="clean", settle_src="fsp", entry_lag=1, rebuild_at_fill=True)),
]


def hdr(s):
    print("\n" + "=" * 110 + f"\n{s}\n" + "=" * 110, flush=True)


def run(D, cfg, split, record=False):
    cfg = dict(cfg)
    tol = cfg.pop("_tol", None)
    if tol is not None:
        D.set_tolerance(*tol)
    a, z = L.SPLITS[split]
    tr, daily, det = L.simulate(D, cfg, a, z, record=record)
    if tol is not None:
        D.set_tolerance(L.ARB_ABS, L.ARB_REL)
    return tr, daily, det


def pf_ci(net, n_boot=4000, seed=7):
    """Trade-bootstrap 5-95% interval of PF (inf capped at 99)."""
    net = np.asarray(net, float)
    if len(net) < 3:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n_boot):
        s = net[rng.integers(0, len(net), len(net))]
        w, l_ = s[s > 0].sum(), -s[s < 0].sum()
        out.append(min(w / l_, 99.0) if l_ > 0 else 99.0)
    return tuple(np.round(np.percentile(out, [5, 95]), 2))


def tstat(net):
    net = np.asarray(net, float)
    if len(net) < 3 or net.std(ddof=1) == 0:
        return np.nan
    return round(float(net.mean() / net.std(ddof=1) * math.sqrt(len(net))), 2)


def fmt_row(tag, desc, s_is, s_oos):
    return dict(variant=tag, desc=desc,
                IS_trades=s_is["trades"], IS_PF=s_is["pf"], IS_Sharpe=s_is["sharpe"], IS_net=int(s_is["net"]),
                IS_win=s_is["win"], IS_stops=s_is["stops"], IS_maxdd=s_is["maxdd"],
                OOS_trades=s_oos["trades"], OOS_PF=s_oos["pf"], OOS_Sharpe=s_oos["sharpe"],
                OOS_net=int(s_oos["net"]), OOS_win=s_oos["win"], OOS_stops=s_oos["stops"],
                OOS_maxdd=s_oos["maxdd"])


def main():
    t0 = time.time()
    import vrp_lab.vrp_backtest as vb    # imported, NOT modified
    vb.load_spot = functools.lru_cache(None)(vb.load_spot)      # in-memory memoisation only
    vb.load_options = functools.lru_cache(None)(vb.load_options)

    summary = {}
    for sym in SYMS:
        D = L.Data(sym)
        hdr(f"{sym}: data  lot(mode)={D.lot}  trading days={len(D.dates)}  "
            f"FSP expiries={len(D.fsp)}  (load {time.time()-t0:.0f}s)")

        # ------------------------------------------------------------ 1 / 1r
        rows, trades_all, dailies = [], {}, {}
        orig = {}
        for split in ("IS", "OOS"):
            a, z = L.SPLITS[split]
            cfg_o = dict(date_from=a, date_to=z, vrp_min=0.05, stop_mult=2.0, slippage=1.0, risk_rs=5000.0)
            orig[split] = vb.simulate(sym, "iron_condor", cfg_o)
        rep = {s: run(D, {}, s, record=True) for s in ("IS", "OOS")}
        print("\nReplica check vs vrp_backtest.simulate (trade by trade):")
        for split in ("IS", "OOS"):
            o = orig[split].reset_index(drop=True)
            r = rep[split][0].reset_index(drop=True)
            same_n = len(o) == len(r)
            cols = ["entry_date", "exit_date", "expiry", "reason", "lots", "net_credit", "net", "iv", "vrp"]
            eq = same_n and all((o[cnm].astype(str).values == r[cnm].astype(str).values).all() for cnm in cols)
            print(f"  {split}: original {len(o)} trades, replica {len(r)} trades, identical on {cols}: {eq}")
            if not eq and same_n:
                for cnm in cols:
                    bad = (o[cnm].astype(str).values != r[cnm].astype(str).values).sum()
                    if bad:
                        print(f"     mismatch {cnm}: {bad}")
        s1 = {sp: L.stats(orig[sp], rep[sp][1]) for sp in ("IS", "OOS")}
        for sp in ("IS", "OOS"):
            vs = vb.stats(orig[sp])
            s1[sp].update(trades=vs["trades"], pf=vs["pf"], net=vs["net"], win=vs["win"])
        rows.append(fmt_row("1", "original engine as-is (Sharpe from identical replica's daily MTM)", s1["IS"], s1["OOS"]))
        trades_all["1"] = pd.concat([orig["IS"].assign(split="IS"), orig["OOS"].assign(split="OOS")])

        # ------------------------------------------------------------ variants
        for tag, desc, cfg in VARIANTS:
            st = {}
            parts = []
            for split in ("IS", "OOS"):
                if tag == "1r":
                    tr, daily, _ = rep[split]
                else:
                    tr, daily, _ = run(D, cfg, split)
                st[split] = L.stats(tr, daily)
                st[split]["_net"] = tr["net"].values if len(tr) else np.array([])
                st[split]["_meta"] = tr.attrs.get("meta", {})
                dailies[(tag, split)] = daily
                if len(tr):
                    parts.append(tr.assign(split=split))
            rows.append(fmt_row(tag, desc, st["IS"], st["OOS"]))
            rows[-1].update(IS_PF_CI90=pf_ci(st["IS"]["_net"]), OOS_PF_CI90=pf_ci(st["OOS"]["_net"]),
                            IS_t=tstat(st["IS"]["_net"]), OOS_t=tstat(st["OOS"]["_net"]),
                            IS_sig_fill_fail="{signals}/{filled}/{fill_failed}".format(**st["IS"]["_meta"]) if st["IS"]["_meta"] else "",
                            OOS_sig_fill_fail="{signals}/{filled}/{fill_failed}".format(**st["OOS"]["_meta"]) if st["OOS"]["_meta"] else "")
            trades_all[tag] = pd.concat(parts) if parts else pd.DataFrame()
            print(f"  [{time.time()-t0:6.0f}s] {sym} {tag:<3} IS {st['IS']['trades']:>3}tr PF {st['IS']['pf']:<5} "
                  f"Sh {st['IS']['sharpe']:<5} net {int(st['IS']['net']):>8,} | OOS {st['OOS']['trades']:>3}tr "
                  f"PF {st['OOS']['pf']:<5} Sh {st['OOS']['sharpe']:<5} net {int(st['OOS']['net']):>8,}", flush=True)
        var = pd.DataFrame(rows)
        var.to_csv(os.path.join(HERE, f"variants_{sym}.csv"), index=False)
        for tag, t in trades_all.items():
            if len(t):
                t.drop(columns=[c_ for c_ in ("net_raw",) if c_ in t.columns]).to_csv(
                    os.path.join(HERE, f"trades_{sym}_{tag}.csv"), index=False)
        hdr(f"{sym}: VARIANTS (IS 2021-01-01..2023-12-31, OOS 2024-01-01..2026-09-18; net in Rs at risk_rs=5000, lot={D.lot})")
        print(var[["variant", "desc", "IS_trades", "IS_PF", "IS_Sharpe", "IS_net", "OOS_trades", "OOS_PF",
                   "OOS_Sharpe", "OOS_net"]].to_string(index=False))
        print("\n  detail:")
        print(var[["variant", "IS_win", "IS_stops", "IS_maxdd", "IS_PF_CI90", "IS_t", "IS_sig_fill_fail",
                   "OOS_win", "OOS_stops", "OOS_maxdd", "OOS_PF_CI90", "OOS_t", "OOS_sig_fill_fail"]].to_string(index=False))
        print("  (PF_CI90 = trade-bootstrap 5-95%; t = mean trade net / s.e.; sig_fill_fail = signals/filled/fill failed)")

        # ------------------------------------------------------------ 4: gate plateau
        g_rows = []
        for label, base in (("1r raw same-day", dict()),
                            ("2 clean same-day", dict(gate_src="clean", leg_src="clean", settle_src="fsp")),
                            ("3 clean t+1", dict(gate_src="clean", leg_src="clean", settle_src="fsp", entry_lag=1))):
            for g in GATES:
                cfg = dict(base, vrp_min=g)
                st = {sp: L.stats(*run(D, cfg, sp)[:2]) for sp in ("IS", "OOS")}
                g_rows.append(dict(engine=label, gate_pts=int(round(g * 100)),
                                   IS_trades=st["IS"]["trades"], IS_PF=st["IS"]["pf"], IS_Sharpe=st["IS"]["sharpe"],
                                   IS_net=int(st["IS"]["net"]), OOS_trades=st["OOS"]["trades"], OOS_PF=st["OOS"]["pf"],
                                   OOS_Sharpe=st["OOS"]["sharpe"], OOS_net=int(st["OOS"]["net"])))
        gs = pd.DataFrame(g_rows)
        gs.to_csv(os.path.join(HERE, f"gate_sweep_{sym}.csv"), index=False)
        hdr(f"{sym}: VARIANT 4 -- VRP gate plateau (3..7 pts)")
        print(gs.to_string(index=False))

        # ------------------------------------------------------------ bad-print audit
        aud = []
        for split in ("IS", "OOS"):
            au = A.audit(D, rep[split][2])
            au.insert(0, "split", split)
            aud.append(au)
        aud = pd.concat(aud, ignore_index=True)
        # match each original entry to variant 2 (same entry date)
        t2 = trades_all["2"]
        m2 = dict(zip(t2["entry_date"], t2["net"])) if len(t2) else {}
        aud["in_variant2"] = aud["entry_date"].isin(m2.keys())
        aud["variant2_net"] = aud["entry_date"].map(m2)
        aud.to_csv(os.path.join(HERE, f"badprint_audit_{sym}.csv"), index=False)
        hdr(f"{sym}: BAD-PRINT AUDIT of every original entry ({len(aud)} entries)")
        print(aud.groupby("split")["category"].value_counts().to_string())
        flag = aud[aud["category"] != "CLEAN"]
        print(f"\nEntries whose gate or credit depended on a non-clean print: {len(flag)}")
        if len(flag):
            print(flag[["split", "entry_date", "expiry", "category", "vrp_orig", "vrp_clean", "gate_clean_pass",
                        "credit_used", "credit_fair", "credit_infl_pct", "net", "in_variant2", "variant2_net",
                        "legs"]].to_string(index=False))
        # ATM-print quality across all original entries
        print("\nATM prints used by the original gate: min volume (lots) of CE/PE = "
              f"{int(aud[['atm_CE_vol', 'atm_PE_vol']].min(axis=1).min()):,}; "
              f"max |PCP dev| = {aud[['atm_CE_pcpdev_pct']].abs().max().iloc[0]:.3f}% ; "
              f"entries where clean IV != original IV: {(aud['iv_clean'] != aud['iv_orig']).sum()}")
        print("Settlement check (IS expiries settled at the panel close, which is a PCP reconstruction for 2021-23):")
        ex = aud[aud["reason"] == "expiry"]
        if "fsp_minus_panel_pnl" in ex:
            for split in ("IS", "OOS"):
                e_ = ex[ex["split"] == split]
                print(f"  {split}: {len(e_)} expiry exits, sum(P&L at FSP - P&L at panel) = Rs "
                      f"{int(e_['fsp_minus_panel_pnl'].sum()):,}  (|panel-FSP| max "
                      f"{(e_['settle_panel'] - e_['settle_fsp']).abs().max():.1f} pts)")
        # original P&L with flagged credits repriced to the smile-fair value
        adj = []
        for split in ("IS", "OOS"):
            o = orig[split].copy()
            a_ = aud[aud["split"] == split].set_index("entry_date")
            units = o.set_index("entry_date")["units"]
            delta = (a_["credit_used"] - a_["credit_fair"]).reindex(units.index).fillna(0.0) * units
            o["net_fair"] = (o.set_index("entry_date")["net"] - delta).values
            w, l_ = o.loc[o.net_fair > 0, "net_fair"].sum(), -o.loc[o.net_fair < 0, "net_fair"].sum()
            adj.append(dict(split=split, trades=len(o), PF_orig=vb.stats(orig[split])["pf"],
                            PF_fair_credit=round(w / l_, 2) if l_ else np.inf,
                            net_orig=int(o["net"].sum()), net_fair_credit=int(o["net_fair"].sum())))
        print("\nOriginal trades with every non-clean entry leg repriced at its smile-fair value (entry credit only):")
        print(pd.DataFrame(adj).to_string(index=False))

        # ------------------------------------------------------------ diagnostics: why does t+1 hurt?
        hdr(f"{sym}: DIAGNOSTICS -- where does the same-day edge go at t+1?")
        # (a) ATM IV change t -> t+1 (same expiry, clean), by gate state
        recs = []
        dates = D.dates
        for i in range(len(dates) - 1):
            d, d1 = dates[i], dates[i + 1]
            if not ("2021-01-01" <= d < "2026-09-19"):
                continue
            cands = sorted((e for e in D.exp_by_d.get(d, []) if 2 <= L.dte(d, e) <= 8), key=lambda e: L.dte(d, e))
            if not cands:
                continue
            e = cands[0]
            if L.dte(d1, e) < 1:
                continue
            S0, S1 = D.spot[d], D.spot[d1]
            a0 = D.atm_clean(d, e, S0, max(L.dte(d, e), 1) / 365.0)
            a1 = D.atm_clean(d1, e, S1, max(L.dte(d1, e), 1) / 365.0)
            rv = D.rvd.get(d, np.nan)
            if a0 is None or a1 is None or not np.isfinite(rv):
                continue
            recs.append(dict(d=d, split="IS" if d < "2024-01-01" else "OOS", dow=pd.Timestamp(d).day_name()[:3],
                             vrp=a0[0] - rv, div=100 * (a1[0] - a0[0]), ret=100 * math.log(S1 / S0),
                             gap_days=L.dte(d, d1)))
        iv = pd.DataFrame(recs)
        iv["gated"] = iv["vrp"] >= 0.05
        print("(a) clean ATM IV change from t to t+1 (vol pts, same expiry), by VRP gate state on t:")
        print(iv.groupby(["split", "gated"])["div"].agg(["count", "mean", "median"]).round(2).to_string())
        print("    by calendar gap to next session (1 = next calendar day, 3 = over a weekend):")
        print(iv.groupby(["split", "gap_days", "gated"])["div"].agg(["count", "mean", "median"]).round(2).to_string())
        one = iv[iv.gap_days == 1]
        print("    1-day gaps only, gated minus ungated mean IV change (vol pts): " + ", ".join(
            f"{sp} {one[(one.split == sp) & one.gated]['div'].mean() - one[(one.split == sp) & ~one.gated]['div'].mean():+.2f}"
            for sp in ("IS", "OOS")))
        # (b) day-1 MTM of same-day (variant 2) entries vs the rest of the trade
        hdr_rows = []
        for split in ("IS", "OOS"):
            tr, daily, det = run(D, dict(gate_src="clean", leg_src="clean", settle_src="fsp"), split, record=True)
            for dd in det:
                path = dd["pos"]["path"]
                if len(path) < 2:
                    continue
                day0 = path[0][1]                       # entry slippage
                day1 = path[1][1]                       # first overnight MTM (or the exit if 1-day trade)
                rest = sum(x for _, x in path[2:])
                ent = dd["rec"]["entry_date"]
                gap = L.dte(ent, path[1][0])
                dte_e = L.dte(ent, dd["rec"]["expiry"])
                hdr_rows.append(dict(split=split, entry=ent, dow=pd.Timestamp(ent).day_name()[:3],
                                     dte=dte_e, gap=gap, day0=day0, first_night=day1, rest=rest,
                                     net=dd["rec"]["net"],
                                     uniform_first_night=(day1 + rest) * min(gap, dte_e) / dte_e))
        hp = pd.DataFrame(hdr_rows)
        if len(hp):
            print("\n(b) variant-2 entries: P&L split into entry-day slippage, FIRST NIGHT (t settle -> next settle) "
                  "and the rest of the trade (Rs):")
            print(hp.groupby("split")[["day0", "first_night", "rest", "net", "uniform_first_night"]].sum().round(0).to_string())
            print("    (uniform_first_night = what the first night would earn if the post-entry P&L accrued evenly per "
                  "calendar day to expiry)")
            print("    by entry weekday:")
            print(hp.groupby(["split", "dow"]).agg(n=("net", "size"), first_night=("first_night", "sum"),
                                                   rest=("rest", "sum"), net=("net", "sum")).round(0).to_string())
        # (c) variant 2 vs 3 by weekday of the SIGNAL
        for tag in ("2", "3"):
            t = trades_all[tag]
            if len(t):
                t = t.assign(sig_dow=pd.to_datetime(t["signal_date"]).dt.day_name().str[:3])
                g = t.groupby(["split", "sig_dow"]).agg(n=("net", "size"), net=("net", "sum"),
                                                        win=("net", lambda s: round(100 * (s > 0).mean(), 0)))
                print(f"\n(c) variant {tag} by weekday of the signal:")
                print(g.to_string())
        summary[sym] = var
    hdr(f"done in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
