"""
validate_ca.py -- validation (d): corporate-action (re-strike) detection on real events, plus the lot
repair check at the legacy -> UDiFF boundary.  No P&L.

  1. every split / bonus / rights / demerger in research_lab/momentum_enhance/ca_events.csv (built
     independently from price gaps x lot ratios): are the contracts live on the ex-date flagged, by
     which detectors?
  2. all detected CA events (symbol, date) across the F&O universe, by detector combination; events
     NOT in ca_events.csv (expected: dividend strike adjustments, which have no lot change)
  3. raw-data evidence for real splits / bonuses: lot, strike range, OI (lots) before/after, the
     OI-change inconsistency, the strike re-map fractions, the raw/adjusted spot step
  4. lot repair: repaired legacy lot on 2023-12-29 vs the official UDiFF lot on 2024-01-01 for every
     contract live on both days
  5. how often a front-month entry would be skipped for an upcoming CA (features ca_front_ahead)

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
DETAIL = [("TATASTEEL", "2022-07-28"), ("RELIANCE", "2024-10-28"), ("NESTLEIND", "2024-01-05"),
          ("HAL", "2023-09-28"), ("IRCTC", "2021-10-28"), ("BAJAJFINSV", "2022-09-13")]


def file_for(sym, d):
    """by_symbol file holding `sym` on date d (events are listed under the post-rename symbol)"""
    cands = [sym] + [o for o, n in ok.RENAMES if n == sym]
    cands += [o for o, n in ok.RENAMES if n in cands]
    for s in cands:
        p = ok.chain_path(s)
        if os.path.exists(p):
            m = ok.chain_meta(s)
            if m.get("dates") and m["dates"][0] <= d <= m["dates"][-1]:
                return s, m
    return None, None


def evidence(sym, d, lines):
    raw = pd.read_parquet(os.path.join(ok.BYSYM, f"{sym}.parquet"),
                          columns=["trade_date", "expiry", "strike", "option_type", "oi_shares", "oi_change_shares",
                                   "lot_size", "settle"])
    dates = sorted(raw["trade_date"].unique())
    i = dates.index(d)
    dp = dates[i - 1]
    x = raw[raw["trade_date"].isin([dp, d]) & (raw["trade_date"] < raw["expiry"])]
    pc = ok.panel_close(sym)["close"]
    adj = ok.adj_close_series(sym)
    k_adj = (pc[dp] / adj[dp]) / (pc[d] / adj[d]) if adj is not None and dp in adj.index else np.nan
    lines.append(f"  {sym} ex-date {d} (previous session {dp}): raw spot {pc[dp]:.2f} -> {pc[d]:.2f} "
                 f"(x{pc[d] / pc[dp]:.4f}); adj-close factor step k = {k_adj:.4f}")
    for e, g in x.groupby("expiry"):
        a, b = g[g["trade_date"] == dp], g[g["trade_date"] == d]
        if a.empty or b.empty:
            continue
        la, lb = a["lot_size"].median(), b["lot_size"].median()
        oia, oib = a["oi_shares"].sum(), b["oi_shares"].sum()
        incons = (oia - (oib - b["oi_change_shares"].sum())) / oia if oia > 0 else np.nan
        ka = set(zip(a["option_type"], a["strike"]))
        kb = set(zip(b["option_type"], b["strike"]))
        new_frac = b[[k not in ka for k in zip(b["option_type"], b["strike"])]]["oi_shares"].sum() / max(oib, 1)
        van_frac = a[[k not in kb for k in zip(a["option_type"], a["strike"])]]["oi_shares"].sum() / max(oia, 1)
        wa = np.average(a["strike"], weights=a["oi_shares"] + 1e-9)
        wb = np.average(b["strike"], weights=b["oi_shares"] + 1e-9)
        lines.append(f"    contract {e}: lot {la:g} -> {lb:g} (x{lb / la:.3f}) | strikes {a['strike'].min():g}-"
                     f"{a['strike'].max():g} -> {b['strike'].min():g}-{b['strike'].max():g} (OI-weighted x{wb / wa:.3f}) | "
                     f"OI lots {oia / la:,.0f} -> {oib / lb:,.0f} | CHG-inconsistency {incons:.2f} | new-strike OI "
                     f"{new_frac:.2f}, vanished OI {van_frac:.2f}")


def main():
    os.makedirs(OUT, exist_ok=True)
    lines = ["VALIDATION (d): corporate-action detection and lot repair", "ai_assisted: true", ""]
    ev = ok.ca_events_table()
    # ---------------------------------------------------------------- 1
    lines.append("1. ca_events.csv events (independent list) vs the kit's per-contract flags")
    rows = []
    for r in ev.itertuples():
        f, m = file_for(r.symbol, r.ex_date)
        if f is None:
            rows.append(dict(symbol=r.symbol, ex_date=r.ex_date, kind=r.kind, k=round(r.k, 4), file=None,
                             live=0, flagged=0, detectors=""))
            continue
        live = [c for c in m["contracts"] if c["first"] < r.ex_date <= c["e"]]
        fl = [c for c in live if r.ex_date in c["ca_dates"]]
        det = sorted(set(k for c in fl for k in c["ca_kind"].get(r.ex_date, [])))
        rows.append(dict(symbol=r.symbol, ex_date=r.ex_date, kind=r.kind, k=round(r.k, 4), file=f, live=len(live),
                         flagged=len(fl), detectors="+".join(det)))
    t1 = pd.DataFrame(rows)
    pd.set_option("display.width", 220)
    pd.set_option("display.max_rows", 200)
    lines.append(t1.to_string(index=False))
    full = t1[(t1["live"] > 0) & (t1["flagged"] == t1["live"])]
    lines.append(f"   events with a chain file: {int(t1['file'].notna().sum())}/{len(t1)}; all live contracts flagged: "
                 f"{len(full)}/{int((t1['live'] > 0).sum())}")
    # ---------------------------------------------------------------- 2
    lines.append("")
    lines.append("2. all detected CA events across the universe")
    allev = []
    for s in ok.all_symbols():
        if s in ok.INDICES or not os.path.exists(ok.chain_path(s)):
            continue
        m = ok.chain_meta(s)
        seen = {}
        for c in m["contracts"]:
            for d in c["ca_dates"]:
                seen.setdefault(d, set()).update(c["ca_kind"].get(d, []))
        for d, kinds in seen.items():
            allev.append(dict(symbol=s, d=d, kinds="+".join(sorted(kinds))))
    a = pd.DataFrame(allev)
    known = set()
    for r in ev.itertuples():
        f, _ = file_for(r.symbol, r.ex_date)
        known.add((f or r.symbol, r.ex_date))
    a["in_ca_events"] = [(s, d) in known for s, d in zip(a["symbol"], a["d"])]
    a["lot_change"] = a["kinds"].str.contains("lot_change")
    lines.append(f"   distinct (symbol, ex-date) events: {len(a)} on {a['symbol'].nunique()} symbols; "
                 f"in ca_events.csv: {int(a['in_ca_events'].sum())}; not in it: {int((~a['in_ca_events']).sum())}")
    lines.append("   by detector combination x listed in ca_events.csv:")
    lines.append(a.groupby(["kinds", "in_ca_events"]).size().rename("events").to_string())
    nl = a[~a["in_ca_events"]]
    lines.append(f"   unlisted events with a lot change: {int(nl['lot_change'].sum())} (a re-strike WITHOUT a lot change"
                 " is a dividend / rights-free adjustment: strikes shift, lot unchanged)")
    lines.append("   unlisted events by year: " + str(nl["d"].str[:4].value_counts().sort_index().to_dict()))
    lines.append("   sample of unlisted events: " + ", ".join(f"{s} {d} [{k}]" for s, d, k in
                                                          nl.sample(min(15, len(nl)), random_state=1)[["symbol", "d", "kinds"]].values))
    a.to_csv(os.path.join(OUT, "ca_detected_events.csv"), index=False)
    # ---------------------------------------------------------------- 3
    lines.append("")
    lines.append("3. raw-data evidence on real splits / bonuses")
    for s, d in DETAIL:
        try:
            evidence(s, d, lines)
        except Exception as exc:                                  # noqa: BLE001
            lines.append(f"  {s} {d}: {type(exc).__name__} {exc}")
    # ---------------------------------------------------------------- 4
    lines.append("")
    lines.append("4. lot repair at the legacy -> UDiFF boundary (contracts live on 2023-12-29 and 2024-01-01)")
    rows = []
    for s in ok.all_symbols():
        if not os.path.exists(ok.chain_path(s)):
            continue
        c = ok.clean_chain(s, columns=["d", "e", "lot", "lot_raw"])
        c = c[c["d"].isin(["2023-12-29", "2024-01-01"])]
        g = c.groupby(["e", "d"])[["lot", "lot_raw"]].median().unstack("d")
        if g.empty or ("lot", "2023-12-29") not in g.columns or ("lot", "2024-01-01") not in g.columns:
            continue
        g = g.dropna()
        for e, r in g.iterrows():
            rows.append(dict(symbol=s, e=e, legacy_raw=r[("lot_raw", "2023-12-29")], legacy_rep=r[("lot", "2023-12-29")],
                             official=r[("lot", "2024-01-01")]))
    b = pd.DataFrame(rows)
    b["raw_ok"] = b["legacy_raw"] == b["official"]
    b["rep_ok"] = b["legacy_rep"] == b["official"]
    b["kind"] = np.where(b["symbol"].isin(ok.INDICES), "index", "stock")
    lines.append(b.groupby("kind").agg(contracts=("e", "size"), raw_gcd_agrees=("raw_ok", "mean"),
                                       repaired_agrees=("rep_ok", "mean")).round(4).to_string())
    bad = b[~b["rep_ok"]]
    lines.append(f"   disagreements after repair ({len(bad)}): " +
                 ", ".join(f"{r.symbol} {r.e} {r.legacy_rep:g}->{r.official:g}" for r in bad.head(25).itertuples()))
    # ---------------------------------------------------------------- 5
    lines.append("")
    lines.append("5. share of stock-days whose FRONT contract has a CA ahead (entries the simulator would skip)")
    tot = cnt = 0
    for s in ok.all_symbols():
        if s in ok.INDICES or not os.path.exists(ok.feature_path(s)):
            continue
        f = pd.read_parquet(ok.feature_path(s), columns=["ca_front_ahead", "lot_rev_front_ahead"])
        tot += len(f)
        cnt += int(f["ca_front_ahead"].sum())
    lines.append(f"   {cnt:,} of {tot:,} stock-days ({100 * cnt / max(tot, 1):.2f}%)")
    txt = "\n".join(lines)
    with open(os.path.join(OUT, "ca_validation.txt"), "w") as fh:
        fh.write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
