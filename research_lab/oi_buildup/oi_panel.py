"""
oi_panel.py -- build the daily stock-futures panel used by the OI build-up research.

All matrices are (trading date x symbol), FUTSTK only.

Continuous front future (what a trader actually holds)
  h(t) = nearest expiry strictly after the NEXT trading day -> the expiring contract is
         never carried into its expiry day; we roll at the close of the day before expiry.
  Day-t returns use the contract held overnight into t, i.e. h(t-1):
      ON[t] = open_t / close_{t-1}     ID[t] = close_t / open_t     CC[t] = ON*ID
  ROLL[t] = True when h(t) != h(t-1) (positions held through the close of t pay a roll).

Aggregate OI (all expiries), chain-linked over CONTINUING contracts only
  OIR[t] = sum_{c live at t} OI_t(c) / sum_{c live at t and t-1} OI_{t-1}(c)
  so the residual OI of a contract that expired yesterday is not booked as "unwinding",
  while new far-month listings and genuine position changes are.

Corporate actions (split / bonus / demerger / rights / special dividend):
  detected from the option chain (strike grid re-based; see build_events.py).
  On those days ON := 1, CC := ID, OIR := 1 (spot: overnight gap neutralised too).

Universe flags (all observable at t, no look-ahead)
  NEW[t]   : fewer than 30 trading days since the symbol (re)appeared in the futures file
  PHASE[t] : symbol has no far-month contract while the market does (exclusion run-off)

Spot (for the long-only cash variant): underlying_panel open/close, same event neutralising.

Cached as cache_panel.pkl inside this folder.
"""
import os
import pickle

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
FUT = os.path.join(HERE, "cache_futures_all.parquet")
EVT = os.path.join(HERE, "cache_events.parquet")
SPOT = os.path.expanduser("~/gamma_lab_data/parquet/underlying_panel.parquet")
CACHE = os.path.join(HERE, "cache_panel.pkl")
NEW_DAYS = 30


def _build():
    df = pd.read_parquet(FUT)
    df["symbol"] = df["symbol"].astype(str)
    df["instrument"] = df["instrument"].astype(str)
    idx = df[(df.instrument == "FUTIDX")]
    st = df[(df.instrument == "FUTSTK") & (df.close > 0)].copy()
    dates = pd.DatetimeIndex(np.sort(df.trade_date.unique()))
    pos = pd.Series(np.arange(len(dates)), index=dates)
    nxt = pd.Series(list(dates[1:]) + [dates[-1] + pd.Timedelta(days=1)], index=dates)
    prv = pd.Series([pd.NaT] + list(dates[:-1]), index=dates)

    # held contract h(t): nearest expiry > next trading day
    st["nd"] = st.trade_date.map(nxt)
    elig = st[st.expiry > st.nd]
    H = elig.groupby(["symbol", "trade_date"]).expiry.min().rename("h").reset_index()
    H["prev_date"] = H.trade_date.map(prv)
    Hp = H.rename(columns={"trade_date": "prev_date", "h": "hprev", "prev_date": "_x"})[
        ["symbol", "prev_date", "hprev"]]
    T = H.merge(Hp, on=["symbol", "prev_date"], how="left")
    key = st.set_index(["symbol", "trade_date", "expiry"])[["open", "close"]]
    k_t = pd.MultiIndex.from_arrays([T.symbol, T.trade_date, T.hprev])
    k_p = pd.MultiIndex.from_arrays([T.symbol, T.prev_date, T.hprev])
    T["open_t"] = key["open"].reindex(k_t).values
    T["close_t"] = key["close"].reindex(k_t).values
    T["close_p"] = key["close"].reindex(k_p).values
    T.loc[T.open_t <= 0, "open_t"] = np.nan
    T["ON"] = T.open_t / T.close_p
    T["ID"] = T.close_t / T.open_t
    T["CC"] = T.close_t / T.close_p
    T["ROLL"] = (T.h != T.hprev) & T.hprev.notna()
    # front close/open of the held contract h(t) on day t (entry reference)
    k_h = pd.MultiIndex.from_arrays([T.symbol, T.trade_date, T.h])
    T["fclose"] = key["close"].reindex(k_h).values

    # aggregate OI over continuing contracts
    oi = st[["symbol", "trade_date", "expiry", "oi_shares", "volume_lots"]].copy()
    oi["prev_date"] = oi.trade_date.map(prv)
    tot = oi.groupby(["symbol", "trade_date"]).oi_shares.sum().rename("oi_tot")
    prevoi = oi.set_index(["symbol", "trade_date", "expiry"]).oi_shares
    kk = pd.MultiIndex.from_arrays([oi.symbol, oi.prev_date, oi.expiry])
    oi["oi_prev_same"] = prevoi.reindex(kk).values
    cont = oi.groupby(["symbol", "trade_date"]).oi_prev_same.sum(min_count=1).rename("oi_prev_cont")
    O = pd.concat([tot, cont], axis=1).reset_index()
    O["OIR"] = O.oi_tot / O.oi_prev_cont
    O.loc[~np.isfinite(O.OIR) | (O.OIR <= 0), "OIR"] = np.nan
    # phase-out: the symbol has never shown the far-month expiry that the market has carried
    # for >= 15 trading days (untraded far months are omitted from the bhavcopy until their
    # first trade, so a same-day comparison would be noisy)
    maxexp = st.groupby(["symbol", "trade_date"]).expiry.max().rename("maxexp").reset_index()
    maxexp = maxexp.sort_values(["symbol", "trade_date"])
    maxexp["cummax"] = maxexp.groupby("symbol").maxexp.cummax()
    mkt_lag = st.groupby("trade_date").expiry.max().reindex(dates).shift(15)
    maxexp["PHASE"] = maxexp["cummax"] < maxexp.trade_date.map(mkt_lag)

    def wide(frame, col):
        return frame.pivot(index="trade_date", columns="symbol", values=col).reindex(dates)

    P = {c: wide(T, c) for c in ("ON", "ID", "CC", "fclose")}
    P["ROLL"] = wide(T, "ROLL").astype(float).fillna(0).astype(bool)
    P["OIR"] = wide(O, "OIR")
    P["OI"] = wide(O, "oi_tot")
    P["PHASE"] = wide(maxexp, "PHASE").astype(float).fillna(1).astype(bool)
    syms = P["CC"].columns
    for k in list(P):
        P[k] = P[k].reindex(columns=syms)
    present = P["OI"].notna()

    # new-entrant flag: trading days since the symbol (re)appeared; present on the first
    # dataset day counts as an existing F&O stock; gaps of <= 5 days do not reset the count
    run = np.zeros(present.shape, dtype=float)
    pv = present.values
    for j in range(pv.shape[1]):
        c, last = 0, -10_000
        for i in range(pv.shape[0]):
            if pv[i, j]:
                if i == 0:
                    c = 10_000
                elif i - last > 6:
                    c = 1
                else:
                    c += i - last
                last = i
                run[i, j] = c
            else:
                run[i, j] = 0
    P["NEW"] = pd.DataFrame(run < NEW_DAYS, index=dates, columns=syms)

    # corporate action days
    ev = pd.read_parquet(EVT)
    ev = ev[ev.persist < 0.5]
    E = pd.DataFrame(False, index=dates, columns=syms)
    for s, d in zip(ev.symbol, pd.to_datetime(ev.trade_date)):
        if s in E.columns and d in E.index:
            E.loc[d, s] = True
    P["EVENT"] = E
    P["ON"] = P["ON"].mask(E, 1.0)
    P["CC"] = P["CC"].mask(E, P["ID"])
    P["OIR"] = P["OIR"].mask(E, 1.0)

    # sanity: clip absurd daily moves that are data errors (none expected after events)
    for c in ("ON", "ID", "CC"):
        bad = (P[c] < 0.4) | (P[c] > 2.5)
        P[c] = P[c].mask(bad)

    # spot panel for the cash variant
    u = pd.read_parquet(SPOT)
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    so = u.pivot_table(index="trade_date", columns="symbol", values="open").reindex(dates)
    sc = u.pivot_table(index="trade_date", columns="symbol", values="close").reindex(dates)
    P["NIFTY"] = sc["NIFTY"]
    P["NIFTY_OPEN"] = so["NIFTY"]
    so = so.reindex(columns=syms)
    sc = sc.reindex(columns=syms)
    s_on = so / sc.shift(1)
    s_id = sc / so
    s_on = s_on.mask(E, 1.0)
    for m in (s_on, s_id):
        m.mask((m < 0.4) | (m > 2.5), inplace=True)
    P["S_ON"], P["S_ID"] = s_on, s_id
    P["S_CC"] = s_on * s_id
    # index futures continuous return for an optional beta hedge
    P["dates"] = dates
    return P


def load_panel(rebuild=False):
    if os.path.exists(CACHE) and not rebuild:
        with open(CACHE, "rb") as fh:
            return pickle.load(fh)
    P = _build()
    with open(CACHE, "wb") as fh:
        pickle.dump(P, fh)
    return P


if __name__ == "__main__":
    P = load_panel(rebuild=True)
    cc = P["CC"]
    print("dates", len(P["dates"]), "symbols", cc.shape[1])
    print("CC valid share", round(cc.notna().values.mean(), 3))
    print("events", int(P["EVENT"].values.sum()), "phase-out symbol-days", int((P["PHASE"] & P["OI"].notna()).values.sum()))
    print("new-entrant symbol-days", int((P["NEW"] & P["OI"].notna()).values.sum()))
    lr = np.log(cc).stack()
    print("daily log ret pctiles", lr.quantile([0.0001, 0.001, 0.01, 0.5, 0.99, 0.999, 0.9999]).round(4).to_dict())
    lo = np.log(P["OIR"]).stack()
    print("daily log OI chg pctiles", lo.quantile([0.001, 0.01, 0.05, 0.5, 0.95, 0.99, 0.999]).round(4).to_dict())
    print("roll days", int(P["ROLL"].any(axis=1).sum()))
