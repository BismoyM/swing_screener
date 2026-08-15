#!/usr/bin/env python3
"""Bounded point-in-time validation for frozen Conviction V2 scoring logic.

This reconstructs CompanyRadarProfile inputs from data known at each historical
cutoff, calls research.radar_scorer.finalize_profile unchanged, and measures
forward returns. It is intentionally conservative about input availability.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import pickle
import re
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple

warnings.filterwarnings("ignore")

import pandas as pd

from backtest_pit import pit_decision
from backtest_multibagger import _PROV, _benchmark_returns, _reset_provenance, load_histories
from config import SECTOR_MAP
from discovery_funnel import MAX_MARKET_CAP_CR, MIN_MARKET_CAP_CR, _discovery_score
from opportunity_finder import score_single
from research.radar_scorer import finalize_profile
from research.radar_types import CompanyRadarProfile, FinancialTrend

try:
    from strategy.vivek_equity_tool import get_vivek_state
except Exception:  # pragma: no cover
    get_vivek_state = None

log = logging.getLogger("conviction_pit")

YEARS = [2021, 2022, 2023, 2024]
HORIZONS = [("3M", 3), ("6M", 6), ("12M", 12), ("18M", 18), ("24M", 24)]
TOP_KS = [5, 10, 15]
HISTORY_JSON = Path("data/imports/pit_history.json")
PRICE_CACHE = Path("data/imports/conviction_pit_daily_cache.pkl")
OUT_MD = Path("CONVICTION_V2_PIT_VALIDATION_REPORT.md")
OUT_CSV = Path("data/imports/conviction_v2_pit_per_name.csv")

PILLAR_WEIGHTS = {
    "business_transformation": 30.0,
    "earnings_inflection": 20.0,
    "runway_proxy": 15.0,
    "market_attention": 15.0,
    "valuation": 10.0,
    "risk": 10.0,
}


@dataclass
class ScoredName:
    symbol: str
    year: int
    cutoff: datetime
    score: Optional[int]
    classification: str
    discovery_score: float
    frozen_v2_score: Optional[int] = None
    market_cap_cr: Optional[float] = None
    availability_weight_pct: float = 0.0
    pillar_availability: Dict[str, float] = field(default_factory=dict)
    field_status: Dict[str, str] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)


def _label_year(label: object) -> Optional[int]:
    text = str(label or "").strip()
    if not text or text.upper() == "TTM":
        return None
    m = re.search(r"(19|20)\d{2}", text)
    return int(m.group(0)) if m else None


def _series_asof(row: dict, value_key: str, years_key: str, cutoff_year: int) -> Tuple[List[str], List[Optional[float]]]:
    vals = row.get(value_key) or []
    years = row.get(years_key) or row.get("years") or []
    out_y: List[str] = []
    out_v: List[Optional[float]] = []
    if not isinstance(vals, list) or not isinstance(years, list):
        return out_y, out_v
    for label, val in zip(years, vals):
        yy = _label_year(label)
        if yy is not None and yy <= cutoff_year:
            out_y.append(str(label))
            try:
                out_v.append(float(val) if val is not None else None)
            except Exception:
                out_v.append(None)
    return out_y, out_v


def _latest(vals: Iterable[Optional[float]]) -> Optional[float]:
    for v in reversed(list(vals)):
        if v is not None:
            return v
    return None


def _last_yoy(vals: List[Optional[float]]) -> Optional[float]:
    clean_pairs = [(i, v) for i, v in enumerate(vals) if v is not None]
    if len(clean_pairs) < 2:
        return None
    _i2, v2 = clean_pairs[-1]
    _i1, v1 = clean_pairs[-2]
    if v1 is None or v1 == 0 or v2 is None:
        return None
    return round((v2 / v1 - 1.0) * 100.0, 1)


def _growth_rates(vals: List[Optional[float]]) -> List[Optional[float]]:
    rates: List[Optional[float]] = [None]
    for i in range(1, len(vals)):
        prev, cur = vals[i - 1], vals[i]
        if prev is not None and cur is not None and prev != 0:
            rates.append(round((cur / prev - 1.0) * 100.0, 1))
        else:
            rates.append(None)
    return rates


def _trend(metric_name: str, years: List[str], vals: List[Optional[float]], evidence: str = "REPORTED") -> Optional[FinancialTrend]:
    pairs = [(y, v) for y, v in zip(years, vals) if v is not None]
    if len(pairs) < 2:
        return None
    y2 = [p[0] for p in pairs[-5:]]
    v2 = [p[1] for p in pairs[-5:]]
    rates = _growth_rates(v2)
    valid_rates = [r for r in rates if r is not None]
    accel = len(valid_rates) >= 2 and valid_rates[-1] > valid_rates[-2]
    return FinancialTrend(metric_name, y2, v2, rates, accel, v2[-1], evidence)


def _sector_for(symbol: str) -> str:
    for sector, symbols in SECTOR_MAP.items():
        if symbol in symbols:
            return sector
    return "Unknown"


def _normalise_daily(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    if df is None or df.empty:
        return None
    out = df.copy()
    if getattr(out.index, "tz", None) is not None:
        out.index = out.index.tz_localize(None)
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = out.columns.get_level_values(0)
    out = out.loc[:, ~out.columns.duplicated()]
    needed = ["Open", "High", "Low", "Close", "Volume"]
    missing = [c for c in needed if c not in out.columns]
    if missing:
        return None
    return out[needed].dropna(subset=["Close"]).sort_index()


def _load_daily_cache() -> Dict[str, pd.DataFrame]:
    if not PRICE_CACHE.exists():
        return {}
    try:
        with PRICE_CACHE.open("rb") as fh:
            data = pickle.load(fh)
            if not isinstance(data, dict):
                return {}
            cleaned = {}
            for sym, df in data.items():
                ndf = _normalise_daily(df)
                if ndf is not None and not ndf.empty:
                    cleaned[sym] = ndf
            return cleaned
    except Exception:
        return {}


def _save_daily_cache(cache: Dict[str, pd.DataFrame]) -> None:
    PRICE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    with PRICE_CACHE.open("wb") as fh:
        pickle.dump(cache, fh, protocol=pickle.HIGHEST_PROTOCOL)


def _fetch_daily_missing(symbols: List[str], cache: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from market_data import get_candles_with_source

    need = [s for s in symbols if s not in cache or cache[s] is None or cache[s].empty]
    if not need:
        return cache
    log.info("Fetching daily OHLCV for %d symbols not in cache", len(need))

    def fetch(sym: str):
        try:
            df, source = get_candles_with_source(sym, interval="1d", days=3000)
            df = _normalise_daily(df)
            if df is not None and not df.empty:
                _PROV["price"][source] = _PROV["price"].get(source, 0) + 1
                return sym, df
        except Exception as exc:
            log.debug("daily fetch fail %s: %s", sym, exc)
        _PROV["price"]["none_daily"] = _PROV["price"].get("none_daily", 0) + 1
        return sym, None

    done = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch, s): s for s in need}
        for fut in as_completed(futs):
            sym, df = fut.result()
            if df is not None:
                cache[sym] = df
            done += 1
            if done % 50 == 0:
                log.info("  daily %d/%d", done, len(need))
                _save_daily_cache(cache)
    _save_daily_cache(cache)
    return cache


def _close_on_or_after_daily(df: Optional[pd.DataFrame], dt: datetime, max_days: int = 10) -> Optional[Tuple[datetime, float]]:
    if df is None or df.empty:
        return None
    idx = df.index[df.index >= pd.Timestamp(dt)]
    if len(idx) == 0:
        return None
    found = idx[0]
    if (found.to_pydatetime() - dt).days > max_days:
        return None
    # Some cached providers can contain duplicate date rows. Use the first row
    # on the found date instead of df.loc[found] directly, which may be a Series.
    close_col = df[df.index == found]["Close"]
    if isinstance(close_col, pd.DataFrame):
        raw_price = close_col.iloc[0, 0]
    else:
        raw_price = close_col.iloc[0]
    price = float(raw_price)
    if not math.isfinite(price) or price <= 0:
        return None
    return found.to_pydatetime(), price


def _add_months(dt: datetime, months: int) -> datetime:
    y = dt.year + (dt.month - 1 + months) // 12
    m = (dt.month - 1 + months) % 12 + 1
    d = min(dt.day, 28)
    return datetime(y, m, d)


def _ret_at_horizon(df: Optional[pd.DataFrame], cutoff: datetime, months: int) -> Optional[float]:
    p0 = _close_on_or_after_daily(df, cutoff, max_days=10)
    p1 = _close_on_or_after_daily(df, _add_months(p0[0] if p0 else cutoff, months), max_days=21)
    if not p0 or not p1:
        return None
    return p1[1] / p0[1]


def _max_drawdown_basket(symbols: List[str], daily: Dict[str, pd.DataFrame], cutoff: datetime, months: int) -> Optional[float]:
    paths = []
    end = _add_months(cutoff, months)
    for sym in symbols:
        df = daily.get(sym)
        if df is None or df.empty:
            continue
        sub = df[(df.index >= pd.Timestamp(cutoff)) & (df.index <= pd.Timestamp(end))]
        if len(sub) < 2:
            continue
        base = float(sub["Close"].iloc[0])
        if base > 0:
            paths.append(sub["Close"] / base)
    if not paths:
        return None
    aligned = pd.concat(paths, axis=1).ffill().dropna(how="all")
    if aligned.empty:
        return None
    basket = aligned.mean(axis=1)
    dd = basket / basket.cummax() - 1.0
    return float(dd.min())


def _pit_profile(symbol: str, row: dict, cutoff_year: int, cutoff: datetime, ph, daily_df: Optional[pd.DataFrame]) -> ScoredName:
    fields: Dict[str, str] = {}
    notes: List[str] = []
    py, sales = _series_asof(row, "sales", "profit_loss_years", cutoff_year)
    _, pat = _series_asof(row, "pat", "profit_loss_years", cutoff_year)
    _, opm = _series_asof(row, "opm", "profit_loss_years", cutoff_year)
    by, borrow = _series_asof(row, "borrowings", "balance_sheet_years", cutoff_year)
    cy, fcf = _series_asof(row, "fcf", "cash_flow_years", cutoff_year)
    ry, roce = _series_asof(row, "roce", "ratio_years", cutoff_year)
    _, roe = _series_asof(row, "roe", "ratio_years", cutoff_year)

    revenue_trend = _trend("Revenue", py, sales, "REPORTED")
    pat_trend = _trend("PAT (Net Income)", py, pat, "REPORTED")
    op_profit = []
    for s, m in zip(sales, opm):
        op_profit.append(round(s * m / 100.0, 2) if s is not None and m is not None else None)
    ebitda_trend = _trend("EBITDA (OPM-derived operating profit)", py, op_profit, "DERIVED")
    ebitda_margin_trend = _trend("EBITDA Margin (%)", py, opm, "REPORTED")

    revenue_growth = _last_yoy(sales)
    eps_growth = _last_yoy(pat)
    latest_pat = _latest(pat)
    latest_roce = _latest(roce)
    latest_roe = _latest(roe)
    latest_fcf = _latest(fcf)
    latest_opm = _latest(opm)

    p0 = _close_on_or_after_daily(daily_df, cutoff, max_days=10)
    if p0 is None and ph is not None:
        p0 = ph.close_on_or_after(cutoff)
    market_cap_cr = ph.mcap_cr_at(p0[1]) if (ph is not None and p0) else None

    pe_approx = None
    if market_cap_cr is not None and latest_pat is not None and latest_pat > 0:
        pe_approx = round(market_cap_cr / latest_pat, 2)
        fields["pe_trailing"] = "APPROX: mcap_at_cutoff / latest annual PAT; not clean historical trailing PE"
    else:
        fields["pe_trailing"] = "UNAVAILABLE: clean historical PE not in pit_history"

    de_approx = None
    if latest_pat is not None and latest_roe is not None and latest_roe > 0:
        latest_debt = _latest(borrow)
        equity = latest_pat / (latest_roe / 100.0)
        if latest_debt is not None and equity > 0:
            de_approx = round(latest_debt / equity, 2)
            fields["debt_to_equity"] = "APPROX: borrowings / (PAT/ROE); equity/net-worth not directly available"
    if de_approx is None:
        fields["debt_to_equity"] = "UNAVAILABLE: equity/net-worth not directly in pit_history"

    our_score = vol_ratio = rsi = adx = ema200 = price_vs_200d_pct = ret_1m_pct = ret_3m_pct = None
    setup_type = None
    vivek_signal = vivek_trend = vivek_ema_alignment = None
    vivek_golden_cross = None
    if daily_df is not None and p0 is not None:
        df_tr = daily_df[daily_df.index <= pd.Timestamp(p0[0])]
        if len(df_tr) >= 50:
            try:
                result = score_single(df_tr)
                if result is not None:
                    our_score, ind, _levels, setup_type = result
                    our_score = int(our_score)
                    vol_ratio = ind.get("vol_ratio")
                    rsi = ind.get("rsi")
                    adx = ind.get("adx")
                    ema200 = ind.get("ema200")
                    ret_1m_pct = ind.get("ret_1m")
                    if ema200 and ema200 > 0:
                        price_vs_200d_pct = round((float(df_tr["Close"].iloc[-1]) / ema200 - 1.0) * 100.0, 1)
                    if len(df_tr) >= 63:
                        p63 = float(df_tr["Close"].iloc[-63])
                        if p63 > 0:
                            ret_3m_pct = round((float(df_tr["Close"].iloc[-1]) / p63 - 1.0) * 100.0, 1)
            except Exception as exc:
                notes.append("technical_score_failed: {}".format(exc))
            if get_vivek_state is not None and len(df_tr) >= 40:
                try:
                    vs = get_vivek_state(df_tr)
                    vivek_signal = vs.get("signal")
                    vivek_trend = vs.get("trend")
                    vivek_golden_cross = vs.get("golden_cross")
                    vivek_ema_alignment = vs.get("ema_alignment")
                except Exception:
                    pass
    sector = _sector_for(symbol)
    profile = CompanyRadarProfile(
        symbol=symbol,
        company_name=symbol,
        sector=sector,
        yf_sector="PIT-screener",
        industry="Unknown",
        market_cap_cr=market_cap_cr,
        revenue_trend=revenue_trend,
        ebitda_trend=ebitda_trend,
        pat_trend=pat_trend,
        ebitda_margin_trend=ebitda_margin_trend,
        revenue_growth_pct=revenue_growth,
        eps_growth_pct=eps_growth,
        roe_pct=latest_roe,
        roce_pct=latest_roce,
        debt_to_equity=de_approx,
        pe_trailing=pe_approx,
        fcf_cr=latest_fcf,
        ebitda_margin_latest_pct=latest_opm,
        our_score=our_score,
        our_setup_type=setup_type,
        vol_ratio=vol_ratio,
        rsi=rsi,
        adx=adx,
        ema200=ema200,
        price_vs_200d_pct=price_vs_200d_pct,
        ret_1m_pct=ret_1m_pct,
        ret_3m_pct=ret_3m_pct,
        vivek_signal=vivek_signal,
        vivek_trend=vivek_trend,
        vivek_golden_cross=vivek_golden_cross,
        vivek_ema_alignment=vivek_ema_alignment,
        data_timestamp=cutoff.strftime("%Y-%m-%d"),
    )
    try:
        finalize_profile(profile)
    except Exception as exc:
        notes.append("finalize_failed: {}".format(exc))
        return ScoredName(symbol, cutoff_year, cutoff, None, "ERROR", 0.0, market_cap_cr=market_cap_cr, notes=notes)

    # Genuinely PIT-available fractions. Approximations count as not genuinely available.
    b_inputs = [revenue_trend is not None or revenue_growth is not None,
                pat_trend is not None or eps_growth is not None,
                ebitda_margin_trend is not None,
                revenue_trend is not None and ebitda_trend is not None]
    e_inputs = [revenue_trend is not None or revenue_growth is not None,
                revenue_trend is not None and ebitda_trend is not None,
                ebitda_trend is not None and pat_trend is not None,
                ebitda_margin_trend is not None]
    m_inputs = [our_score is not None, rsi is not None, vol_ratio is not None,
                price_vs_200d_pct is not None, ret_1m_pct is not None]
    r_inputs = [False, latest_fcf is not None, latest_roce is not None, ebitda_margin_trend is not None]
    avail = {
        "business_transformation": sum(1 for x in b_inputs if x) / float(len(b_inputs)),
        "earnings_inflection": sum(1 for x in e_inputs if x) / float(len(e_inputs)),
        "runway_proxy": 1.0 if market_cap_cr is not None else 0.67,
        "market_attention": sum(1 for x in m_inputs if x) / float(len(m_inputs)),
        "valuation": 0.0,
        "risk": sum(1 for x in r_inputs if x) / float(len(r_inputs)),
    }
    weighted = sum(avail[k] * PILLAR_WEIGHTS[k] for k in PILLAR_WEIGHTS)

    f = pit_decision(symbol, row, cutoff_year).fundamentals
    disc = float(f.get("discovery_score") or _discovery_score(f, pit_decision(symbol, row, cutoff_year).signals, market_cap_cr))
    return ScoredName(symbol, cutoff_year, cutoff, profile.multibagger_radar_score,
                      profile.radar_classification, disc, market_cap_cr=market_cap_cr,
                      availability_weight_pct=round(weighted, 1), pillar_availability=avail,
                      field_status=fields, notes=notes)


def _candidate_sets(companies: dict, histories: dict, daily: Dict[str, pd.DataFrame], years: List[int]) -> Tuple[Dict[int, List[str]], Dict[int, datetime]]:
    out: Dict[int, List[str]] = {}
    cutoffs: Dict[int, datetime] = {}
    for y in years:
        syms: List[str] = []
        base = datetime(y, 1, 1)
        first_dates = Counter()
        for sym, row in companies.items():
            df = daily.get(sym)
            p0 = _close_on_or_after_daily(df, base, max_days=10)
            if p0:
                first_dates[p0[0].date()] += 1
        if first_dates:
            # Provider timezone quirks can stamp some NSE daily bars on Sunday
            # (e.g. 2022-01-02). Use the market-wide modal first date.
            cut_date = first_dates.most_common(1)[0][0]
            cutoffs[y] = datetime(cut_date.year, cut_date.month, cut_date.day)
        else:
            cutoffs[y] = base
        for sym, row in companies.items():
            dec = pit_decision(sym, row, y)
            if not dec.passed:
                continue
            ph = histories.get(sym)
            df = daily.get(sym)
            p0 = _close_on_or_after_daily(df, cutoffs[y], max_days=10)
            if p0 is None and ph is not None:
                p0 = ph.close_on_or_after(cutoffs[y])
            if not p0 or ph is None:
                continue
            mcap_y = ph.mcap_cr_at(p0[1])
            if mcap_y is not None and MIN_MARKET_CAP_CR <= mcap_y <= MAX_MARKET_CAP_CR:
                syms.append(sym)
        out[y] = sorted(set(syms))
        log.info("%d candidate set: %d (cutoff %s)", y, len(out[y]), cutoffs[y].date())
    return out, cutoffs


def _basket_metrics(symbols: List[str], candidate_all: List[str], daily: Dict[str, pd.DataFrame], cutoff: datetime, months: int, top_syms_for_missed: List[str]) -> dict:
    rets = []
    for sym in symbols:
        r = _ret_at_horizon(daily.get(sym), cutoff, months)
        if r is not None:
            rets.append((sym, r))
    vals = [r for _s, r in rets]
    winners_all = []
    for sym in candidate_all:
        r = _ret_at_horizon(daily.get(sym), cutoff, months)
        if r is not None and r >= 2.0:
            winners_all.append(sym)
    missed = [s for s in winners_all if s not in set(top_syms_for_missed)]
    false_pos = [s for s, r in rets if r < 1.0]
    if not vals:
        return {"n": 0, "hit_2x_pct": None, "median_x": None, "avg_x": None, "worst_x": None,
                "max_dd_pct": None, "false_positives": 0, "missed_winners": len(missed)}
    vals_sorted = sorted(vals)
    n = len(vals)
    med = vals_sorted[n // 2] if n % 2 else (vals_sorted[n // 2 - 1] + vals_sorted[n // 2]) / 2.0
    dd = _max_drawdown_basket(symbols, daily, cutoff, months)
    return {"n": n,
            "hit_2x_pct": round(100.0 * sum(1 for v in vals if v >= 2.0) / n, 1),
            "median_x": round(med, 3),
            "avg_x": round(sum(vals) / n, 3),
            "worst_x": round(min(vals), 3),
            "max_dd_pct": round(dd * 100.0, 1) if dd is not None else None,
            "false_positives": len(false_pos),
            "missed_winners": len(missed)}


def _method_rankings(rows: List[ScoredName], candidate_syms: List[str]) -> Dict[str, List[str]]:
    by_sym = {r.symbol: r for r in rows}
    return {
        "V2-PIT": [r.symbol for r in sorted(rows, key=lambda r: (r.score is not None, r.score or -1), reverse=True)],
        "Old Proxy": [r.symbol for r in sorted(rows, key=lambda r: r.discovery_score, reverse=True)],
        "Frozen V2 (2026 look-ahead ref)": [r.symbol for r in sorted(rows, key=lambda r: (r.frozen_v2_score is not None, r.frozen_v2_score or -1), reverse=True)],
        "Baseline candidate set": list(candidate_syms),
    }


def _fmt(v, suffix=""):
    if v is None:
        return "—"
    if isinstance(v, float):
        return ("{:.1f}".format(v) if abs(v) >= 10 else "{:.2f}".format(v)) + suffix
    return str(v) + suffix


def _report(years, rows_by_year, candidates, cutoffs, metrics, bench, frozen_cov, prov) -> str:
    all_av = []
    for y in years:
        vals = [r.availability_weight_pct for r in rows_by_year[y] if r.score is not None]
        all_av.append(sum(vals) / len(vals) if vals else 0.0)
    overall = sum(all_av) / len(all_av) if all_av else 0.0
    pit_class = "FULLY PIT" if overall >= 99 else ("PARTIALLY PIT" if overall >= 60 else "NOT PIT")
    L: List[str] = []
    L.append("# Conviction V2 PIT Validation Report\n")
    L.append("> **Classification: {}.** Average genuinely PIT-available score weight: **{:.1f}%**. This is not a full V2 validation because historical PE is unavailable and D/E is only approximated.\n".format(pit_class, overall))
    L.append("_Generated: {}_\n".format(datetime.now().strftime("%Y-%m-%d %H:%M")))
    L.append("Source caveat: this reconstructs **V2 scoring logic on PIT Screener annual inputs**. Live V2 uses yfinance/fetch financial fields, so this approximates the literal frozen production pipeline.\n")
    L.append("## Input availability by formation year\n")
    L.append("| Year | candidate n | scored n | PIT-available score weight | Business | Earnings | Runway | Market | Valuation | Risk | Frozen V2 coverage |")
    L.append("|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|")
    for y in years:
        rows = [r for r in rows_by_year[y] if r.score is not None]
        def avg_p(k):
            vals = [r.pillar_availability.get(k, 0) * 100 for r in rows]
            return sum(vals) / len(vals) if vals else 0.0
        av = sum(r.availability_weight_pct for r in rows) / len(rows) if rows else 0.0
        L.append("| {} | {} | {} | {:.1f}% | {:.1f}% | {:.1f}% | {:.1f}% | {:.1f}% | {:.1f}% | {:.1f}% | {:.1f}% |".format(
            y, len(candidates[y]), len(rows), av, avg_p("business_transformation"), avg_p("earnings_inflection"),
            avg_p("runway_proxy"), avg_p("market_attention"), avg_p("valuation"), avg_p("risk"), frozen_cov.get(y, 0.0)))
    L.append("")

    for y in years:
        L.append("## {} cutoff {} — Top-k comparison\n".format(y, cutoffs[y].date()))
        for k in TOP_KS:
            L.append("### Top {}\n".format(k))
            L.append("| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |")
            L.append("|---|---|--:|--:|--:|--:|--:|--:|--:|--:|")
            for method in ["V2-PIT", "Old Proxy", "Frozen V2 (2026 look-ahead ref)", "Baseline candidate set"]:
                for hlabel, _m in HORIZONS:
                    m = metrics[y][k][method][hlabel]
                    L.append("| {} | {} | {} | {}% | {}x | {}x | {}x | {}% | {} | {} |".format(
                        method, hlabel, m["n"], _fmt(m["hit_2x_pct"]), _fmt(m["median_x"]), _fmt(m["avg_x"]),
                        _fmt(m["worst_x"]), _fmt(m["max_dd_pct"]), m["false_positives"], m["missed_winners"]))
            L.append("")
        top10 = [r.symbol for r in sorted(rows_by_year[y], key=lambda r: (r.score is not None, r.score or -1), reverse=True)[:10]]
        L.append("V2-PIT Top-10: {}\n".format(", ".join(top10)))

    L.append("## Integrity: truly PIT vs unavailable vs approximated fields\n")
    L.append("| Pillar | Weight | Treatment |")
    L.append("|---|--:|---|")
    L.append("| Business transformation | 30% | Revenue/PAT/OPM trends and YoY growth from Screener annual history sliced <= cutoff. No qualitative themes invented. Frozen scorer's current code does not actually score debt-reduction/ROCE-improvement transformations. |")
    L.append("| Earnings inflection | 20% | Revenue, OPM-derived operating profit, PAT and margin trends from annual PIT arrays. |")
    L.append("| Runway proxy | 15% | Market cap at cutoff from historical price × current-share proxy; sector map is static; sector themes are static classifications. |")
    L.append("| Market attention | 15% | score_single() on daily OHLCV truncated to <= cutoff. Missing/short histories lower availability. |")
    L.append("| Valuation | 10% | **Not cleanly PIT.** Historical PE is not in pit_history; script uses approximate PE = cutoff market cap / latest annual PAT only to let the frozen scorer run. Availability counted as 0%. |")
    L.append("| Risk | 10% | FCF, ROCE, margin trend are PIT. D/E uses approximate borrowings/(PAT/ROE); if ROE missing it is unavailable. D/E component is not counted as genuinely available. |\n")
    L.append("Truly PIT fields: annual sales/PAT/OPM/FCF/ROCE/ROE/borrowings slices, historical OHLCV up to cutoff, cutoff market cap proxy, static sector map. Unavailable: clean historical PE, clean historical debt-to-equity/equity/net worth, qualitative order-book/capacity/export/product judgments. Approximations: PE from market cap/PAT, D/E from PAT/ROE-derived equity, OPM-derived EBITDA.\n")

    L.append("## Data provenance\n")
    def prov_str(d):
        return ", ".join("{}={}".format(k, v) for k, v in sorted(d.items())) or "n/a"
    L.append("- Price/returns: {}".format(prov_str(prov.get("price", {}))))
    L.append("- Market-cap now/share proxy: {}".format(prov_str(prov.get("mcap", {}))))
    L.append("- Benchmarks: {}\n".format(json.dumps(bench, default=str)[:1000]))

    L.append("## FINAL VERDICT\n")
    val = "FULLY VALIDATED" if pit_class == "FULLY PIT" else ("PARTIALLY VALIDATED" if pit_class == "PARTIALLY PIT" else "NOT VALIDATED")
    L.append("**{}**: only {:.1f}% of the score weight was genuinely reconstructable on average. The historical exercise tests frozen V2 scoring logic on PIT Screener inputs, but the complete live V2 score is not fully reconstructable without look-ahead because valuation and part of risk rely on fields absent from PIT data. Frozen V2/current-data results are labelled look-ahead reference only, not evidence.\n".format(val, overall))
    L.append("**today's forward candidates are NOT historically validated.**\n")
    return "\n".join(L)


def run(years: List[int], workers: int = 8, max_frozen: int = 0) -> str:
    _reset_provenance()
    raw = json.loads(HISTORY_JSON.read_text())
    companies = raw.get("companies", raw)
    symbols = sorted(companies.keys())
    log.info("Loaded PIT history for %d companies", len(symbols))

    log.info("Loading monthly price histories via backtest_multibagger")
    histories = load_histories(symbols, workers=workers)
    daily = _load_daily_cache()
    daily = _fetch_daily_missing(symbols, daily)
    candidates, cutoffs = _candidate_sets(companies, histories, daily, years)

    rows_by_year: Dict[int, List[ScoredName]] = {}
    for y in years:
        rows = []
        for i, sym in enumerate(candidates[y], 1):
            rows.append(_pit_profile(sym, companies[sym], y, cutoffs[y], histories.get(sym), daily.get(sym)))
            if i % 50 == 0:
                log.info("  scored %d/%d for %d", i, len(candidates[y]), y)
        rows_by_year[y] = rows

    # Frozen current-data reference: intentionally look-ahead. max_frozen=0 means all.
    frozen_syms = sorted(set(s for y in years for s in candidates[y]))
    if max_frozen and max_frozen > 0:
        frozen_syms = frozen_syms[:max_frozen]
    frozen_scores: Dict[str, Optional[int]] = {}
    log.info("Building Frozen V2 current-data reference for %d names", len(frozen_syms))
    try:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from services.multibagger_service import build_company_profile
        def build(sym):
            p = build_company_profile(sym)
            return sym, (p.multibagger_radar_score if p is not None else None)
        with ThreadPoolExecutor(max_workers=3) as ex:
            futs = {ex.submit(build, s): s for s in frozen_syms}
            done = 0
            for fut in as_completed(futs):
                sym, sc = fut.result()
                frozen_scores[sym] = sc
                done += 1
                if done % 25 == 0:
                    log.info("  frozen %d/%d", done, len(frozen_syms))
    except Exception as exc:
        log.warning("Frozen V2 reference failed: %s", exc)
    for y in years:
        for r in rows_by_year[y]:
            r.frozen_v2_score = frozen_scores.get(r.symbol)
    frozen_cov = {y: (100.0 * sum(1 for r in rows_by_year[y] if r.frozen_v2_score is not None) / len(rows_by_year[y]) if rows_by_year[y] else 0.0) for y in years}

    metrics = {}
    for y in years:
        rankings = _method_rankings(rows_by_year[y], candidates[y])
        metrics[y] = {}
        for k in TOP_KS:
            metrics[y][k] = {}
            for method, ranking in rankings.items():
                selected = ranking if method == "Baseline candidate set" else ranking[:k]
                top_for_missed = selected if method != "Baseline candidate set" else selected
                metrics[y][k][method] = {}
                for hlabel, months in HORIZONS:
                    metrics[y][k][method][hlabel] = _basket_metrics(selected, candidates[y], daily, cutoffs[y], months, top_for_missed)

    bench = _benchmark_returns(years)
    report = _report(years, rows_by_year, candidates, cutoffs, metrics, bench, frozen_cov, dict(_PROV))
    OUT_MD.write_text(report)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["year", "cutoff", "symbol", "v2_pit_score", "classification", "discovery_score", "frozen_v2_2026_score", "market_cap_cr", "pit_available_weight_pct", "business_avail", "earnings_avail", "runway_avail", "market_avail", "valuation_avail", "risk_avail", "pe_status", "de_status", "notes"])
        for y in years:
            for r in rows_by_year[y]:
                w.writerow([r.year, r.cutoff.date(), r.symbol, r.score, r.classification, r.discovery_score, r.frozen_v2_score, r.market_cap_cr, r.availability_weight_pct, r.pillar_availability.get("business_transformation"), r.pillar_availability.get("earnings_inflection"), r.pillar_availability.get("runway_proxy"), r.pillar_availability.get("market_attention"), r.pillar_availability.get("valuation"), r.pillar_availability.get("risk"), r.field_status.get("pe_trailing"), r.field_status.get("debt_to_equity"), ";".join(r.notes)])
    log.info("Wrote %s and %s", OUT_MD, OUT_CSV)
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", default=YEARS)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--max-frozen", type=int, default=0, help="debug only; 0 = all")
    args = ap.parse_args()
    print(run(args.years, workers=args.workers, max_frozen=args.max_frozen))
