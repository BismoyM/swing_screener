"""vdata.py -- verifier's OWN data preparation for the crash-overlay reproduction (round 4).

Written from the plain-English data rules in round3/momentum_long_history/prereg.json + round4 prereg.json,
NOT imported from momlib.py / eng.py / engine.py:
  0. drop the last (incomplete) row; drop sessions where < 50% of names that have started trading have a close
  1. stale fills: volume == 0 and close == previous row's close -> NaN (close and open)
  2. reverting one-day spikes: NIFTY-relative move beyond +-35% (log) that comes back to within 10% of the
     pre-spike close within the next 3 available prints -> the spike prints are NaN (close and open);
     processed per name in date order on the progressively cleaned series
  3. level shifts (published list): all closes/opens before the day scaled by close(day)/last close before
  4. NIFTY = ^NSEI reindexed to the stock calendar, ffill <= 3
  5. PIT liquidity rank: mean of close x volume over the trailing 126 sessions (volume > 0 only, >= 100 obs),
     ranked descending across all names on each day (rank <= k -> in top-k)
"""
import numpy as np
import pandas as pd

PKL = "/root/Bismoy_new/bismoy/swing_screener/research_lab/round3/yahoo_daily.pkl"
PANEL = "/root/Bismoy_new/bismoy/gamma_lab_data/parquet/underlying_panel.parquet"
ADJ = "/root/Bismoy_new/bismoy/swing_screener/research_lab/momentum_enhance/adj_close.parquet"
LEVEL_SHIFTS = [("CGCL", "2024-01-01"), ("GPIL", "2024-01-01"), ("MOTILALOFS", "2024-01-01"),
                ("CONCOR", "2025-01-01"), ("TRENT", "2026-01-01"), ("MOTHERSON", "2022-01-14"),
                ("ADANIENT", "2015-06-03"), ("JSL", "2015-11-19"), ("MFSL", "2016-01-27"),
                ("ABREL", "2019-10-11"), ("STAR", "2024-12-06"), ("ABFRL", "2025-05-22"),
                ("TMPV", "2025-10-14"), ("VEDL", "2026-04-30")]
RENAMES = {"AMARAJABAT": "ARE&M", "CADILAHC": "ZYDUSLIFE", "GMRINFRA": "GMRAIRPORT", "IBULHSGFIN": "SAMMAANCAP",
           "L&TFH": "LTF", "LTI": "LTM", "LTIM": "LTM", "MCDOWELL-N": "UNITDSPR", "MOTHERSUMI": "MOTHERSON",
           "PVR": "PVRINOX", "SRTRANSFIN": "SHRIRAMFIN", "TATAMOTORS": "TMPV", "ZOMATO": "ETERNAL"}
DEAD = ["HDFC", "IDFC", "MINDTREE", "PEL", "GUJGASLTD"]
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}


def load(clean=True, spikes=True, shifts=True, stale=True):
    d = pd.read_pickle(PKL)
    c = d["close"].iloc[:-1].copy()
    o = d["open"].iloc[:-1].copy()
    v = d["volume"].iloc[:-1].copy()
    started = (c.notna().cumsum() > 0).sum(axis=1)
    cov = c.notna().sum(axis=1) / started.where(started > 0, np.nan)
    keep = (cov >= 0.5).values
    info = {"dropped": [str(x.date()) for x in c.index[~keep]]}
    c, o, v = c[keep], o[keep], v[keep]
    nraw = d["nifty"]
    if clean:
        if stale:
            m = (v == 0) & (c == c.shift(1)) & c.notna()
            info["stale"] = int(m.values.sum())
            c = c.mask(m)
            o = o.mask(m)
        if spikes:
            c, o, info["spikes"] = _spikes(c, o, nraw)
        if shifts:
            info["shifts"] = []
            for s, day in LEVEL_SHIFTS:
                day = pd.Timestamp(day)
                if s not in c.columns or day not in c.index or not np.isfinite(c.at[day, s]):
                    info["shifts"].append((s, str(day.date()), None))
                    continue
                prev = c.loc[c.index < day, s].dropna()
                f = float(c.at[day, s] / prev.iloc[-1])
                c.loc[c.index < day, s] = c.loc[c.index < day, s] * f
                o.loc[o.index < day, s] = o.loc[o.index < day, s] * f
                info["shifts"].append((s, str(day.date()), round(f, 4)))
    nifty = nraw.reindex(c.index).ffill(limit=3)
    return dict(close=c, open=o, volume=v, nifty=nifty, info=info, fo=d["fo_symbols"])


def _spikes(c, o, nraw):
    """NIFTY-relative reverting spikes. Candidate detection on the input series (one-day NIFTY move vs the
    previous available close); confirmation and removal per name in date order on the cleaned series."""
    c = c.copy()
    o = o.copy()
    nl = np.log(nraw.reindex(c.index).ffill()).diff().fillna(0.0).values
    cumn = np.cumsum(nl)
    thr = np.log(1.35)
    prev = c.ffill().shift(1).values
    with np.errstate(all="ignore"):
        lr = np.log(c.values / prev) - nl[:, None]
    cand = np.abs(lr) > thr
    cand &= np.isfinite(lr)
    log = []
    cv = c.values
    ov = o.values
    for j in np.nonzero(cand.any(axis=0))[0]:
        rows = np.nonzero(cand[:, j])[0]
        for r in rows:
            x = cv[:, j]
            avail = np.nonzero(np.isfinite(x))[0]
            k = np.searchsorted(avail, r)
            if k >= len(avail) or avail[k] != r or k == 0:
                continue
            rb = avail[k - 1]
            base = x[rb]
            move = np.log(x[r] / base) - (cumn[r] - cumn[rb])
            if abs(move) <= thr:
                continue
            for q in range(k + 1, min(k + 4, len(avail))):
                if abs(x[avail[q]] / base - 1) <= 0.10:
                    bad = avail[k:q]
                    cv[bad, j] = np.nan
                    ov[bad, j] = np.nan
                    log.append((c.columns[j], str(c.index[r].date()), len(bad)))
                    break
    return pd.DataFrame(cv, index=c.index, columns=c.columns), pd.DataFrame(ov, index=o.index, columns=o.columns), log


def liq_rank(close, volume, window=126, minp=100, lag=0):
    """lag=0: window ends on the signal day (inclusive, decision after the close); lag=1: strictly before."""
    tv = (close * volume).where(volume > 0)
    m = tv.rolling(window, min_periods=minp).mean()
    if lag:
        m = m.shift(lag)
    return m.rank(axis=1, ascending=False)


def fo_membership(index, columns):
    """real month-by-month F&O membership: symbol has a close in the gamma_lab underlying panel that day
    (renames mapped to the Yahoo ticker), carried forward to later dates (asof)."""
    u = pd.read_parquet(PANEL)
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    px = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    st = px.drop(columns=[x for x in px.columns if x in INDICES])
    mem = st.notna()
    mem.columns = [RENAMES.get(x, x) for x in mem.columns]
    mem = mem.T.groupby(level=0).any().T
    pos = mem.index.searchsorted(index, side="right") - 1
    mv = mem.reindex(columns=columns, fill_value=False).values.astype(bool)
    U = np.zeros((len(index), len(columns)), dtype=bool)
    ok = pos >= 0
    U[ok] = mv[pos[ok]]
    return U


def dead_prices(index):
    a = pd.read_parquet(ADJ)
    a.index = pd.to_datetime(a.index)
    a = a.sort_index()
    return a[[x for x in DEAD if x in a.columns]].reindex(index)
