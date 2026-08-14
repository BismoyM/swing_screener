"""
Multibagger Backtest — Stage 1 Discovery Funnel: historical comparison (DIAGNOSTIC).

⚠️ APPROXIMATE, LOOK-AHEAD CONTAMINATED — NOT a point-in-time backtest.
Basket membership uses today's financials, so this cannot establish that the
funnel would have selected these stocks in 2021-2023. It is a research/diagnostic
experiment, not a validated production component. Do not tune thresholds on it.

Answers: "For each of the past 4-5 years, if we picked the funnel's stocks,
how many became multibaggers (2x / 3x / 5x), and did the fundamental-quality
filter beat a naive small/mid-cap basket?"

────────────────────────────────────────────────────────────────────────────
HONESTY / BIAS LABELS  (read before trusting any number)
────────────────────────────────────────────────────────────────────────────
POINT-IN-TIME (clean, no look-ahead):
  • Prices & forward returns          — yfinance adjusted close.
  • Market cap at formation year Y    — shares back-derived from current
                                        mcap, re-priced with price(Y).
  • Size gate (₹200Cr–₹75,000Cr)      — applied on mcap(Y).

LOOK-AHEAD (explicitly biased, labeled in output):
  • Fundamental-QUALITY membership uses TODAY's financials (screener.in
    scraper cannot give reliable point-in-time fundamentals — see
    MULTIBAGGER_TWO_STAGE_ARCHITECTURE.md: true point-in-time walk-forward
    is blocked until Screener.in API / CMIE Prowess data exists).

SURVIVORSHIP:
  • Universe = today's listed set. Delisted / failed names are absent →
    hit-rates are upward-biased. The CONTROL group shares this bias, so the
    QUALITY-vs-CONTROL *delta* is the meaningful signal, not the absolute.

WHAT IS AND ISN'T PROVEN:
  • Proven cleanly     : forward multibagger rate of a given basket.
  • Proven w/ caveats  : quality-filter edge = QUALITY hit-rate − CONTROL.
  • NOT proven         : that the funnel, run with only-then-known
                         fundamentals, would have produced this exact basket.
────────────────────────────────────────────────────────────────────────────

Usage:
    python3 backtest_multibagger.py                 # quality queue vs sampled control
    python3 backtest_multibagger.py --control-full  # control = whole universe (slow)
    python3 backtest_multibagger.py --years 2021 2022 2023 2024
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import random
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")
log = logging.getLogger("backtest")

# Reuse the funnel's size band so the historical size gate matches production.
try:
    from discovery_funnel import MIN_MARKET_CAP_CR, MAX_MARKET_CAP_CR
except Exception:  # pragma: no cover
    MIN_MARKET_CAP_CR, MAX_MARKET_CAP_CR = 200.0, 75_000.0

DEFAULT_YEARS = [2021, 2022, 2023, 2024]
FWD_HORIZON_YEARS = 2                     # fixed-horizon forward window
BENCHMARKS = {"Nifty50": "^NSEI", "NiftyMidcap50": "^NSEMDCP50"}
MULTIBAGGER_TIERS = (2.0, 3.0, 5.0)
CONTROL_SAMPLE = 250                      # universe sample size for control
QUEUE_FILE = Path("discovery_queue.json")
OUT_CSV = Path("MULTIBAGGER_BACKTEST.csv")
OUT_MD = Path("MULTIBAGGER_BACKTEST_REPORT.md")


# ── price / market-cap data ────────────────────────────────────────────────
# Canonical provider: Angel One via market_data.get_candles_with_source
#   (Angel One → OHLCV cache → Marketstack → yfinance fallback).
# Market-cap "now" snapshot: screener.in fundamentals → yfinance fast_info.
# Provenance is tracked in _PROV and surfaced in the report.
_MAX_HIST_DAYS = 3000          # ~8y — Angel One ONE_DAY practical cap; covers 2018→now
_PROV = {"price": {}, "mcap": {}}
_SNAPSHOT_CACHE = {"loaded": False, "companies": {}}


def _reset_provenance() -> None:
    _PROV["price"] = {}
    _PROV["mcap"] = {}


def _bump(kind: str, source: str) -> None:
    _PROV[kind][source] = _PROV[kind].get(source, 0) + 1


def _yf():
    import yfinance as yf
    return yf


def _screener_snapshot() -> dict:
    if not _SNAPSHOT_CACHE["loaded"]:
        _SNAPSHOT_CACHE["loaded"] = True
        try:
            import screener_bulk
            snap = screener_bulk.load_snapshot() or {}
            # load_snapshot() already returns the companies dict {symbol: {...}}
            _SNAPSHOT_CACHE["companies"] = snap if isinstance(snap, dict) else {}
        except Exception:
            _SNAPSHOT_CACHE["companies"] = {}
    return _SNAPSHOT_CACHE["companies"]


def _mcap_now_cr(symbol: str, price_now: Optional[float]) -> Tuple[Optional[float], str]:
    """Market cap 'now' in crore. Prefer screener fundamentals; fall back to
    yfinance fast_info. Returns (mcap_cr, source)."""
    comp = _screener_snapshot().get(symbol)
    if comp and comp.get("market_cap_cr"):
        try:
            return float(comp["market_cap_cr"]), "screener"
        except Exception:
            pass
    try:
        fi = _yf().Ticker(f"{symbol}.NS").fast_info
        mc = getattr(fi, "market_cap", None)
        if mc is None and hasattr(fi, "get"):
            mc = fi.get("market_cap")
        if mc:
            return float(mc) / 1e7, "yfinance"
    except Exception:
        pass
    return None, "none"


@dataclass
class PriceHistory:
    symbol: str
    monthly: object = None                # pandas Series close indexed by month-end
    mcap_now_cr: Optional[float] = None
    price_now: Optional[float] = None
    listed_from: Optional[datetime] = None
    price_source: str = "none"            # provenance: angel/ohlcv_cache/marketstack/yfinance
    mcap_source: str = "none"             # provenance: screener/yfinance

    def close_on_or_after(self, dt: datetime) -> Optional[Tuple[datetime, float]]:
        if self.monthly is None or len(self.monthly) == 0:
            return None
        s = self.monthly[self.monthly.index >= dt]
        if len(s) == 0:
            return None
        # require the found bar to be within ~4 months of the target
        idx = s.index[0]
        if (idx.year - dt.year) * 12 + (idx.month - dt.month) > 4:
            return None
        v = float(s.iloc[0])
        return (idx.to_pydatetime(), v) if not math.isnan(v) and v > 0 else None

    def shares_out(self) -> Optional[float]:
        if self.mcap_now_cr and self.price_now and self.price_now > 0:
            # shares (in crore) = mcap_cr / price
            return self.mcap_now_cr / self.price_now
        return None

    def mcap_cr_at(self, price: float) -> Optional[float]:
        sh = self.shares_out()
        return sh * price if sh else None


def _to_monthly(close) -> object:
    """Resample a daily close Series to month-end last close (version-stable)."""
    import pandas as pd
    if getattr(close.index, "tz", None) is not None:
        close = close.copy()
        close.index = close.index.tz_localize(None)
    per = close.index.to_period("M")
    monthly = close.groupby(per).last()
    monthly.index = monthly.index.to_timestamp(how="end").normalize()
    return monthly.dropna()


def _fetch_history(symbol: str) -> Optional[PriceHistory]:
    """Monthly close history via the canonical market_data abstraction
    (Angel One primary, yfinance fallback). Records price + mcap provenance."""
    from market_data import get_candles_with_source
    is_index = symbol.startswith("^")
    try:
        df, source = get_candles_with_source(symbol, interval="1d", days=_MAX_HIST_DAYS)
        if df is None or df.empty or "Close" not in df:
            _bump("price", "none")
            return None
        close = df["Close"].dropna()
        if len(close) == 0:
            return None
        monthly = _to_monthly(close)
        if len(monthly) == 0:
            return None
        _bump("price", source)
        ph = PriceHistory(symbol=symbol, monthly=monthly, price_source=source)
        ph.listed_from = monthly.index.min().to_pydatetime()
        ph.price_now = float(monthly.iloc[-1])
        if not is_index:
            mc, msrc = _mcap_now_cr(symbol, ph.price_now)
            ph.mcap_now_cr = mc
            ph.mcap_source = msrc
            _bump("mcap", msrc)
        return ph
    except Exception as e:
        log.debug("history fail %s: %s", symbol, e)
        return None


def load_histories(symbols: List[str], workers: int = 8) -> Dict[str, PriceHistory]:
    out: Dict[str, PriceHistory] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_fetch_history, s): s for s in symbols}
        done = 0
        for f in as_completed(futs):
            done += 1
            ph = f.result()
            if ph:
                out[ph.symbol] = ph
            if done % 50 == 0:
                log.info("  prices %d/%d", done, len(symbols))
    return out


def _benchmark_returns(years: List[int]) -> Dict[str, Dict[int, dict]]:
    """Per benchmark, per formation year: {ret_2y, ret_todate}.
    Benchmarks route through the same canonical abstraction (indices fall back
    to yfinance since Angel has no equity token for them)."""
    res: Dict[str, Dict[int, dict]] = {}
    for name, tk in BENCHMARKS.items():
        sym = tk[:-3] if tk.endswith(".NS") else tk
        ph = _fetch_history(sym)
        if ph is None:
            continue
        res[name] = {}
        for y in years:
            p0 = ph.close_on_or_after(datetime(y, 1, 1))
            if not p0:
                continue
            r_now = ph.price_now / p0[1] if ph.price_now else None
            p2 = ph.close_on_or_after(datetime(y + FWD_HORIZON_YEARS, 1, 1))
            r_2y = (p2[1] / p0[1]) if p2 else None
            res[name][y] = {"ret_2y": r_2y, "ret_todate": r_now}
    return res


# ── candidate sets ─────────────────────────────────────────────────────────
def quality_symbols(top_n: Optional[int] = None) -> List[str]:
    """Funnel's fundamental-quality picks (LOOK-AHEAD on fundamentals).

    Queue is ranked by discovery_score desc; take the top_n slice so the
    basket reflects the funnel's *best* picks, not the whole wide net.
    """
    if QUEUE_FILE.exists():
        try:
            data = json.loads(QUEUE_FILE.read_text())
            rows = data.get("candidates", data if isinstance(data, list) else [])
            syms = [r["symbol"] for r in rows if isinstance(r, dict) and r.get("symbol")]
            if syms:
                return syms[:top_n] if top_n else syms
        except Exception:
            pass
    # Fallback: score the universe live (slow, needs warm screener cache).
    from screener_in import get_multibagger_score
    import universe as _u
    syms = []
    for s in _u.get_universe():
        try:
            r = get_multibagger_score(s)
            if r.get("grade") in ("A", "B"):
                syms.append(s)
        except Exception:
            continue
    return syms[:top_n] if top_n else syms


def control_symbols(sample: Optional[int]) -> List[str]:
    import universe as _u
    uni = list(_u.get_universe())
    if sample and sample < len(uni):
        rnd = random.Random(42)
        return rnd.sample(uni, sample)
    return uni


# ── evaluation ─────────────────────────────────────────────────────────────
@dataclass
class YearStat:
    year: int
    n_eligible: int = 0
    rets_todate: List[float] = field(default_factory=list)
    rets_2y: List[float] = field(default_factory=list)

    def _rate(self, rets: List[float], tier: float) -> Optional[float]:
        if not rets:
            return None
        return 100.0 * sum(1 for r in rets if r >= tier) / len(rets)

    def summary(self) -> dict:
        def med(xs):
            if not xs:
                return None
            xs = sorted(xs)
            n = len(xs)
            return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2
        d = {"year": self.year, "n": self.n_eligible,
             "median_todate": med(self.rets_todate), "median_2y": med(self.rets_2y)}
        for t in MULTIBAGGER_TIERS:
            d[f"pct_{int(t)}x_todate"] = self._rate(self.rets_todate, t)
            d[f"pct_{int(t)}x_2y"] = self._rate(self.rets_2y, t)
        return d


def evaluate_group(histories: Dict[str, PriceHistory], years: List[int]) -> Dict[int, YearStat]:
    stats = {y: YearStat(year=y) for y in years}
    for sym, ph in histories.items():
        for y in years:
            p0 = ph.close_on_or_after(datetime(y, 1, 1))
            if not p0:
                continue                      # not listed by year Y
            mcap_y = ph.mcap_cr_at(p0[1])
            if mcap_y is None or not (MIN_MARKET_CAP_CR <= mcap_y <= MAX_MARKET_CAP_CR):
                continue                      # POINT-IN-TIME size gate
            st = stats[y]
            st.n_eligible += 1
            if ph.price_now:
                st.rets_todate.append(ph.price_now / p0[1])
            p2 = ph.close_on_or_after(datetime(y + FWD_HORIZON_YEARS, 1, 1))
            if p2:
                st.rets_2y.append(p2[1] / p0[1])
    return stats


# ── report ─────────────────────────────────────────────────────────────────
def _fmt_pct(v):
    return f"{v:4.0f}%" if isinstance(v, (int, float)) else "  — "


def _fmt_x(v):
    return f"{v:4.2f}x" if isinstance(v, (int, float)) else "  —  "


def build_report(years, q_stats, c_stats, bench, meta) -> str:
    L = []
    L.append("# MULTIBAGGER BACKTEST — Historical funnel comparison (DIAGNOSTIC)\n")
    L.append("> ⚠️ **Approximate, look-ahead contaminated — NOT a point-in-time backtest.**\n"
             ">\n"
             "> Basket membership is chosen with **today's** financials, so this experiment "
             "**cannot** establish that the funnel would have selected these stocks in "
             "2021–2023. Treat the Q−C gap as a *research signal that the gate logic may "
             "carry selection information* — **not** as a validated edge. Do **not** tune "
             "thresholds or promote the funnel on the basis of these numbers. The real "
             "validation (point-in-time universe → point-in-time fundamentals → funnel → "
             "forward outcomes) is blocked until Screener.in API / CMIE / NSE point-in-time "
             "data exists.\n")
    L.append(f"_Generated: {datetime.now():%Y-%m-%d %H:%M}_\n")
    L.append(f"- Quality basket (funnel picks): **{meta['n_quality']}** symbols "
             f"(fundamental filter = LOOK-AHEAD)")
    L.append(f"- Control basket (universe sample): **{meta['n_control']}** symbols")
    L.append(f"- Forward horizon: **{FWD_HORIZON_YEARS}y** + to-date; "
             f"size gate ₹{MIN_MARKET_CAP_CR:,.0f}–₹{MAX_MARKET_CAP_CR:,.0f} Cr (point-in-time)\n")

    L.append("## Multibagger hit-rate by formation year\n")
    L.append("Q = funnel quality basket · C = control (naive size-band basket). "
             "Higher Q−C = the fundamental filter added edge.\n")
    for horizon, key in (("TO-DATE", "todate"), (f"{FWD_HORIZON_YEARS}-YEAR", "2y")):
        L.append(f"### {horizon} returns\n")
        L.append("| Year | Q n | Q ≥2x | Q ≥3x | Q ≥5x | Q med | C n | C ≥2x | C ≥3x | C ≥5x | C med | "
                 + " | ".join(bench.keys()) + " |")
        L.append("|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|" + "--:|" * len(bench))
        for y in years:
            qs = q_stats[y].summary(); cs = c_stats[y].summary()
            row = [str(y), str(qs["n"]),
                   _fmt_pct(qs[f"pct_2x_{key}"]), _fmt_pct(qs[f"pct_3x_{key}"]),
                   _fmt_pct(qs[f"pct_5x_{key}"]), _fmt_x(qs[f"median_{key}"]),
                   str(cs["n"]),
                   _fmt_pct(cs[f"pct_2x_{key}"]), _fmt_pct(cs[f"pct_3x_{key}"]),
                   _fmt_pct(cs[f"pct_5x_{key}"]), _fmt_x(cs[f"median_{key}"])]
            for bname in bench:
                bv = bench[bname].get(y, {}).get(f"ret_{key}")
                row.append(_fmt_x(bv))
            L.append("| " + " | ".join(row) + " |")
        L.append("")

    L.append("## How to read this\n")
    L.append("- **Q−C edge**: if the quality basket's ≥2x/≥3x rate exceeds the control "
             "and the benchmark multiple, the funnel's fundamental gates added value.")
    L.append("- **Absolute rates are survivorship-inflated** — trust the *delta*, not the level.\n")

    # Data provenance (which provider supplied each field)
    pp = meta.get("prov_price", {}) or {}
    pm = meta.get("prov_mcap", {}) or {}
    def _prov_str(d):
        return ", ".join(f"{k}={v}" for k, v in sorted(d.items(), key=lambda x: -x[1])) or "n/a"
    L.append("## Data provenance\n")
    L.append("- **Prices / returns (canonical = Angel One):** " + _prov_str(pp)
             + "  — via market_data.get_candles_with_source "
               "(Angel One → OHLCV cache → Marketstack → yfinance fallback).")
    L.append("- **Market-cap 'now' snapshot:** " + _prov_str(pm)
             + "  — screener.in fundamentals preferred, yfinance fast_info fallback.")
    L.append("- **Fundamentals (funnel membership):** screener.in only "
             "(Angel One does NOT provide fundamentals).\n")

    L.append("## Bias labels (must-read)\n")
    L.append("- **Point-in-time (clean):** prices, forward returns, market-cap & size gate at year Y.")
    L.append("- **Look-ahead (biased):** fundamental-quality membership uses today's financials.")
    L.append("- **Survivorship:** universe = today's listed set; delisted names absent (both baskets).")
    L.append("- **Not proven:** that the funnel with only-then-known fundamentals yields this basket.")
    L.append("- True point-in-time walk-forward is blocked until Screener.in API / CMIE Prowess "
             "data exists (see MULTIBAGGER_TWO_STAGE_ARCHITECTURE.md).\n")
    return "\n".join(L)


def write_csv(years, q_stats, c_stats):
    import csv
    with OUT_CSV.open("w", newline="") as fh:
        w = csv.writer(fh)
        head = ["group", "year", "n", "median_todate", "median_2y"]
        for t in MULTIBAGGER_TIERS:
            head += [f"pct_{int(t)}x_todate", f"pct_{int(t)}x_2y"]
        w.writerow(head)
        for label, stats in (("quality", q_stats), ("control", c_stats)):
            for y in years:
                s = stats[y].summary()
                row = [label, y, s["n"], s["median_todate"], s["median_2y"]]
                for t in MULTIBAGGER_TIERS:
                    row += [s[f"pct_{int(t)}x_todate"], s[f"pct_{int(t)}x_2y"]]
                w.writerow(row)


# ── main ───────────────────────────────────────────────────────────────────
def run(years: List[int], control_sample: Optional[int], workers: int,
        top_n: Optional[int] = None) -> str:
    _reset_provenance()
    log.info("Loading quality basket (funnel picks)…")
    q_syms = quality_symbols(top_n=top_n)
    log.info("  quality symbols: %d (top_n=%s)", len(q_syms), top_n)
    c_syms = control_symbols(control_sample)
    log.info("  control symbols: %d", len(c_syms))

    all_syms = sorted(set(q_syms) | set(c_syms))
    log.info("Fetching price history for %d unique symbols…", len(all_syms))
    hist = load_histories(all_syms, workers=workers)
    log.info("  histories fetched: %d", len(hist))

    q_hist = {s: hist[s] for s in q_syms if s in hist}
    c_hist = {s: hist[s] for s in c_syms if s in hist}

    log.info("Fetching benchmark returns…")
    bench = _benchmark_returns(years)

    q_stats = evaluate_group(q_hist, years)
    c_stats = evaluate_group(c_hist, years)

    meta = {"n_quality": len(q_hist), "n_control": len(c_hist),
            "prov_price": dict(_PROV["price"]), "prov_mcap": dict(_PROV["mcap"])}
    report = build_report(years, q_stats, c_stats, bench, meta)
    OUT_MD.write_text(report)
    write_csv(years, q_stats, c_stats)
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="Multibagger backtest (approximate walk-forward)")
    ap.add_argument("--years", type=int, nargs="+", default=DEFAULT_YEARS)
    ap.add_argument("--control-full", action="store_true",
                    help="control = whole universe (slow)")
    ap.add_argument("--control-sample", type=int, default=CONTROL_SAMPLE)
    ap.add_argument("--top-n", type=int, default=150,
                    help="use top-N ranked funnel picks as the quality basket")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    sample = None if args.control_full else args.control_sample
    rep = run(args.years, sample, args.workers, top_n=args.top_n)
    print("\n" + rep)
    print(f"\nWrote {OUT_MD} and {OUT_CSV}")
