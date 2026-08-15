#!/usr/bin/env python3
"""Point-in-time membership backtest for the Stage-1 Discovery Funnel.

Membership is rebuilt from Screener.in annual history sliced to fiscal years
whose label year is <= the formation year. This removes the dominant
look-ahead in backtest_multibagger.py, subject to restatement/survivorship
caveats documented in the generated report.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from backtest_multibagger import (
    FWD_HORIZON_YEARS,
    MULTIBAGGER_TIERS,
    YearStat,
    _PROV,
    _benchmark_returns,
    _reset_provenance,
    evaluate_group,
    load_histories,
)
from discovery_funnel import (
    GROWTH_SIGNALS,
    MAX_MARKET_CAP_CR,
    MAX_PE,
    MAX_PLEDGING_PCT,
    MAX_PROMOTER_DROP_4Q,
    MIN_MARKET_CAP_CR,
    _business_type,
    _discovery_score,
    _sector_for,
)
from universe import get_universe

log = logging.getLogger("backtest_pit")

DEFAULT_YEARS = [2021, 2022, 2023, 2024]
HISTORY_JSON = Path("data/imports/pit_history.json")
OUT_MD = Path("MULTIBAGGER_PIT_BACKTEST_REPORT.md")
OUT_CSV = Path("MULTIBAGGER_PIT_BACKTEST.csv")


@dataclass
class PitDecision:
    symbol: str
    year: int
    enough_history: bool
    passed: bool = False
    reject_reason: str = ""
    signals: List[str] = field(default_factory=list)
    fundamentals: dict = field(default_factory=dict)


def _label_year(label: object) -> Optional[int]:
    text = str(label or "").strip()
    if not text or text.upper() == "TTM":
        return None
    m = re.search(r"(19|20)\d{2}", text)
    return int(m.group(0)) if m else None


def _series_asof(row: dict, value_key: str, years_key: str, formation_year: int) -> List[Optional[float]]:
    vals = row.get(value_key) or []
    years = row.get(years_key) or row.get("years") or []
    if not isinstance(vals, list) or not isinstance(years, list):
        return []
    out: List[Optional[float]] = []
    for label, val in zip(years, vals):
        yy = _label_year(label)
        if yy is not None and yy <= formation_year:
            out.append(val)
    return out


def _growth_pct(vals: List[Optional[float]]) -> Optional[float]:
    """Mirror screener_in._growth_pct: total growth from first valid to latest."""
    clean = [x for x in vals if x is not None and x != 0]
    if len(clean) < 2:
        return None
    try:
        return round((clean[-1] / clean[0] - 1) * 100, 1)
    except ZeroDivisionError:
        return None


def _latest(vals: List[Optional[float]]) -> Optional[float]:
    for v in reversed(vals):
        if v is not None:
            return v
    return None


def _fcf_streak(vals: List[Optional[float]]) -> int:
    n = 0
    for v in reversed(vals[-5:]):
        if v is not None and v > 0:
            n += 1
        else:
            break
    return n


def _debt_signal(vals: List[Optional[float]]) -> str:
    debt_yoy = _growth_pct(vals[-5:])
    if debt_yoy is None:
        return "UNKNOWN"
    if debt_yoy < -10:
        return "REDUCING_FAST"
    if debt_yoy < 0:
        return "REDUCING"
    if debt_yoy > 20:
        return "INCREASING_FAST"
    return "STABLE"


def _promoter_change(row: dict, formation_year: int) -> Optional[float]:
    vals = _series_asof(row, "promoters", "shareholding_years", formation_year)
    if len(vals) < 4:
        return None
    recent = [v for v in vals if v is not None]
    if len(recent) < 4:
        return None
    return round(recent[-1] - recent[-4], 2)


def _asof_fundamentals(symbol: str, row: dict, formation_year: int) -> Tuple[bool, dict]:
    sales = _series_asof(row, "sales", "profit_loss_years", formation_year)[-5:]
    pat = _series_asof(row, "pat", "profit_loss_years", formation_year)[-5:]
    opm = _series_asof(row, "opm", "profit_loss_years", formation_year)[-5:]
    borrow = _series_asof(row, "borrowings", "balance_sheet_years", formation_year)[-5:]
    fcf = _series_asof(row, "fcf", "cash_flow_years", formation_year)[-5:]
    roce_vals = _series_asof(row, "roce", "ratio_years", formation_year)
    roe_vals = _series_asof(row, "roe", "ratio_years", formation_year)

    sales_growth = _growth_pct(sales)
    pat_growth = _growth_pct(pat)
    enough_history = sales_growth is not None and pat_growth is not None
    f = {
        "symbol": symbol,
        "sales_growth_5y": sales_growth,
        "pat_growth_5y": pat_growth,
        "sales_growth_yoy": None,
        "pat_growth_yoy": None,
        "sales_5y": sales,
        "pat_5y": pat,
        "opm_5y": opm,
        "opm_pct": _latest(opm),
        "roce": _latest(roce_vals),
        "roe": _latest(roe_vals),
        "debt_signal": _debt_signal(borrow),
        "positive_fcf_streak_yrs": _fcf_streak(fcf),
        "promoter_change_4q": _promoter_change(row, formation_year),
        "pledging_pct": _latest(_series_asof(row, "pledging", "shareholding_years", formation_year)),
        # Historical PE is not in the annual history. Keeping it None mirrors
        # discovery_funnel._evaluate's behaviour when PE is unavailable.
        "pe": None,
    }
    return enough_history, f


def _fired_signals(f: dict) -> List[str]:
    fired: List[str] = []
    sg5, sgy = f.get("sales_growth_5y"), f.get("sales_growth_yoy")
    pg5, pgy = f.get("pat_growth_5y"), f.get("pat_growth_yoy")
    if (sg5 is not None and sg5 >= 15) or (sgy is not None and sgy >= 15):
        fired.append("REVENUE_ACCELERATION")
    if (pg5 is not None and pg5 >= 20) or (pgy is not None and pgy >= 20):
        fired.append("EARNINGS_ACCELERATION")
    opm5 = [x for x in (f.get("opm_5y") or []) if x is not None]
    if len(opm5) >= 2 and (opm5[-1] - opm5[0]) >= 2:
        fired.append("MARGIN_EXPANSION")
    sales5 = [x for x in (f.get("sales_5y") or []) if x is not None]
    pat5 = [x for x in (f.get("pat_5y") or []) if x is not None]
    if len(sales5) >= 2 and len(pat5) >= 2 and sales5[0] and pat5[0]:
        sg = sales5[-1] / sales5[0] - 1
        pg = pat5[-1] / pat5[0] - 1
        if pg > sg > 0:
            fired.append("OPERATING_LEVERAGE")
    if f.get("debt_signal") in ("REDUCING", "REDUCING_FAST"):
        fired.append("DEBT_REDUCTION")
    pc = f.get("promoter_change_4q")
    if pc is not None and pc > 0:
        fired.append("PROMOTER_ACCUMULATION")
    roce = f.get("roce")
    if roce is not None and roce >= 20:
        fired.append("HIGH_RETURNS")
    if (f.get("positive_fcf_streak_yrs") or 0) >= 3:
        fired.append("CASH_GENERATIVE")
    return fired


def pit_decision(symbol: str, row: dict, formation_year: int) -> PitDecision:
    enough, f = _asof_fundamentals(symbol, row, formation_year)
    if not enough:
        return PitDecision(symbol, formation_year, False, False, "insufficient_history", [], f)

    fired = _fired_signals(f)
    if not fired:
        return PitDecision(symbol, formation_year, True, False, "no_financial_signal", fired, f)

    sector = _sector_for(symbol)
    btype = _business_type(symbol, sector)
    if btype == "CYCLICAL" and not (GROWTH_SIGNALS & set(fired)):
        return PitDecision(symbol, formation_year, True, False, "cyclical_without_growth", fired, f)

    pe = f.get("pe")
    if pe is not None and pe > MAX_PE:
        return PitDecision(symbol, formation_year, True, False, "pe_too_high", fired, f)

    pledging = f.get("pledging_pct")
    if pledging is not None and pledging > MAX_PLEDGING_PCT:
        return PitDecision(symbol, formation_year, True, False, "pledging", fired, f)
    if f.get("debt_signal") == "INCREASING_FAST" and not (GROWTH_SIGNALS & set(fired)):
        return PitDecision(symbol, formation_year, True, False, "fast_debt_no_growth", fired, f)
    pc = f.get("promoter_change_4q")
    if pc is not None and pc < MAX_PROMOTER_DROP_4Q:
        return PitDecision(symbol, formation_year, True, False, "promoter_drop", fired, f)

    f["discovery_score"] = _discovery_score(f, fired, None)
    return PitDecision(symbol, formation_year, True, True, "", fired, f)


def _has_valid_price_and_size(ph, year: int) -> bool:
    p0 = ph.close_on_or_after(datetime(year, 1, 1))
    if not p0:
        return False
    mcap_y = ph.mcap_cr_at(p0[1])
    return mcap_y is not None and MIN_MARKET_CAP_CR <= mcap_y <= MAX_MARKET_CAP_CR


def _fmt_pct(v):
    return f"{v:.0f}%" if isinstance(v, (int, float)) else "—"


def _fmt_pp(v):
    return f"{v:+.1f}pp" if isinstance(v, (int, float)) else "—"


def _fmt_x(v):
    return f"{v:.2f}x" if isinstance(v, (int, float)) else "—"


def _edge(qs: dict, cs: dict, key: str) -> Optional[float]:
    q = qs.get(f"pct_2x_{key}")
    c = cs.get(f"pct_2x_{key}")
    return q - c if isinstance(q, (int, float)) and isinstance(c, (int, float)) else None


def _table(years, coverage, q_stats, c_stats, bench, key: str) -> List[str]:
    lines = []
    lines.append("| Year | coverage n | PIT-quality n | Q ≥2x | Q ≥3x | Q ≥5x | Q med | Control n | C ≥2x | C ≥3x | C ≥5x | C med | edge | Nifty50 | Midcap50 |")
    lines.append("|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|")
    for y in years:
        qs = q_stats[y].summary()
        cs = c_stats[y].summary()
        nifty = bench.get("Nifty50", {}).get(y, {}).get(f"ret_{key}")
        mid = bench.get("NiftyMidcap50", {}).get(y, {}).get(f"ret_{key}")
        row = [
            str(y), str(coverage[y]), str(qs["n"]),
            _fmt_pct(qs[f"pct_2x_{key}"]), _fmt_pct(qs[f"pct_3x_{key}"]), _fmt_pct(qs[f"pct_5x_{key}"]), _fmt_x(qs[f"median_{key}"]),
            str(cs["n"]),
            _fmt_pct(cs[f"pct_2x_{key}"]), _fmt_pct(cs[f"pct_3x_{key}"]), _fmt_pct(cs[f"pct_5x_{key}"]), _fmt_x(cs[f"median_{key}"]),
            _fmt_pp(_edge(qs, cs, key)), _fmt_x(nifty), _fmt_x(mid),
        ]
        lines.append("| " + " | ".join(row) + " |")
    return lines


def build_report(years, coverage, insufficient, q_stats, c_stats, bench, meta) -> str:
    lines: List[str] = []
    lines.append("# MULTIBAGGER PIT BACKTEST — Stage-1 Discovery Funnel\n")
    lines.append("> **Bias banner:** This **is point-in-time for membership**: fundamentals are sliced to fiscal-year labels with year <= formation year, so the dominant look-ahead in the old backtest is removed. Remaining caveats: **restatements** (Screener.in shows annual figures as restated today, so this is PIT modulo restatements), **uneven/short history** (early coverage is partial), **survivorship** (today's listed universe; delisted names absent), and prices use `market_data` (Angel canonical → yfinance fallback) while fundamentals use Screener.in only.\n")
    lines.append(f"_Generated: {datetime.now():%Y-%m-%d %H:%M}_\n")
    lines.append(f"- Universe: **{meta['n_universe']}** symbols from `get_universe()`.")
    lines.append(f"- Size gate: point-in-time mcap ₹{MIN_MARKET_CAP_CR:,.0f}–₹{MAX_MARKET_CAP_CR:,.0f} Cr.")
    lines.append("- Membership gates mirror `discovery_funnel` thresholds; historical PE is unavailable, so Gate-5 only excludes when PE exists (same as production missing-PE behavior).")
    lines.append("- Old contaminated ≥2x edge was roughly **+5 to +12pp**; compare PIT edges below.\n")
    lines.append("## 2-year forward returns\n")
    lines.extend(_table(years, coverage, q_stats, c_stats, bench, "2y"))
    lines.append("\n## To-date returns\n")
    lines.extend(_table(years, coverage, q_stats, c_stats, bench, "todate"))
    lines.append("\n## Coverage and membership\n")
    lines.append("| Year | universe | enough history | insufficient history | PIT-quality before price/size | PIT-quality after price/size | control after price/size |")
    lines.append("|---|--:|--:|--:|--:|--:|--:|")
    for y in years:
        lines.append(f"| {y} | {meta['n_universe']} | {coverage[y]} | {insufficient[y]} | {meta['quality_raw'][y]} | {q_stats[y].summary()['n']} | {c_stats[y].summary()['n']} |")
    lines.append("\n## Data provenance\n")
    def prov_str(d):
        return ", ".join(f"{k}={v}" for k, v in sorted(d.items(), key=lambda x: -x[1])) or "n/a"
    lines.append("- Prices / returns: " + prov_str(meta.get("prov_price", {})) + ".")
    lines.append("- Market-cap now for back-derived shares: " + prov_str(meta.get("prov_mcap", {})) + ".")
    lines.append("- Fundamentals: Screener.in annual tables cached in `data/imports/pit_history.json`.")
    lines.append("\n## Honest verdict\n")
    edges = []
    for y in years:
        e = _edge(q_stats[y].summary(), c_stats[y].summary(), "2y")
        if e is not None:
            edges.append((y, e))
    robust = bool(edges) and all(e > 0 for _, e in edges) and max(e for _, e in edges) >= 5.0
    if robust:
        lines.append("The Stage-1 signal retains a positive PIT ≥2x edge in this run, but it is still not full validation because restatements, survivorship, missing historical PE, and uneven early coverage remain.")
    else:
        lines.append("The Stage-1 signal does **not** robustly survive point-in-time membership in this run: the ≥2x edge is mixed/small versus the old contaminated +5 to +12pp range. Treat Stage 1 as an unproven research funnel until tested with cleaner fundamentals and survivorship-free data.")
    return "\n".join(lines)


def write_csv(years, coverage, q_stats, c_stats, bench) -> None:
    with OUT_CSV.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["group", "year", "coverage", "n", "median_todate", "median_2y",
                    "pct_2x_todate", "pct_2x_2y", "pct_3x_todate", "pct_3x_2y",
                    "pct_5x_todate", "pct_5x_2y"])
        for label, stats in (("pit_quality", q_stats), ("control", c_stats)):
            for y in years:
                s = stats[y].summary()
                w.writerow([label, y, coverage[y], s["n"], s["median_todate"], s["median_2y"],
                            s["pct_2x_todate"], s["pct_2x_2y"], s["pct_3x_todate"],
                            s["pct_3x_2y"], s["pct_5x_todate"], s["pct_5x_2y"]])


def run(years: List[int], workers: int) -> str:
    if not HISTORY_JSON.exists():
        raise FileNotFoundError(f"{HISTORY_JSON} not found; run python3 pit_fetch.py first")
    payload = json.loads(HISTORY_JSON.read_text())
    companies = payload.get("companies", {})
    universe = list(get_universe())

    decisions: Dict[int, Dict[str, PitDecision]] = {y: {} for y in years}
    coverage: Dict[int, int] = {}
    insufficient: Dict[int, int] = {}
    quality_raw: Dict[int, int] = {}
    q_symbols: Dict[int, List[str]] = {}

    for y in years:
        cov = ins = raw = 0
        qs: List[str] = []
        for sym in universe:
            row = companies.get(sym)
            if not isinstance(row, dict):
                ins += 1
                continue
            d = pit_decision(sym, row, y)
            decisions[y][sym] = d
            if d.enough_history:
                cov += 1
            else:
                ins += 1
            if d.passed:
                raw += 1
                qs.append(sym)
        coverage[y], insufficient[y], quality_raw[y], q_symbols[y] = cov, ins, raw, qs

    all_price_symbols = sorted(set(universe) | set().union(*[set(v) for v in q_symbols.values()]))
    _reset_provenance()
    bench = _benchmark_returns(years)
    log.info("Fetching price histories for %d symbols…", len(all_price_symbols))
    hist = load_histories(all_price_symbols, workers=workers)

    q_stats: Dict[int, YearStat] = {}
    c_stats: Dict[int, YearStat] = {}
    for y in years:
        q_hist = {s: hist[s] for s in q_symbols[y] if s in hist and _has_valid_price_and_size(hist[s], y)}
        c_hist = {s: hist[s] for s in universe if s in hist and _has_valid_price_and_size(hist[s], y)}
        q_stats[y] = evaluate_group(q_hist, [y])[y]
        c_stats[y] = evaluate_group(c_hist, [y])[y]

    meta = {
        "n_universe": len(universe),
        "quality_raw": quality_raw,
        "prov_price": dict(_PROV["price"]),
        "prov_mcap": dict(_PROV["mcap"]),
    }
    report = build_report(years, coverage, insufficient, q_stats, c_stats, bench, meta)
    OUT_MD.write_text(report)
    write_csv(years, coverage, q_stats, c_stats, bench)
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="PIT membership backtest for multibagger funnel")
    ap.add_argument("--years", type=int, nargs="+", default=DEFAULT_YEARS)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    print(run(args.years, args.workers))
    print(f"\nWrote {OUT_MD} and {OUT_CSV}")
