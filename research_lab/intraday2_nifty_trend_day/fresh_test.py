"""
fresh_test.py -- FRESH holdout (2026-09-19 .. 2026-11-02, live session 2026-11-03 excluded) for the
config locked in lock.json by is_grid.py. Nothing here feeds back into selection.

* refuses to run if lock.json is missing or trend_core.py changed since the lock (sha256)
* ONE yfinance bulk download (5m, 60d) of NIFTYBEES.NS, ^NSEI, ^NSEBANK, BANKBEES.NS, saved as CSV
  in fresh_data/ and reused; never re-downloads
* decisive test = locked protocol: signal on ^NSEI, fills/stops on NIFTYBEES bars
* diagnostics (not decisive): same rule filled on the index proxy; same rule computed and filled
  on NIFTYBEES alone; descriptive no-stop conditional returns (does the IS fade persist?)
"""
import hashlib
import json
import os
import sys
import warnings
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trend_core as tc  # noqa: E402

DATA = os.path.join(HERE, "fresh_data")
TICKERS = ["NIFTYBEES.NS", "^NSEI", "^NSEBANK", "BANKBEES.NS"]
F0, F1 = date(2026, 9, 19), date(2026, 11, 2)


def fname(t):
    return os.path.join(DATA, t.replace("^", "IDX_").replace(".", "_") + ".csv")


def download_once():
    have = [t for t in TICKERS if os.path.exists(fname(t))]
    if "NIFTYBEES.NS" in have and "^NSEI" in have:
        print("using cached fresh data:", have)
        return
    if have:
        raise SystemExit(f"partial fresh data present {have}; refusing a second download")
    import yfinance as yf
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        raw = yf.download(TICKERS, interval="5m", period="60d", group_by="ticker", threads=True,
                          progress=False, auto_adjust=False)
    log = {"downloaded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "call": "yf.download(TICKERS, interval='5m', period='60d', group_by='ticker')", "tickers": {}}
    for t in TICKERS:
        try:
            df = raw[t]
        except KeyError:
            log["tickers"][t] = "missing"
            continue
        df = df.dropna(subset=["Close"])[["Open", "High", "Low", "Close", "Volume"]]
        if df.empty:
            log["tickers"][t] = "empty"
            continue
        df.to_csv(fname(t))
        log["tickers"][t] = {"rows": len(df), "first": str(df.index[0]), "last": str(df.index[-1])}
    with open(os.path.join(DATA, "download_log.json"), "w") as fh:
        json.dump(log, fh, indent=1)
    print("downloaded:", json.dumps(log["tickers"]))


def load(t):
    df = pd.read_csv(fname(t), index_col=0)
    df.index = pd.to_datetime(df.index, utc=True).tz_convert("Asia/Kolkata").tz_localize(None)
    df = df[df.index.date <= F1]                       # never the live 2026-11-03 session
    return df.astype(float)


def quality(name, days, g):
    sel = [i for i, d in enumerate(days) if F0 <= d <= F1]
    nb = [int(np.sum(~np.isnan(g["Close"][i, :tc.S1510 + 1]))) for i in sel]
    print(f"  {name}: {len(sel)} sessions {days[sel[0]]}..{days[sel[-1]]}; bars 09:15-15:10 per session "
          f"min {min(nb)} median {int(np.median(nb))} (72 = complete)")
    return sel


def describe(days, g):
    O, H, L, C = g["Open"], g["High"], g["Low"], g["Close"]
    pcs = tc.prev_closes(C)
    out = {}
    for entry in ("10:30", "11:00", "12:00"):
        e = tc.slot_of(entry)
        d = e - 1
        r_all, r_tr = [], []
        for i, day in enumerate(days):
            if not (F0 <= day <= F1) or not np.isfinite(pcs[i]) or np.isnan(C[i, d]) or np.isnan(O[i, e]) \
                    or np.isnan(C[i, tc.S1510]):
                continue
            twap, hod, lod = tc.day_features(O[i], H[i], L[i], C[i])
            r = C[i, tc.S1510] / O[i, e] - 1
            r_all.append(r)
            if C[i, d] / pcs[i] - 1 > 0 and C[i, d] > twap[d] and C[i, d] >= hod[d] * 0.9975:
                r_tr.append(r)
        f = lambda a: (len(a), round(1e4 * float(np.mean(a)), 1) if a else None)   # noqa: E731
        out[entry] = {"all(n,mean_bp)": f(r_all), "trend(n,mean_bp)": f(r_tr)}
    return out


def summarize(t):
    if t.empty:
        return {"trades": 0}
    b, d = t[t.slip == tc.SLIP], t[t.slip == 2 * tc.SLIP]
    s = tc.stats(b)
    s.pop("cal_month_net", None)
    s["net_2xslip"] = tc.stats(d)["net"]
    s["gross_0cost"] = round(b.gross.sum())
    return s


def main():
    lock_p = os.path.join(HERE, "lock.json")
    if not os.path.exists(lock_p):
        raise SystemExit("no lock.json -- run is_grid.py first")
    lock = json.load(open(lock_p))
    core_sha = hashlib.sha256(open(os.path.join(HERE, "trend_core.py"), "rb").read()).hexdigest()
    if core_sha != lock["sha256"]["trend_core.py"]:
        raise SystemExit("trend_core.py changed after the lock -- refusing")
    cfg = lock["chosen_cfg"]
    print(f"locked {lock['chosen_name']} at {lock['locked_at_utc']} (status {lock['status']})")

    download_once()
    nsei, bees = load("^NSEI"), load("NIFTYBEES.NS")
    sdays, sg = tc.to_grid(nsei)
    edays, eg = tc.to_grid(bees)
    print("data quality (fresh window):")
    quality("^NSEI", sdays, sg)
    quality("NIFTYBEES", edays, eg)
    common = sorted(set(sdays) & set(edays))
    ratio = []
    for d in common:
        if F0 <= d <= F1:
            i, j = sdays.index(d), edays.index(d)
            ok = ~np.isnan(sg["Close"][i]) & ~np.isnan(eg["Close"][j])
            ratio.extend(list(np.log(eg["Close"][j][ok] / sg["Close"][i][ok])))
    ratio = np.array(ratio)
    print(f"  NIFTYBEES/^NSEI log-ratio: bar-to-bar sd {1e4 * np.std(np.diff(ratio)):.1f} bp, "
          f"level {np.exp(ratio.mean()):.6f}")

    pd.set_option("display.width", 220)
    res = {}
    t = tc.run_config(cfg, sdays, sg, exec_days=edays, eg=eg, d0=F0, d1=F1)
    res["DECISIVE signal ^NSEI -> NIFTYBEES fills"] = summarize(t)
    if not t.empty:
        print("\nDECISIVE trades (0.01%/side):")
        print(t[t.slip == tc.SLIP].drop(columns=["slip"]).to_string(index=False))
        t.to_csv(os.path.join(HERE, f"trades_FRESH_{lock['chosen_name']}.csv"), index=False)
    t2 = tc.run_config(cfg, sdays, sg, d0=F0, d1=F1, exec_scale=tc.IS_PROXY_SCALE)
    res["diag: ^NSEI signal, index-proxy fills (IS method)"] = summarize(t2)
    t3 = tc.run_config(cfg, edays, eg, d0=F0, d1=F1, exec_scale=1.0)
    res["diag: NIFTYBEES-only signal and fills"] = summarize(t3)
    res["diag: no-stop entry->15:15 returns on ^NSEI (descriptive)"] = describe(sdays, sg)
    print()
    for k, v in res.items():
        print(f"{k}: {json.dumps(v, default=str)}")
    dec = res["DECISIVE signal ^NSEI -> NIFTYBEES fills"]
    fresh_pass = dec.get("trades", 0) > 0 and dec["net"] > 0 and dec["pf"] > 1.05
    out = {"run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "locked": lock["chosen_name"], "lock_status": lock["status"], "fresh_pass": bool(fresh_pass),
           "results": res}
    with open(os.path.join(HERE, "fresh_result.json"), "w") as fh:
        json.dump(out, fh, indent=1, default=str)
    print(f"\nfresh criterion (net>0 and PF>1.05): {'PASS' if fresh_pass else 'FAIL'}; "
          f"IS status: {lock['status']}")


if __name__ == "__main__":
    main()
