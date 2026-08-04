#!/usr/bin/env python3
"""
universe.py — Dynamic NSE stock universe builder

Reads EQUITY_L.csv and applies quantitative filters to produce a high-quality,
liquid, tradable universe. Result is cached in universe_cache.json and reused
for CACHE_TTL_DAYS before a rebuild is triggered.

Filters applied (in order):
  1. NSE EQ series only (excludes BE/BZ/preference shares/suspended)
  2. Listed >= MIN_LISTING_MONTHS ago (established price history)
  3. Name-based exclusion of ETFs, REITs, InvITs, and fund products
  4. Average daily traded value >= MIN_DAILY_VALUE_CR crore (60-day window)
  5. Minimum MIN_BARS of price bars present (data-quality gate)

Target output: ~1,200–1,600 liquid, tradable NSE stocks.

Usage:
    from universe import get_universe
    symbols = get_universe()            # fast — loads from cache

    python3 universe.py --refresh       # force full rebuild (~15–20 min)
    python3 universe.py --stats         # show cache metadata
    python3 universe.py --refresh --verbose   # show filtered-out stocks too
"""

import os
import sys
import csv
import json
import argparse
import datetime

import pandas as pd
import yfinance as yf

# ── Paths ──────────────────────────────────────────────────────────────────────
_DIR       = os.path.dirname(os.path.abspath(__file__))
EQUITY_CSV = os.path.join(_DIR, 'EQUITY_L.csv')
CACHE_FILE = os.path.join(_DIR, 'universe_cache.json')

# ── Cache versioning ───────────────────────────────────────────────────────────
# v1: original schema
# v2: added build_seconds, build_summary (candidates/qualified/failed/success_rate/failure_symbols)
# v3: added build_summary.downloaded + excluded_liquidity; previous_build_summary; retry logic
CACHE_VERSION = 3

# ── Thresholds ─────────────────────────────────────────────────────────────────
CACHE_TTL_DAYS     = 7     # Rebuild weekly
MIN_LISTING_MONTHS = 12    # ≥12 months of listing history
MIN_DAILY_VALUE_CR = 5.0   # Avg daily traded value ≥ ₹5 crore
MIN_BARS           = 50    # Minimum bars in 60-day download (data quality)
BATCH_SIZE         = 250   # Symbols per yfinance batch

# Name-based exclusion keywords (applied to uppercase company name)
_EXCLUDE_KW = [
    ' ETF', 'ETF ', '-ETF', 'EXCHANGE TRADED FUND', 'EXCHANGE TRADED SCHEME',
    'LIQUID BEE', 'NIFTY BEE', 'GOLD BEE', 'JUNIOR BEE', 'BANK BEE',
    'SENSEX ETF', 'GILT ETF', 'BOND ETF',
    'REIT', 'INVIT', 'INV IT', 'INVIIT',
    'INFRASTRUCTURE INVESTMENT TRUST', 'INFRASTRUCTURE TRUST',
    'REAL ESTATE INVESTMENT TRUST', 'REAL ESTATE TRUST',
    'FUND OF FUND', ' FOF ',
    'FIXED MATURITY PLAN', 'CAPITAL PROTECTION',
    'INTERVAL FUND', 'CLOSE ENDED',
]


# ── Step 1: CSV + static filters ───────────────────────────────────────────────

def _read_candidates(path=EQUITY_CSV):
    """
    Parse EQUITY_L.csv. Returns list of NSE symbols that pass static filters:
      - EQ series
      - Listed >= 12 months ago
      - Name does not match exclusion keywords
    """
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"EQUITY_L.csv not found at:\n  {path}\n\n"
            "Download from NSE:\n"
            "  https://www.nseindia.com/market-data/securities-available-for-trading\n"
            "Place the file in the screener directory and re-run:\n"
            "  python3 universe.py --refresh"
        )

    cutoff = datetime.date.today() - datetime.timedelta(days=MIN_LISTING_MONTHS * 30)
    candidates = []

    with open(path, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            sym    = row.get('SYMBOL', '').strip()
            series = row.get(' SERIES', '').strip()
            name   = row.get('NAME OF COMPANY', '').strip().upper()
            date_s = row.get(' DATE OF LISTING', '').strip()

            if not sym or series != 'EQ':
                continue

            if any(kw in name for kw in _EXCLUDE_KW):
                continue

            try:
                listed = datetime.datetime.strptime(date_s, '%d-%b-%Y').date()
                if listed > cutoff:
                    continue
            except ValueError:
                continue

            candidates.append(sym)

    return candidates


# ── Step 2: Batch OHLCV download ───────────────────────────────────────────────

def _download_single(sym):
    """Download one ticker individually (retry fallback). Returns DataFrame or None."""
    try:
        df = yf.download(f'{sym}.NS', period='80d', interval='1d',
                         progress=False, auto_adjust=True)
        if df is not None and not df.empty:
            df = df.dropna(subset=['Close', 'Volume'])
            if not df.empty:
                return df
    except Exception:
        pass
    return None


def _download_batch(symbols):
    """Download 80d of daily OHLCV for a batch. Returns {sym: DataFrame}."""
    tickers = [f'{s}.NS' for s in symbols]
    try:
        raw = yf.download(
            tickers,
            period='80d',
            interval='1d',
            progress=False,
            auto_adjust=True,
            group_by='ticker',
        )
    except Exception:
        return {}

    result = {}
    multi = len(symbols) > 1

    for sym in symbols:
        try:
            df = raw[f'{sym}.NS'] if multi else raw
            if df is not None and not df.empty:
                df = df.dropna(subset=['Close', 'Volume'])
                if not df.empty:
                    result[sym] = df
        except Exception:
            pass

    return result


# ── Step 3: Value filter ───────────────────────────────────────────────────────

def _avg_daily_value_cr(df):
    """Return average daily traded value in crore rupees."""
    if df is None or len(df) < MIN_BARS:
        return 0.0
    return float((df['Volume'] * df['Close']).mean()) / 1e7


# ── Builder ────────────────────────────────────────────────────────────────────

def build_universe(verbose=False):
    """
    Full rebuild: CSV → static filters → batch download → value filter → cache.
    Takes ~15–20 minutes on first run.
    Returns sorted list of symbols.
    """
    import time
    t_start = time.monotonic()

    print("\nBuilding stock universe from EQUITY_L.csv")
    print("=" * 60)

    # Static filters
    candidates = _read_candidates()
    print(f"  EQ series + listing age + name filter : {len(candidates):>5} stocks")

    # Batch download
    print(f"  Downloading 80d OHLCV (batches of {BATCH_SIZE}):")
    price_data = {}
    batches = [candidates[i:i + BATCH_SIZE] for i in range(0, len(candidates), BATCH_SIZE)]
    for idx, batch in enumerate(batches, 1):
        print(f"    Batch {idx}/{len(batches)} ({len(batch)} symbols)...", end=' ', flush=True)
        got = _download_batch(batch)
        price_data.update(got)
        print(f"{len(got)} fetched")

    batch_failures = [s for s in candidates if s not in price_data]

    # Retry each failed ticker individually (recovers transient provider errors)
    if batch_failures:
        print(f"  Retrying {len(batch_failures)} failed ticker(s) individually...", end=' ', flush=True)
        recovered = 0
        for sym in batch_failures:
            df = _download_single(sym)
            if df is not None:
                price_data[sym] = df
                recovered += 1
        print(f"{recovered} recovered")

    failure_symbols = sorted(s for s in candidates if s not in price_data)
    print(f"  Downloaded         : {len(price_data):>5} stocks  ({len(failure_symbols)} still failed)")

    # Value filter
    passed      = []
    rejected    = []
    for sym in candidates:
        df  = price_data.get(sym)
        val = _avg_daily_value_cr(df)
        if df is not None and len(df) >= MIN_BARS and val >= MIN_DAILY_VALUE_CR:
            passed.append(sym)
        else:
            if verbose:
                if df is None:
                    reason = 'no data returned'
                elif len(df) < MIN_BARS:
                    reason = f'only {len(df)} bars (need {MIN_BARS})'
                else:
                    reason = f'avg value ₹{val:.2f}cr < ₹{MIN_DAILY_VALUE_CR}cr'
                rejected.append((sym, reason))

    if verbose and rejected:
        print(f"\n  Rejected ({len(rejected)}):")
        for sym, reason in rejected[:60]:
            print(f"    {sym:<16} {reason}")
        if len(rejected) > 60:
            print(f"    ... and {len(rejected) - 60} more")

    passed = sorted(passed)
    build_seconds = round(time.monotonic() - t_start)

    # Read previous build_summary before overwriting (for health report comparison)
    previous_build_summary = None
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE) as _f:
                _old = json.load(_f)
            previous_build_summary = _old.get('build_summary')
        except Exception:
            pass

    downloaded        = len(price_data)
    excluded_liquidity = downloaded - len(passed)

    # Write cache
    cache = {
        'cache_version': CACHE_VERSION,
        'built_at':      datetime.datetime.now().isoformat(timespec='seconds'),
        'build_seconds': build_seconds,
        'filters': {
            'min_listing_months': MIN_LISTING_MONTHS,
            'min_daily_value_cr': MIN_DAILY_VALUE_CR,
            'min_bars':           MIN_BARS,
        },
        'build_summary': {
            'candidates':        len(candidates),
            'downloaded':        downloaded,
            'qualified':         len(passed),
            'excluded_liquidity': excluded_liquidity,
            'failed':            len(failure_symbols),
            'success_rate':      round(downloaded / len(candidates) * 100, 2) if candidates else 0.0,
            'failure_symbols':   failure_symbols,
        },
        'previous_build_summary': previous_build_summary,
        'symbol_count': len(passed),
        'symbols':      passed,
    }
    with open(CACHE_FILE, 'w') as f:
        json.dump(cache, f, indent=2)

    print(f"\n  Universe: {len(passed)} stocks passed all filters")
    print(f"  Cache   : {CACHE_FILE}")
    print(f"  Build   : {build_seconds}s")
    print("=" * 60)
    return passed


# ── Public API ─────────────────────────────────────────────────────────────────

def get_universe(force_refresh=False):
    """
    Return the filtered universe as a list of NSE symbols.
    Loads from cache if fresh; triggers build_universe() if stale or missing.
    Never raises on import — returns empty list on catastrophic failure.
    """
    if not force_refresh and os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE) as f:
                cache = json.load(f)
            built      = datetime.datetime.fromisoformat(cache['built_at'])
            age_days   = (datetime.datetime.now() - built).days
            version_ok = cache.get('cache_version') == CACHE_VERSION
            if not version_ok:
                import sys as _sys
                print(
                    f"[universe] cache version mismatch "
                    f"(stored={cache.get('cache_version')} current={CACHE_VERSION}) — rebuilding",
                    file=_sys.stderr,
                )
            elif age_days < CACHE_TTL_DAYS:
                return cache['symbols']
        except (KeyError, ValueError, json.JSONDecodeError):
            pass

    try:
        return build_universe()
    except Exception as e:
        print(f"[universe] build failed: {e}", file=sys.stderr)
        return []


def cache_stats():
    """Return cache metadata dict, or None if no cache exists."""
    if not os.path.exists(CACHE_FILE):
        return None
    try:
        with open(CACHE_FILE) as f:
            cache = json.load(f)
        built    = datetime.datetime.fromisoformat(cache['built_at'])
        age_days = (datetime.datetime.now() - built).days
        return {
            'cache_version':         cache.get('cache_version', 1),
            'built_at':              cache['built_at'],
            'age_days':              age_days,
            'symbol_count':          cache['symbol_count'],
            'filters':               cache['filters'],
            'expires_in':            max(0, CACHE_TTL_DAYS - age_days),
            'build_seconds':         cache.get('build_seconds'),
            'build_summary':         cache.get('build_summary'),
            'previous_build_summary': cache.get('previous_build_summary'),
        }
    except Exception:
        return None


# ── CLI ────────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='NSE dynamic stock universe builder',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 universe.py --stats           # check cache age\n"
            "  python3 universe.py --refresh         # force full rebuild\n"
            "  python3 universe.py --refresh --verbose  # see filtered-out stocks\n"
        ),
    )
    parser.add_argument('--refresh', action='store_true', help='Force full rebuild')
    parser.add_argument('--verbose', action='store_true', help='Show rejected stocks')
    parser.add_argument('--stats',   action='store_true', help='Show cache stats and exit')
    args = parser.parse_args()

    if args.stats:
        s = cache_stats()
        if s:
            built_dt   = datetime.datetime.fromisoformat(s['built_at'])
            refresh_dt = built_dt + datetime.timedelta(days=CACHE_TTL_DAYS)
            print(f"Universe built : {built_dt.strftime('%Y-%m-%d')}")
            print(f"Age            : {s['age_days']} day(s)")
            print(f"Stocks         : {s['symbol_count']}")
            print(f"Next refresh   : {refresh_dt.strftime('%Y-%m-%d')}")
            print(f"Filters        : listing ≥{s['filters']['min_listing_months']}mo  "
                  f"| avg value ≥₹{s['filters']['min_daily_value_cr']}cr  "
                  f"| min {s['filters']['min_bars']} bars")
            bs = s.get('build_summary')
            if bs:
                print(f"")
                print(f"Candidates         : {bs['candidates']}")
                print(f"Downloaded         : {bs.get('downloaded', '—')}")
                print(f"Qualified          : {bs['qualified']}")
                print(f"Excluded (illiquid): {bs.get('excluded_liquidity', bs['candidates'] - bs['qualified'])}")
                print(f"Download failures  : {bs['failed']}  ({bs['success_rate']}% success)")
                if bs['failure_symbols']:
                    print(f"Failed tickers     : {', '.join(bs['failure_symbols'])}")
            if s.get('build_seconds'):
                print(f"Build time         : {s['build_seconds']}s")
        else:
            print("No cache found. Run: python3 universe.py --refresh")
        sys.exit(0)

    syms = get_universe(force_refresh=args.refresh)
    print(f"\nUniverse: {len(syms)} stocks")
    print(f"Sample  : {', '.join(syms[:30])}")
