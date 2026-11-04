"""
fresh_test.py -- the single fresh-holdout test of the LOCKED config (lock.json).

  * refuses to run without lock.json; re-derives the SHA-256 of the locked configs and aborts
    on mismatch (nothing can be re-tuned between lock and test)
  * ONE yfinance bulk download (NIFTYBEES.NS + ^NSEI, 5m, 60d), saved to yahoo_5m_raw.pkl and
    reused on any re-run (never re-fetched)
  * signals on ^NSEI bars; fills, stops, targets and the 15:10 exit on real NIFTYBEES bars
  * fresh window 2026-09-19 .. 2026-11-02 (2026-11-03 = live session, excluded)
  * fidelity check on the IS-overlap dates in the download: index-proxy vs real-ETF fills for
    the same locked rule (diagnostic only)
"""
import os
import sys
import json
import hashlib
import warnings
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import common as C

RAW = os.path.join(C.HERE, "yahoo_5m_raw.pkl")
META = os.path.join(C.HERE, "yahoo_download_meta.json")
TICKERS = ["NIFTYBEES.NS", "^NSEI"]

lock = json.load(open(os.path.join(C.HERE, "lock.json")))
primary = lock["primary"]["cfg"]
best_net = lock["context_only"]["best_IS_net"]["cfg"]
control = lock["context_only"]["control"]["cfg"]
canon = json.dumps({"primary": primary, "best_IS_net": best_net, "control": control,
                    "notional": lock["notional"], "slip": lock["slip_per_side"]}, sort_keys=True)
if hashlib.sha256(canon.encode()).hexdigest() != lock["sha256_of_locked_configs"]:
    sys.exit("lock hash mismatch -- refusing to run")
print(f"lock OK: {lock['sha256_of_locked_configs'][:16]}... locked_at {lock['locked_at_utc']}")

# ---------------- the ONE download (reused afterwards) ----------------
if not os.path.exists(RAW):
    sys.path.insert(0, C.REPO)
    try:
        import net_compat
        net_compat.prefer_ipv4()
    except Exception:
        pass
    import yfinance as yf
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        raw = yf.download(TICKERS, interval="5m", period="60d", group_by="ticker",
                          threads=True, progress=False, auto_adjust=False)
    pd.to_pickle(raw, RAW)
    json.dump({"downloaded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "tickers": TICKERS, "interval": "5m", "period": "60d", "shape": list(raw.shape)},
              open(META, "w"), indent=1)
    print("downloaded once:", raw.shape)
else:
    raw = pd.read_pickle(RAW)
    print("reusing saved download:", raw.shape, json.load(open(META)) if os.path.exists(META) else "")
meta = json.load(open(META))
assert meta["downloaded_at_utc"] > lock["locked_at_utc"], "download predates lock?!"


def ticker_frame(t):
    df = raw[t].dropna(subset=["Close"])[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    return C.session_bars(C._ist_naive(df))


etf, idx = ticker_frame("NIFTYBEES.NS"), ticker_frame("^NSEI")
print(f"NIFTYBEES bars {len(etf)} {etf.index.min()}..{etf.index.max()} | ^NSEI bars {len(idx)} {idx.index.min()}..{idx.index.max()}")

# ---------------- build aligned day arrays ----------------
days_all = sorted(set(idx.index.normalize()) & set(etf.index.normalize()))
feats = C.daily_features(days_all)
aligned, notes = {}, []
for d in days_all:
    si = idx[idx.index.normalize() == d]
    se = etf[etf.index.normalize() == d]
    j = si.join(se, how="inner", lsuffix="_i", rsuffix="_e")
    if j.empty or j.index[0].strftime("%H:%M") != "09:15" or si.index[0].strftime("%H:%M") != "09:15":
        notes.append(f"{d.date()}: no aligned 09:15 bar -- skipped")
        continue
    miss = len(si) - len(j)
    if miss:
        notes.append(f"{d.date()}: {miss} index bars without an ETF bar (dropped)")
    sig = j[["Open_i", "High_i", "Low_i", "Close_i"]].set_axis(["Open", "High", "Low", "Close"], axis=1)
    assert sig["Open"].iloc[0] == si["Open"].iloc[0]   # open0 = the index's own 09:15 open
    trd = j[["Open_e", "High_e", "Low_e", "Close_e"]].set_axis(["Open", "High", "Low", "Close"], axis=1)
    aligned[d] = (sig, trd, si)
print("alignment notes:", notes if notes else "none")

etf_val = (etf["Close"] * etf["Volume"])
print(f"NIFTYBEES median 5-min traded value: Rs {etf_val.median() / 1e7:.2f} cr; "
      f"Rs2L = {2e5 / etf_val.median() * 100:.2f}% of a median bar")


def run_set(day_keys, cfg, use_etf=True, slip=C.SLIP, notional=C.NOTIONAL):
    rows = []
    for d in day_keys:
        if d not in feats or d not in aligned:
            continue
        sig, trd, _ = aligned[d]
        a = C.day_arrays(sig, trd if use_etf else None)
        for tr in C.sim_day(a, feats[d], cfg, slip=slip, notional=notional):
            rows.append({"date": d.date().isoformat(), **tr})
    return pd.DataFrame(rows)


# ---------------- fidelity check on IS-overlap days (diagnostic) ----------------
ov = [d for d in aligned if pd.Timestamp(C.IS_START) <= d <= pd.Timestamp(C.IS_END)]
if ov:
    cache = C.load_is_nifty()
    print(f"\nIS-overlap days in the download: {len(ov)} ({ov[0].date()}..{ov[-1].date()})")
    dif = []
    for d in ov:
        a_ = cache[cache.index.normalize() == d]
        y_ = aligned[d][2]
        jj = a_[["Open", "Close"]].join(y_[["Open", "Close"]], how="inner", rsuffix="_y")
        dif.append(((jj["Close_y"] / jj["Close"] - 1) * 1e4).abs().median())
    print(f"  Yahoo ^NSEI vs Angel-cache NIFTY 5-min closes: median |diff| {np.median(dif):.2f} bp/day")
    tp = run_set(ov, primary, use_etf=False)
    te = run_set(ov, primary, use_etf=True)
    m = tp[["date", "ret_bp", "reason"]].merge(te[["date", "ret_bp", "reason"]], on="date", how="outer",
                                               suffixes=("_proxy", "_etf"))
    print(f"  locked rule on overlap: proxy {len(tp)} trades, mean {tp.ret_bp.mean() if len(tp) else 0:.1f} bp | "
          f"real ETF {len(te)} trades, mean {te.ret_bp.mean() if len(te) else 0:.1f} bp | "
          f"same exit reason {int((m.reason_proxy == m.reason_etf).sum())}/{len(m)}; "
          f"per-trade |diff| median {(m.ret_bp_proxy - m.ret_bp_etf).abs().median():.1f} bp")
    m.to_csv(os.path.join(C.HERE, "fidelity_IS_overlap.csv"), index=False)

# ---------------- FRESH ----------------
fr = [d for d in aligned if pd.Timestamp(C.FRESH_START) <= d <= pd.Timestamp(C.FRESH_END)]
print(f"\nFRESH sessions: {len(fr)} ({fr[0].date()}..{fr[-1].date()})")
out = {"fresh_sessions": len(fr), "alignment_notes": notes}
for label, cfg in (("primary", primary), ("context_best_IS_net", best_net), ("context_control", control)):
    t1 = run_set(fr, cfg)
    t2 = run_set(fr, cfg, slip=2 * C.SLIP)
    t66 = run_set(fr, cfg, notional=66_000.0)
    s1, s2, s66 = C.stats(t1), C.stats(t2), C.stats(t66)
    out[label] = {"name": C.cfg_name(cfg), "fresh": s1, "fresh_2xslip_net": s2["net"],
                  "fresh_2xslip_pf": s2.get("pf"), "fresh_66k_net": s66["net"]}
    t1.to_csv(os.path.join(C.HERE, f"trades_FRESH_{label}.csv"), index=False)
    print(f"[{label}] {C.cfg_name(cfg)}\n   fresh: {s1}\n   2x slippage net {s2['net']} (PF {s2.get('pf')}); 66k notional net {s66['net']}")
p = out["primary"]["fresh"]
out["fresh_pass"] = bool(p["trades"] > 0 and p["net"] > 0 and p["pf"] > 1.05)
out["tested_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
json.dump(out, open(os.path.join(C.HERE, "fresh_result.json"), "w"), indent=1, default=str)
print("\nFRESH criterion (net > 0 and PF > 1.05) for the locked primary:", out["fresh_pass"])
