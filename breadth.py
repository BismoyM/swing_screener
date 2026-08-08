#!/usr/bin/env python3
"""
breadth.py — Market Breadth Engine

Fetches:
    India VIX           — fear/complacency gauge
    Sector index returns — identifies rotation leaders and laggards
    Breadth score        — composite 0-100

Data source: Angel One SmartAPI (primary) → yfinance (fallback)
Imported by: morning_brief.py
Run standalone: python3 breadth.py
"""

import yfinance as yf
import pandas as pd


# NSE sector indices via yfinance
SECTOR_INDICES = {
    "IT":       "^CNXIT",
    "Bank":     "^NSEBANK",
    "FMCG":     "^CNXFMCG",
    "Pharma":   "^CNXPHARMA",
    "Metal":    "^CNXMETAL",
    "Auto":     "^CNXAUTO",
    "Realty":   "^CNXREALTY",
    "Energy":   "^CNXENERGY",
}

VIX_THRESHOLDS = {
    'LOW':      (0,    13,   "Complacent — low fear, ideal for momentum trades"),
    'MODERATE': (13,   17,   "Calm — normal conditions"),
    'ELEVATED': (17,   22,   "Nervous — size down, prefer tight setups"),
    'HIGH':     (22,   50,   "Fear — gaps and slippage likely, reduce exposure"),
}


# ─────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────

def get_breadth_data():
    """
    Returns:
        vix              : float | None
        vix_label        : str
        vix_description  : str
        sector_returns   : dict {sector_name: 1-month return %}
        strongest_sector : str
        weakest_sector   : str
        positive_sectors : int
        total_sectors    : int
        breadth_score    : int  0-100
        breadth_label    : 'STRONG' | 'NEUTRAL' | 'WEAK'
        notes            : list of str
    """
    vix, vix_label, vix_desc = _fetch_vix()
    sector_returns            = _fetch_sector_returns()
    strongest, weakest, pos   = _analyse_sectors(sector_returns)
    total                     = len(sector_returns)
    breadth_score, breadth_label = _compute_breadth_score(vix, pos, total)

    notes = []
    if vix and vix > 20:
        notes.append(f"VIX {vix:.1f} above 20 — avoid breakout chasing, prefer pullback entries")
    if pos < total * 0.3:
        notes.append("Fewer than 30% of sectors positive — broad market weakness, be defensive")
    if strongest:
        notes.append(f"Focus swing setups in {strongest} sector — strongest 5-day relative strength")

    return {
        'vix':              vix,
        'vix_label':        vix_label,
        'vix_description':  vix_desc,
        'sector_returns':   sector_returns,
        'strongest_sector': strongest,
        'weakest_sector':   weakest,
        'positive_sectors': pos,
        'total_sectors':    total,
        'breadth_score':    breadth_score,
        'breadth_label':    breadth_label,
        'notes':            notes,
    }


# ─────────────────────────────────────────────────────────────
# INTERNALS
# ─────────────────────────────────────────────────────────────

def _fetch_vix():
    """Fetch India VIX via market_data (Angel One → yfinance fallback). Returns (value, label, description)."""
    try:
        from market_data import get_vix
        vix = get_vix()
        if vix is None:
            raise ValueError("vix unavailable")
    except Exception:
        try:
            df = yf.Ticker('^INDIAVIX').history(period='5d')
            if df.empty:
                return None, 'UNKNOWN', 'VIX data unavailable'
            vix = float(df['Close'].iloc[-1])
        except Exception:
            return None, 'UNKNOWN', 'VIX data unavailable'

    for label, (lo, hi, desc) in VIX_THRESHOLDS.items():
        if lo <= vix < hi:
            return vix, label, desc

    return vix, 'HIGH', VIX_THRESHOLDS['HIGH'][2]


def _fetch_sector_returns():
    """
    Fetch 5-day (weekly) returns for each sector index.
    Uses market_data.get_ohlcv_bulk() (Angel One → yfinance fallback).
    Returns dict {sector_name: return_pct}.
    """
    returns = {}
    tickers = list(SECTOR_INDICES.values())   # index tickers like ^CNXIT

    # 1. Try via market_data (Angel One → yfinance fallback)
    try:
        from market_data import get_ohlcv_bulk
        data = get_ohlcv_bulk(tickers, days=10, interval="1d")
    except Exception:
        data = {}

    # 2. For any missing, fallback to direct yfinance batch
    missing = [t for t in tickers if t not in data]
    if missing:
        try:
            raw = yf.download(
                missing,
                period="5d",
                group_by='ticker',
                auto_adjust=True,
                progress=False,
                threads=True,
            )
            single = len(missing) == 1
            for tkr in missing:
                try:
                    df = raw.copy() if single else raw[tkr]
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0)
                    if df is not None and not df.empty:
                        data[tkr] = df
                except Exception:
                    pass
        except Exception:
            pass

    for name, ticker in SECTOR_INDICES.items():
        df = data.get(ticker)
        if df is None or df.empty:
            continue
        try:
            close = df['Close'].dropna()
            if len(close) < 2:
                continue
            ret = float(close.iloc[-1] / close.iloc[0] - 1) * 100
            returns[name] = round(ret, 2)
        except Exception:
            continue

    return returns


def _analyse_sectors(sector_returns):
    """Returns (strongest, weakest, positive_count)."""
    if not sector_returns:
        return None, None, 0

    positive  = sum(1 for v in sector_returns.values() if v > 0)
    sorted_sr = sorted(sector_returns.items(), key=lambda x: x[1], reverse=True)
    strongest = sorted_sr[0][0]  if sorted_sr    else None
    weakest   = sorted_sr[-1][0] if len(sorted_sr) > 1 else None

    return strongest, weakest, positive


def _compute_breadth_score(vix, positive_sectors, total_sectors):
    """Composite breadth score 0-100."""
    if total_sectors == 0:
        return 50, 'NEUTRAL'

    breadth_ratio = positive_sectors / total_sectors  # 0.0 – 1.0

    # VIX component (inverted — high VIX = bad)
    if vix is None:
        vix_score = 50
    elif vix < 13:
        vix_score = 90
    elif vix < 17:
        vix_score = 70
    elif vix < 22:
        vix_score = 40
    else:
        vix_score = 15

    score = int(breadth_ratio * 60 + vix_score * 0.4)
    score = max(0, min(100, score))

    if score >= 65:
        label = 'STRONG'
    elif score >= 40:
        label = 'NEUTRAL'
    else:
        label = 'WEAK'

    return score, label


# ─────────────────────────────────────────────────────────────
# PRINTER
# ─────────────────────────────────────────────────────────────

def print_breadth_panel(data=None):
    if data is None:
        data = get_breadth_data()

    W = 72
    print(f"\n{'─' * W}")
    print(f"  SECTION 5 — MARKET BREADTH")
    print(f"{'─' * W}")

    # VIX
    if data['vix']:
        vix_icons = {'LOW': '🟢', 'MODERATE': '🟢', 'ELEVATED': '🟡', 'HIGH': '🔴', 'UNKNOWN': '⚪'}
        icon = vix_icons.get(data['vix_label'], '⚪')
        print(f"  India VIX      : {icon} {data['vix']:.1f}  —  {data['vix_description']}")
    else:
        print(f"  India VIX      : Unavailable")

    # Breadth score
    bl_icons = {'STRONG': '🟢', 'NEUTRAL': '🟡', 'WEAK': '🔴'}
    bl_icon  = bl_icons.get(data['breadth_label'], '⚪')
    print(f"  Breadth Score  : {data['breadth_score']} / 100  {bl_icon} {data['breadth_label']}")
    print(f"  Positive Sectors: {data['positive_sectors']} / {data['total_sectors']}")

    if data['strongest_sector']:
        print(f"  Strongest Sector: {data['strongest_sector']}  ({data['sector_returns'].get(data['strongest_sector'], 0):+.1f}% / month)")
    if data['weakest_sector']:
        print(f"  Weakest Sector  : {data['weakest_sector']}  ({data['sector_returns'].get(data['weakest_sector'], 0):+.1f}% / month)")

    # Sector table
    if data['sector_returns']:
        print(f"\n  Sector Returns (1 Month):")
        for name, ret in sorted(data['sector_returns'].items(), key=lambda x: -x[1]):
            icon  = '▲' if ret >= 0 else '▼'
            bar   = '█' * min(20, int(abs(ret) / 1.5))
            print(f"    {name:<10}  {icon} {ret:+.1f}%  {bar}")

    if data['notes']:
        print()
        for note in data['notes']:
            print(f"  → {note}")


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    print("Fetching market breadth data...")
    d = get_breadth_data()
    print_breadth_panel(d)
    print()
