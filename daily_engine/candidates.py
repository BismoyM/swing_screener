"""
daily_engine.candidates — Phase 2-5: build the working universe, evaluate all three
engines on every name, and form the discovery UNION.

Merged architecture (Kronos-discovery + cross-check):

        NIFTY100 (Kronos discovery)  ∪  OUR full-scan qualifiers (optional)
                    ∪  explicit extra symbols   →   WORKING UNIVERSE  W
                                   │
        evaluate on EVERY name in W:  VIVEK state · OUR score/levels · Kronos confirm
                                   │
        three candidate sets:   VIVEK = {CONFIRMED_BUY|BUY}
                                OUR   = {score >= MIN_SCORE}
                                KRONOS= {state == FAVORABLE}
                                   │
                    UNION = VIVEK ∪ OUR ∪ KRONOS  (names >=1 engine likes)

Each Kronos discovery is therefore automatically cross-checked by OUR and VIVEK — the
user never has to run OUR/VIVEK manually on a Kronos find.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from daily_engine import settings, data, vivek_adapter, our_adapter, kronos_confirm


def _discovery_universe(index: str) -> List[str]:
    """NIFTY100 (default) via the dynamic constituents module, with static fallback."""
    try:
        import nifty_constituents as nc

        fn = {"50": nc.get_nifty50, "100": nc.get_nifty100,
              "200": nc.get_nifty200, "500": nc.get_nifty500}.get(str(index), nc.get_nifty100)
        syms = sorted(fn())
        if syms:
            return syms
    except Exception:
        pass
    try:
        from kronos_lab.data_cache import universe as _ku

        return sorted(_ku(str(index) if str(index) in ("50", "100") else "100"))
    except Exception:
        return []


def _our_full_scan_symbols() -> List[str]:
    """OUR's existing full-universe scanner → symbols OUR qualifies anywhere in WATCHLIST."""
    try:
        from opportunity_finder import get_top_opportunities

        rows = get_top_opportunities(n=None) or []
        return [r["symbol"] for r in rows if "symbol" in r]
    except Exception:
        return []


def build_working_universe(
    index: str = None,
    extra_symbols: Optional[Sequence[str]] = None,
    our_full: bool = False,
    max_size: int = 250,
    only_symbols: Optional[Sequence[str]] = None,
) -> List[str]:
    """Assemble and de-duplicate the working universe W (order-stable, capped).

    If ``only_symbols`` is given, the universe is exactly those symbols (the discovery
    index and OUR full-scan are skipped) — handy for targeted / ops runs.
    """
    if only_symbols:
        syms = [str(s).upper() for s in only_symbols]
    else:
        index = index or settings.KRONOS_DISCOVERY_INDEX
        syms = list(_discovery_universe(index))
        if our_full:
            syms += _our_full_scan_symbols()
        if extra_symbols:
            syms += [str(s).upper() for s in extra_symbols]
    seen = set()
    ordered = []
    for s in syms:
        u = str(s).upper().strip()
        if u and u not in seen:
            seen.add(u)
            ordered.append(u)
    return ordered[:max_size]


def evaluate_universe(
    symbols: Sequence[str],
    nifty_ret_1m: float = 0.0,
    run_kronos: bool = True,
) -> List[Dict]:
    """
    Fetch OHLCV once per symbol and evaluate VIVEK + OUR + Kronos on each.

    Returns a list of per-symbol records:
        {
          symbol, freshness, source, last_close,
          vivek: str, our: {score,state,levels,setup_type,ind}|None,
          kronos: {state,score,by_h,favorable_horizons,contradictory,...},
          in_vivek, in_our, in_kronos, discovery_source: [..],
        }
    """
    records: List[Dict] = []
    frames: Dict[str, "object"] = {}

    for sym in symbols:
        df, source, fresh = data.fetch(sym, days=settings.CANDLE_DAYS)
        last_close = None
        try:
            if df is not None and len(df):
                cols = {c.lower(): c for c in df.columns}
                last_close = float(df[cols.get("close", "Close")].iloc[-1])
        except Exception:
            last_close = None

        vivek = vivek_adapter.vivek_state(df)
        our = our_adapter.our_eval(df, nifty_ret_1m)
        rec = {
            "symbol": sym,
            "freshness": fresh,
            "source": source,
            "last_close": last_close,
            "vivek": vivek,
            "our": our,
            "kronos": kronos_confirm.unavailable_state(),
            "df": df,
        }
        records.append(rec)
        if run_kronos and df is not None and len(df) >= settings.KRONOS_LOOKBACK:
            frames[sym] = df

    if run_kronos and frames:
        kstates = kronos_confirm.confirm_batch(frames)
        by_sym = {r["symbol"]: r for r in records}
        for sym, st in kstates.items():
            if sym in by_sym:
                by_sym[sym]["kronos"] = st

    for rec in records:
        in_vivek = vivek_adapter.is_vivek_candidate(rec["vivek"])
        in_our = our_adapter.is_our_candidate(rec["our"])
        in_kronos = rec["kronos"].get("state") == kronos_confirm.FAVORABLE
        rec["in_vivek"] = in_vivek
        rec["in_our"] = in_our
        rec["in_kronos"] = in_kronos
        src = []
        if in_vivek:
            src.append("VIVEK")
        if in_our:
            src.append("OUR")
        if in_kronos:
            src.append("KRONOS")
        rec["discovery_source"] = src

    return records


def union_records(records: List[Dict]) -> List[Dict]:
    """The discovery UNION = names surfaced by at least one engine."""
    return [r for r in records if r["discovery_source"]]
