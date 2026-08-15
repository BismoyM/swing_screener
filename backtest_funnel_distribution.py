#!/usr/bin/env python3
"""Point-in-time Discovery Funnel forward-return distribution analysis.

Analysis/reporting only. Basket membership intentionally reuses backtest_pit's
PIT membership and size-band control logic; funnel thresholds are not changed.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import backtest_pit
from backtest_multibagger import (
    BENCHMARKS,
    _PROV,
    _fetch_history,
    _reset_provenance,
    load_histories,
)
from universe import get_universe

log = logging.getLogger("funnel_distribution")

DEFAULT_YEARS = [2021, 2022, 2023, 2024]
HORIZONS = [("12M", 12), ("18M", 18), ("24M", 24)]
OUT_MD = Path("DISCOVERY_FUNNEL_RETURN_DISTRIBUTION_REPORT.md")
OUT_CSV = Path("DISCOVERY_FUNNEL_RETURN_DISTRIBUTION.csv")

BUCKETS = [
    ("<0%", None, 0.0),
    ("0-30%", 0.0, 0.30),
    ("30-50%", 0.30, 0.50),
    ("50-100%", 0.50, 1.00),
    ("100-200%", 1.00, 2.00),
    ("200-300%", 2.00, 3.00),
    ("300%+", 3.00, None),
]
THRESHOLDS = [(">=30%", 0.30), (">=50%", 0.50), (">=100%", 1.00), (">=200%", 2.00), (">=300%", 3.00)]


@dataclass
class ReturnObs:
    symbol: str
    ret: float
    max_dd: Optional[float]
    start_date: datetime
    end_date: datetime


@dataclass
class DistStat:
    group: str
    year: int
    horizon_label: str
    horizon_months: int
    raw_n: int = 0
    size_n: int = 0
    n: int = 0
    missing_start: int = 0
    missing_end: int = 0
    insufficient_data: bool = False
    obs: List[ReturnObs] = field(default_factory=list)

    def returns(self) -> List[float]:
        return [o.ret for o in self.obs]

    def summary(self) -> dict:
        rs = self.returns()
        dds = [o.max_dd for o in self.obs if o.max_dd is not None]
        if not rs:
            return {
                "avg": None, "median": None, "worst": None, "best": None,
                "avg_max_dd": None, "worst_max_dd": None,
            }
        return {
            "avg": sum(rs) / len(rs),
            "median": statistics.median(rs),
            "worst": min(rs),
            "best": max(rs),
            "avg_max_dd": (sum(dds) / len(dds)) if dds else None,
            "worst_max_dd": min(dds) if dds else None,
        }

    def bucket_rate(self, low: Optional[float], high: Optional[float]) -> Optional[float]:
        rs = self.returns()
        if not rs:
            return None
        hits = 0
        for r in rs:
            if low is not None and r < low:
                continue
            if high is not None and r >= high:
                continue
            hits += 1
        return 100.0 * hits / len(rs)

    def threshold_rate(self, threshold: float) -> Optional[float]:
        rs = self.returns()
        if not rs:
            return None
        return 100.0 * sum(1 for r in rs if r >= threshold) / len(rs)


def add_months(dt: datetime, months: int) -> datetime:
    month = dt.month - 1 + months
    year = dt.year + month // 12
    month = month % 12 + 1
    day = min(dt.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
                       31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return datetime(year, month, day)


def _max_drawdown(ph, start_dt: datetime, end_dt: datetime) -> Optional[float]:
    if ph.monthly is None or len(ph.monthly) == 0:
        return None
    s = ph.monthly[(ph.monthly.index >= start_dt) & (ph.monthly.index <= end_dt)]
    if len(s) < 2:
        return None
    peak = -math.inf
    worst = 0.0
    for v in s:
        val = float(v)
        if val <= 0 or math.isnan(val):
            continue
        peak = max(peak, val)
        if peak > 0:
            worst = min(worst, val / peak - 1.0)
    return worst


def build_membership(years: List[int], workers: int):
    if not backtest_pit.HISTORY_JSON.exists():
        raise FileNotFoundError("%s not found; run python3 pit_fetch.py first" % backtest_pit.HISTORY_JSON)
    payload = json.loads(backtest_pit.HISTORY_JSON.read_text())
    companies = payload.get("companies", {})
    universe = list(get_universe())

    q_symbols: Dict[int, List[str]] = {}
    coverage: Dict[int, int] = {}
    insufficient: Dict[int, int] = {}
    quality_raw: Dict[int, int] = {}

    for y in years:
        cov = ins = raw = 0
        qs: List[str] = []
        for sym in universe:
            row = companies.get(sym)
            if not isinstance(row, dict):
                ins += 1
                continue
            d = backtest_pit.pit_decision(sym, row, y)
            if d.enough_history:
                cov += 1
            else:
                ins += 1
            if d.passed:
                raw += 1
                qs.append(sym)
        q_symbols[y] = qs
        coverage[y] = cov
        insufficient[y] = ins
        quality_raw[y] = raw

    all_symbols = sorted(set(universe) | set().union(*[set(v) for v in q_symbols.values()]))
    _reset_provenance()
    log.info("Fetching price histories for %d symbols…", len(all_symbols))
    hist = load_histories(all_symbols, workers=workers)
    log.info("Histories fetched: %d", len(hist))

    q_size: Dict[int, List[str]] = {}
    c_size: Dict[int, List[str]] = {}
    for y in years:
        q_size[y] = [s for s in q_symbols[y] if s in hist and backtest_pit._has_valid_price_and_size(hist[s], y)]
        c_size[y] = [s for s in universe if s in hist and backtest_pit._has_valid_price_and_size(hist[s], y)]
    return universe, hist, q_symbols, q_size, c_size, coverage, insufficient, quality_raw


def evaluate_symbols(group: str, year: int, horizon_label: str, horizon_months: int,
                     symbols: List[str], hist: dict, raw_n: int) -> DistStat:
    stat = DistStat(group=group, year=year, horizon_label=horizon_label,
                    horizon_months=horizon_months, raw_n=raw_n, size_n=len(symbols))
    start_target = datetime(year, 1, 1)
    end_target = add_months(start_target, horizon_months)
    now = datetime.now()
    if end_target > now:
        stat.insufficient_data = True
        return stat
    for sym in symbols:
        ph = hist.get(sym)
        if ph is None:
            stat.missing_start += 1
            continue
        p0 = ph.close_on_or_after(start_target)
        if not p0:
            stat.missing_start += 1
            continue
        p1 = ph.close_on_or_after(end_target)
        if not p1:
            stat.missing_end += 1
            continue
        ret = p1[1] / p0[1] - 1.0
        dd = _max_drawdown(ph, p0[0], p1[0])
        stat.obs.append(ReturnObs(sym, ret, dd, p0[0], p1[0]))
    stat.n = len(stat.obs)
    return stat


def benchmark_returns(years: List[int]) -> Dict[str, Dict[Tuple[int, str], Optional[float]]]:
    out: Dict[str, Dict[Tuple[int, str], Optional[float]]] = {}
    for name, ticker in BENCHMARKS.items():
        sym = ticker[:-3] if ticker.endswith(".NS") else ticker
        ph = _fetch_history(sym)
        out[name] = {}
        for y in years:
            for label, months in HORIZONS:
                val = None
                if ph is not None:
                    p0 = ph.close_on_or_after(datetime(y, 1, 1))
                    p1 = ph.close_on_or_after(add_months(datetime(y, 1, 1), months))
                    if p0 and p1:
                        val = p1[1] / p0[1] - 1.0
                out[name][(y, label)] = val
    return out


def fmt_pct(v: Optional[float], decimals: int = 1) -> str:
    return "—" if v is None else ("%+.*f%%" % (decimals, v * 100.0))


def fmt_rate(v: Optional[float]) -> str:
    return "—" if v is None else "%.1f%%" % v


def fmt_pp(v: Optional[float]) -> str:
    return "—" if v is None else "%+.1fpp" % v


def edge(q: Optional[float], c: Optional[float]) -> Optional[float]:
    if q is None or c is None:
        return None
    return q - c


def interpretation(q: DistStat, c: DistStat) -> str:
    q30 = q.threshold_rate(0.30); c30 = c.threshold_rate(0.30)
    q50 = q.threshold_rate(0.50); c50 = c.threshold_rate(0.50)
    q100 = q.threshold_rate(1.00); c100 = c.threshold_rate(1.00)
    qlose = q.bucket_rate(None, 0.0); close = c.bucket_rate(None, 0.0)
    qmid = sum(x for x in [q.bucket_rate(0.30, 0.50), q.bucket_rate(0.50, 1.00)] if x is not None)
    cmid = sum(x for x in [c.bucket_rate(0.30, 0.50), c.bucket_rate(0.50, 1.00)] if x is not None)
    qs = q.summary(); cs = c.summary()
    avg_edge = edge(qs["avg"] * 100.0 if qs["avg"] is not None else None,
                    cs["avg"] * 100.0 if cs["avg"] is not None else None)
    parts = []
    if qlose is not None and close is not None:
        parts.append("fewer losers" if qlose < close else "more/equal losers")
    if qmid > cmid:
        parts.append("more 30-100% winners")
    else:
        parts.append("no 30-100% winner lift")
    if q30 is not None and c30 is not None and q50 is not None and c50 is not None:
        if q30 > c30 and q50 > c50 and (avg_edge is None or avg_edge > 0):
            verdict = "distribution shifted upward"
        elif q100 is not None and c100 is not None and q100 > c100 and (q30 <= c30 or q50 <= c50):
            verdict = "edge concentrated in large winners, not the whole distribution"
        else:
            verdict = "matched or lagged control"
    else:
        verdict = "insufficient comparable data"
    return "%s: %s; %s." % (q.horizon_label, verdict, "; ".join(parts))


def build_report(years: List[int], stats: Dict[Tuple[int, str, str], DistStat], bench: dict,
                 coverage: dict, insufficient: dict, quality_raw: dict, meta: dict) -> str:
    lines: List[str] = []
    lines.append("# Discovery Funnel Forward-Return Distribution (PIT Membership)\n")
    lines.append("> **Caveats:** PIT membership is based on annual fundamentals sliced to fiscal-year labels <= formation year, but remains **PIT modulo restatements**. Universe is today's listed stocks, so results have **survivorship bias**. Earlier years have uneven price/fundamental history. Prices use the existing `backtest_multibagger` history path; forward prices are outcomes, not selection inputs. This is analysis only, not threshold tuning or validation.\n")
    lines.append("_Generated: %s_\n" % datetime.now().strftime("%Y-%m-%d %H:%M"))
    lines.append("## Headline cumulative hit-rates\n")
    for label in ("12M", "24M"):
        lines.append("### %s: Funnel vs Control cumulative hit-rates" % label)
        lines.append("| Year | F >=30 | C >=30 | edge | F >=50 | C >=50 | edge | F >=100 | C >=100 | edge | F avg | C avg | F med | C med |")
        lines.append("|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|")
        for y in years:
            q = stats[(y, label, "Funnel")]; c = stats[(y, label, "Control")]
            qs = q.summary(); cs = c.summary()
            row = [str(y)]
            for th in (0.30, 0.50, 1.00):
                qr = q.threshold_rate(th); cr = c.threshold_rate(th)
                row += [fmt_rate(qr), fmt_rate(cr), fmt_pp(edge(qr, cr))]
            row += [fmt_pct(qs["avg"]), fmt_pct(cs["avg"]), fmt_pct(qs["median"]), fmt_pct(cs["median"])]
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")

    lines.append("## Detailed distribution by formation year and horizon\n")
    for y in years:
        lines.append("## Formation year %d\n" % y)
        lines.append("Coverage: enough PIT fundamental history **%d**, insufficient/no PIT row **%d**, PIT-quality before price/size **%d**.\n" % (coverage[y], insufficient[y], quality_raw[y]))
        year_notes = []
        for label, _months in HORIZONS:
            q = stats[(y, label, "Funnel")]; c = stats[(y, label, "Control")]
            lines.append("### %s horizon" % label)
            if q.insufficient_data or c.insufficient_data:
                lines.append("Insufficient data for this horizon.\n")
                continue
            b50 = bench.get("Nifty50", {}).get((y, label))
            bmid = bench.get("NiftyMidcap50", {}).get((y, label))
            lines.append("Reference returns: Nifty50 **%s**, NiftyMidcap50 **%s**.\n" % (fmt_pct(b50), fmt_pct(bmid)))
            lines.append("| Bucket | Funnel | Control | Edge |")
            lines.append("|---|--:|--:|--:|")
            for bname, low, high in BUCKETS:
                qr = q.bucket_rate(low, high); cr = c.bucket_rate(low, high)
                lines.append("| %s | %s | %s | %s |" % (bname, fmt_rate(qr), fmt_rate(cr), fmt_pp(edge(qr, cr))))
            lines.append("\n| Threshold | Funnel | Control | Edge |")
            lines.append("|---|--:|--:|--:|")
            for tname, th in THRESHOLDS:
                qr = q.threshold_rate(th); cr = c.threshold_rate(th)
                lines.append("| %s | %s | %s | %s |" % (tname, fmt_rate(qr), fmt_rate(cr), fmt_pp(edge(qr, cr))))
            qs = q.summary(); cs = c.summary()
            lines.append("\n| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |")
            lines.append("|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|")
            for st, ss in ((q, qs), (c, cs)):
                lines.append("| %s | %d | %d | %d | %d | %s | %s | %s | %s | %s | %s |" % (
                    st.group, st.size_n, st.n, st.missing_start, st.missing_end,
                    fmt_pct(ss["avg"]), fmt_pct(ss["median"]), fmt_pct(ss["worst"]), fmt_pct(ss["best"]),
                    fmt_pct(ss["avg_max_dd"]), fmt_pct(ss["worst_max_dd"])))
            note = interpretation(q, c)
            year_notes.append(note)
            lines.append("\nInterpretation: %s\n" % note)
        lines.append("**Year read-through:** " + " ".join(year_notes) + "\n")

    lines.append("## Coverage notes\n")
    lines.append("| Year | Horizon | Funnel basket n | Funnel return n | Funnel dropped | Control basket n | Control return n | Control dropped |")
    lines.append("|---|---:|--:|--:|--:|--:|--:|--:|")
    for y in years:
        for label, _ in HORIZONS:
            q = stats[(y, label, "Funnel")]; c = stats[(y, label, "Control")]
            lines.append("| %d | %s | %d | %d | %d | %d | %d | %d |" % (
                y, label, q.size_n, q.n, q.missing_start + q.missing_end,
                c.size_n, c.n, c.missing_start + c.missing_end))

    def prov_str(d):
        return ", ".join("%s=%s" % (k, v) for k, v in sorted(d.items(), key=lambda x: -x[1])) or "n/a"
    lines.append("\n## Data provenance\n")
    lines.append("- Prices / returns: %s." % prov_str(meta.get("prov_price", {})))
    lines.append("- Market-cap now for back-derived shares: %s." % prov_str(meta.get("prov_mcap", {})))
    lines.append("- Fundamentals: Screener.in annual tables cached in `data/imports/pit_history.json`.")
    lines.append("- Membership: imported `backtest_pit.pit_decision()` and `backtest_pit._has_valid_price_and_size()`; no funnel thresholds changed.\n")
    return "\n".join(lines)


def write_csv(stats: Dict[Tuple[int, str, str], DistStat], bench: dict) -> None:
    with OUT_CSV.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["year", "horizon", "group", "metric", "bucket_or_threshold", "value_pct", "edge_pp",
                    "basket_n", "return_n", "missing_start", "missing_end", "nifty50_return_pct", "niftymidcap50_return_pct"])
        for y, label, group in sorted(stats.keys()):
            st = stats[(y, label, group)]
            other_group = "Control" if group == "Funnel" else "Funnel"
            other = stats.get((y, label, other_group))
            b50 = bench.get("Nifty50", {}).get((y, label))
            bmid = bench.get("NiftyMidcap50", {}).get((y, label))
            for bname, low, high in BUCKETS:
                val = st.bucket_rate(low, high)
                oth = other.bucket_rate(low, high) if other else None
                e = edge(val, oth) if group == "Funnel" else None
                w.writerow([y, label, group, "bucket", bname, val, e, st.size_n, st.n,
                            st.missing_start, st.missing_end,
                            b50 * 100.0 if b50 is not None else None,
                            bmid * 100.0 if bmid is not None else None])
            for tname, th in THRESHOLDS:
                val = st.threshold_rate(th)
                oth = other.threshold_rate(th) if other else None
                e = edge(val, oth) if group == "Funnel" else None
                w.writerow([y, label, group, "threshold", tname, val, e, st.size_n, st.n,
                            st.missing_start, st.missing_end,
                            b50 * 100.0 if b50 is not None else None,
                            bmid * 100.0 if bmid is not None else None])
            ss = st.summary()
            for key in ("avg", "median", "worst", "best", "avg_max_dd", "worst_max_dd"):
                val = ss[key]
                w.writerow([y, label, group, "summary", key, val * 100.0 if val is not None else None,
                            None, st.size_n, st.n, st.missing_start, st.missing_end,
                            b50 * 100.0 if b50 is not None else None,
                            bmid * 100.0 if bmid is not None else None])


def run(years: List[int], workers: int) -> str:
    universe, hist, q_raw, q_size, c_size, coverage, insufficient, quality_raw = build_membership(years, workers)
    log.info("Fetching benchmarks…")
    bench = benchmark_returns(years)

    stats: Dict[Tuple[int, str, str], DistStat] = {}
    for y in years:
        for label, months in HORIZONS:
            stats[(y, label, "Funnel")] = evaluate_symbols("Funnel", y, label, months, q_size[y], hist, len(q_raw[y]))
            stats[(y, label, "Control")] = evaluate_symbols("Control", y, label, months, c_size[y], hist, len(universe))

    meta = {"prov_price": dict(_PROV["price"]), "prov_mcap": dict(_PROV["mcap"])}
    report = build_report(years, stats, bench, coverage, insufficient, quality_raw, meta)
    OUT_MD.write_text(report)
    write_csv(stats, bench)
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="PIT Discovery Funnel return distribution analysis")
    ap.add_argument("--years", type=int, nargs="+", default=DEFAULT_YEARS)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    print(run(args.years, args.workers))
    print("\nWrote %s and %s" % (OUT_MD, OUT_CSV))
