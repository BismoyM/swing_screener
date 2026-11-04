"""
prep_data.py -- build a cleaned, corporate-action-adjusted close/open panel for the
momentum study. Local data only; writes only into this folder.

WHY: gamma_lab_data/parquet/underlying_panel.parquet (F&O bhavcopy underlying) is
NOT adjusted for splits / bonuses / demergers (NESTLEIND -90% 2024-01-05,
TATASTEEL -90% 2022-07-28, HAL -51% 2023-09-28, BSE -65% 2025-05-23 ...). The
existing momentum_backtest.py runs on it raw, so a held winner that splits books a
fake -50%..-90% month and every stock that split inside its 12m window is mis-ranked.

STEPS
 1. PCP glitch filter. 2021-23 closes are put-call-parity reconstructions; on the
    day before an ex-date they can be badly off (RELIANCE 2023-07-19 2197 vs future
    2841; PEL 2022-08-29; MOTHERSUMI 2022-01-13; IOC 2022-06-29). Where the panel
    close (PCP cells only) differs from the near-month future by > 4% (log), it is replaced by
    future_close x trailing-10d median basis. The open (built from the same future
    bar) is rescaled by the same factor.
 2. Splits / bonuses / rights. NSE multiplies the market lot of EXISTING contracts
    on the ex-date (periodic lot revisions only touch newly listed expiries). For
    each overnight gap |log| > 6% between consecutive panel days, the per-expiry
    modal lot over the 5 option dates before vs the 3 option dates from the gap is
    compared on expiries present on both sides; k = median ratio. Accepted only if
    |log k| > 0.04, most common expiries agree with k, and the price agrees:
    |log(gap*k)| < 0.15.
 3. Demergers are re-based through a special pre-open session (fresh strikes, no
    lot change), so they are listed by hand after reviewing the residual-gap
    report, each confirmed against the near future and a documented event. The
    factor is the cleaned ex-date gap (assumes a flat market that day).
 4. Renames are stitched (old history prepended to the new symbol) for verified
    1:1 continuations only. Mergers where the old symbol simply stops (HDFC,
    MINDTREE, IDFC ...) are left as exits.
 5. Back-adjustment (prices before an ex-date divided by k) leaks nothing into a
    ratio signal: both ends of any ratio taken before the ex-date share the factor.

Outputs: ca_events.csv, glitches.csv, unexplained_gaps.csv, adj_close.parquet,
         adj_open.parquet

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/momentum_enhance/prep_data.py
"""
import os
import glob
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
PARQ = os.path.expanduser("~/gamma_lab_data/parquet")
PANEL = os.path.join(PARQ, "underlying_panel.parquet")
BYSYM = os.path.join(PARQ, "by_symbol")
FUTDIR = os.path.join(PARQ, "futures")
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}
GLITCH_TOL = 0.04
GAP_TRIGGER = 0.06
MATCH_TOL = 0.15

# Hand-verified demergers: ex-date gap confirmed by the near future; documented event.
DEMERGERS = [
    ("MOTHERSUMI", "2022-01-14"),   # Motherson Sumi Wiring India demerger
    ("PEL", "2022-08-30"),          # Piramal Pharma demerger
    ("NMDC", "2022-10-27"),         # NMDC Steel demerger
    ("RELIANCE", "2023-07-20"),     # Jio Financial Services demerger
    ("ITC", "2025-01-06"),          # ITC Hotels demerger
    ("SIEMENS", "2025-04-07"),      # Siemens Energy India demerger
    ("ABFRL", "2025-05-22"),        # Aditya Birla Lifestyle Brands demerger
    ("TATAMOTORS", "2025-10-14"),   # Tata Motors CV demerger (TMCV)
    ("VEDL", "2026-04-30"),         # Vedanta demerger (-65% ex-date gap, no lot change)
]
# Verified 1:1 symbol continuations (old -> new), applied in order.
RENAMES = [
    ("CADILAHC", "ZYDUSLIFE"), ("MOTHERSUMI", "MOTHERSON"), ("LTI", "LTIM"),
    ("LTIM", "LTM"), ("SRTRANSFIN", "SHRIRAMFIN"), ("PVR", "PVRINOX"),
    ("L&TFH", "LTF"), ("MCDOWELL-N", "UNITDSPR"), ("GMRINFRA", "GMRAIRPORT"),
    ("ZOMATO", "ETERNAL"), ("TATAMOTORS", "TMPV"),
]


def near_futures():
    rows = []
    for f in sorted(glob.glob(os.path.join(FUTDIR, "*.parquet"))):
        d = os.path.basename(f)[:-8]
        x = pd.read_parquet(f, columns=["symbol", "expiry", "open", "close"])
        x = x[(x["expiry"] > d) & (x["close"] > 0)]
        x = x.sort_values(["symbol", "expiry"]).groupby("symbol").first().reset_index()
        x["trade_date"] = pd.Timestamp(d)
        rows.append(x[["trade_date", "symbol", "open", "close"]])
    fut = pd.concat(rows)
    return (fut.pivot(index="trade_date", columns="symbol", values="close"),
            fut.pivot(index="trade_date", columns="symbol", values="open"))


def fix_glitches(close, opn, fclose, is_pcp):
    """Only PCP-reconstructed cells (2021-23) are eligible: from 2024 the panel close
    is the exchange-published underlying price, and a check against the independent
    yfinance cache (Aug-2025 on) showed the published value right and the futures
    print wrong in every 2025-26 disagreement."""
    fc = fclose.reindex(index=close.index, columns=close.columns)
    basis = close / fc
    lb = np.log(basis)
    ok = lb.abs() < 0.03                                   # plausible basis days
    med = basis.where(ok).rolling(10, min_periods=3).median().shift(1)
    med = med.fillna(1.0)
    bad = (np.log(close / (fc * med)).abs() > GLITCH_TOL) & fc.notna() & close.notna()
    bad &= is_pcp.reindex(index=close.index, columns=close.columns).fillna(False).astype(bool)
    new_close = close.where(~bad, fc * med)
    new_open = opn * (new_close / close)
    g = bad.stack()
    g = g[g].reset_index()[["trade_date", "symbol"]]
    g["old_close"] = [close.at[d, s] for d, s in zip(g["trade_date"], g["symbol"])]
    g["new_close"] = [new_close.at[d, s] for d, s in zip(g["trade_date"], g["symbol"])]
    return new_close, new_open, g


def _mode(v):
    v = pd.Series(v).dropna()
    return v.mode().iloc[0] if len(v) else np.nan


def detect_splits(close):
    rows = []
    idx = close.index
    for sym in close.columns:
        if sym in INDICES:
            continue
        s = close[sym]
        prev_val = s.shift(1)                      # previous PANEL day only (no hole bridging)
        lg = np.log(s / prev_val)
        cand = lg[lg.abs() > GAP_TRIGGER].index
        if len(cand) == 0:
            continue
        f = os.path.join(BYSYM, sym + ".parquet")
        if not os.path.exists(f):
            continue
        o = pd.read_parquet(f, columns=["trade_date", "expiry", "lot_size"])
        o = o[o["lot_size"] > 0].dropna(subset=["lot_size"])
        o["trade_date"] = pd.to_datetime(o["trade_date"])
        lots = o.groupby(["trade_date", "expiry"])["lot_size"].median().reset_index()
        ldates = np.array(sorted(lots["trade_date"].unique()))
        for d in cand:
            prev = idx[idx.get_loc(d) - 1]
            before = ldates[ldates <= prev][-5:]
            after = ldates[ldates >= d][:3]
            if len(before) == 0 or len(after) == 0:
                continue
            B = lots[lots["trade_date"].isin(before)].groupby("expiry")["lot_size"].agg(_mode)
            A = lots[lots["trade_date"].isin(after)].groupby("expiry")["lot_size"].agg(_mode)
            common = B.index.intersection(A.index)
            if len(common) == 0:
                continue
            ke = (A[common] / B[common]).astype(float)
            k = float(ke.median())
            agree = float((np.abs(np.log(ke / k)) < 0.03).mean())
            gap = float(np.exp(lg.loc[d]))
            if abs(np.log(k)) > 0.04 and agree >= 0.5 and abs(np.log(gap * k)) < MATCH_TOL:
                rows.append(dict(symbol=sym, ex_date=d, kind="split/bonus/rights",
                                 lot_before=float(B[common].median()),
                                 lot_after=float(A[common].median()), k=k,
                                 n_exp=len(common), agree=agree, price_gap=gap,
                                 gap_x_k=gap * k))
    return pd.DataFrame(rows)


def main():
    u = pd.read_parquet(PANEL)
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    close = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    opn = u.pivot_table(index="trade_date", columns="symbol", values="open").sort_index()

    is_pcp = u.assign(p=u["close_source"].eq("pcp")).pivot_table(
        index="trade_date", columns="symbol", values="p", aggfunc="max").sort_index()
    fclose, _ = near_futures()
    close, opn, gl = fix_glitches(close, opn, fclose, is_pcp)
    gl.to_csv(os.path.join(HERE, "glitches.csv"), index=False)
    print(f"PCP/basis glitches replaced by near-future x basis: {len(gl)} cells "
          f"({gl['trade_date'].dt.year.value_counts().sort_index().to_dict()})")

    ev = detect_splits(close)
    dm = []
    for sym, d in DEMERGERS:
        d = pd.Timestamp(d)
        s = close[sym]
        i = s.index.get_loc(d)
        prev_c = s.iloc[i - 1]
        gap = s.iloc[i] / prev_c
        ex_open = opn.at[d, sym]
        # the special pre-open session sets the ex-date OPEN = value left in the parent;
        # open->close that day is a real return (VEDL check vs yfinance: 2.72 vs 2.67)
        k = prev_c / ex_open if ex_open > 0 else 1.0 / gap
        dm.append(dict(symbol=sym, ex_date=d, kind="demerger", k=k, price_gap=gap,
                       gap_x_k=gap * k))
    ev = pd.concat([ev, pd.DataFrame(dm)], ignore_index=True)
    ev = ev.sort_values(["ex_date", "symbol"]).reset_index(drop=True)

    # stitch renames: events follow the series to its new name
    for old, new in RENAMES:
        o_last = close[old].last_valid_index()
        n_first = close[new].first_valid_index()
        assert o_last < n_first, (old, new)
        close[new] = close[new].combine_first(close[old])
        opn[new] = opn[new].combine_first(opn[old])
        close = close.drop(columns=[old])
        opn = opn.drop(columns=[old])
        ev.loc[ev["symbol"] == old, "symbol"] = new
    ev.to_csv(os.path.join(HERE, "ca_events.csv"), index=False)
    pd.set_option("display.width", 220)
    print(f"\n{len(ev)} corporate-action events on {ev['symbol'].nunique()} symbols")
    print(ev.to_string())

    for _, e in ev.iterrows():
        m = close.index < e["ex_date"]
        close.loc[m, e["symbol"]] /= e["k"]
        opn.loc[m, e["symbol"]] /= e["k"]

    stocks = close.drop(columns=[c for c in close.columns if c in INDICES])
    r = stocks / stocks.shift(1) - 1                    # consecutive panel days only
    big = r.stack()
    big = big[(big < -0.18) | (big > 0.25)].rename("ret").reset_index()
    big.columns = ["trade_date", "symbol", "ret"]
    big = big.sort_values("ret")
    big.to_csv(os.path.join(HERE, "unexplained_gaps.csv"), index=False)
    print(f"\n{len(big)} residual consecutive-day moves beyond -18%/+25% (treated as real):")
    print(big.to_string(index=False))

    close.to_parquet(os.path.join(HERE, "adj_close.parquet"))
    opn.to_parquet(os.path.join(HERE, "adj_open.parquet"))
    print("\nwrote adj_close.parquet / adj_open.parquet", close.shape)


if __name__ == "__main__":
    main()
