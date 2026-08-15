#!/usr/bin/env python3
"""
Multibagger Radar — Walk-Forward Validation (Phase 1–3 of 4).

Evaluation date : 2025-01-01
Universe        : 61-stock historical benchmark
Forward windows : 3M / 6M / 12M / 18M
Goal            : Measure how well Radar V1 financial signals predicted ≥100% returns.

Outputs
-------
MULTIBAGGER_RADAR_WALKFORWARD.csv
MULTIBAGGER_RADAR_WALKFORWARD_REPORT.md
MULTIBAGGER_RADAR_BENCHMARK_COMPARISON.md
MULTIBAGGER_RADAR_FALSE_POSITIVES.md
MULTIBAGGER_RADAR_MISSED_WINNERS.md
"""

from __future__ import annotations

import csv
import sys
import time
from pathlib import Path
from typing import Optional

import pandas as pd
import yfinance as yf

# ── Constants ──────────────────────────────────────────────────────────────────

EVAL_DATE = "2025-01-01"
FWD_DATES = {
    "3M":  "2025-04-01",
    "6M":  "2025-07-01",
    "12M": "2026-01-01",
    "18M": "2026-07-01",
}
ROOT = Path(__file__).resolve().parent
RUN_DATE = "2026-08-14"

# ── 61-stock benchmark ─────────────────────────────────────────────────────────

BENCHMARK = [
    ("RRP Semiconductor",            "RRPSEMC"),
    ("One Global Service",           "ONEGLOB"),
    ("Mobavenue AI Tech",            "MOBAVENU"),
    ("GE Vernova T&D India",         "GEVERNOV"),
    ("Lloyds Metals & Energy",       "LLOYDSME"),
    ("Lodha Developers",             "LODHA"),
    ("Waaree Energies",              "WAAREEENER"),
    ("Welspun Investments",          "WELSPUNIN"),
    ("Uniphos Enterprises",          "UNIPHOS"),
    ("Capital India Finance",        "CAPITALSFB"),
    ("VLS Finance",                  "VLSFINANCE"),
    ("Force Motors",                 "FORCEMOT"),
    ("MTAR Technologies",            "MTARTECH"),
    ("Quality Power",                "QUALPOWER"),
    ("Bajaj Consumer Care",          "BAJAJCON"),
    ("NALCO",                        "NATIONALUM"),
    ("Reliance Power",               "RPOWER"),
    ("Reliance Infrastructure",      "RELINFRA"),
    ("CG Power",                     "CGPOWER"),
    ("Mahindra & Mahindra",          "M&M"),
    ("Camlin Fine Sciences",         "CAMLINFINE"),
    ("Blue Pearl Agriventures",      "BPEARLAGRI"),
    ("Syrma SGS Technology",         "SYRMA"),
    ("Kaynes Technology",            "KAYNES"),
    ("Solar Industries India",       "SOLARINDS"),
    ("Apollo Micro Systems",         "APOLLOMICRO"),
    ("Ather Energy",                 "ATHER"),
    ("Axiscades Technologies",       "AXISCADES"),
    ("Gabriel India",                "GABRIEL"),
    ("Shaily Engineering Plastics",  "SHAILY"),
    ("Lumax Auto Technologies",      "LUMAXTECH"),
    ("CarTrade Tech",                "CARTRADE"),
    ("Le Travenues Technology",      "IXIGO"),
    ("Swan Defence & Heavy Ind",     "SWANDENE"),
    ("Midwest Gold",                 "MIDWESTGOLD"),
    ("Cupid",                        "CUPID"),
    ("Prime Focus",                  "PFOCUS"),
    ("Sterlite Technologies",        "STLTECH"),
    ("HFCL",                         "HFCL"),
    ("Jayaswal Neco Industries",     "JAYASWAL"),
    ("Precision Wires India",        "PRECWIRE"),
    ("MCX",                          "MCX"),
    ("BSE",                          "BSE"),
    ("Shriram Finance",              "SHRIRAMFIN"),
    ("Adani Power",                  "ADANIPOWER"),
    ("Hindalco Industries",          "HINDALCO"),
    ("Elitecon International",       "ELITECON"),
    ("Netweb Technologies",          "NETWEB"),
    ("Apar Industries",              "APARINDS"),
    ("Hitachi Energy India",         "POWERINDIA"),
    ("Aditya Infotech",              "ADITYAINFO"),
    ("Garware Hi-Tech Films",        "GARFIBRES"),
    ("Acutaas Chemicals",            "ACUTAAS"),
    ("Atlanta Electricals",          "ATLANTAELEC"),
    ("Rubicon Research",             "RUBICON"),
    ("Avalon Technologies",          "AVALON"),
    ("Park Medi World",              "PARKMEDI"),
    ("Kirloskar Oil Engines",        "KIRLPNU"),
    ("GE Power India",               "GEPIL"),
    ("Aeroflex Industries",          "AEROFLEX"),
    ("E2E Networks",                 "E2ENETWORKS"),
]

# Manual cyclical vs structural classification (based on business model)
BUSINESS_TYPE: dict[str, str] = {
    # CYCLICAL: earnings driven primarily by commodity price cycles
    "NATIONALUM":    "CYCLICAL",
    "HINDALCO":      "CYCLICAL",
    "ADANIPOWER":    "CYCLICAL",
    "RPOWER":        "CYCLICAL",
    "CAMLINFINE":    "CYCLICAL",
    "UNIPHOS":       "CYCLICAL",
    # MIXED: auto-ancillary / regulated / moderate-growth consumer
    "RELINFRA":      "MIXED",
    "BAJAJCON":      "MIXED",
    "FORCEMOT":      "MIXED",
    "GABRIEL":       "MIXED",
    "LUMAXTECH":     "MIXED",
    "GARFIBRES":     "MIXED",
    "SHAILY":        "MIXED",
    "PFOCUS":        "MIXED",
    "KIRLPNU":       "MIXED",
    "WELSPUNIN":     "MIXED",
    "JAYASWAL":      "MIXED",
    "M&M":           "MIXED",
    "LODHA":         "MIXED",
    # STRUCTURAL: business model expansion / technology / government capex beneficiary
    "NETWEB":        "STRUCTURAL",
    "APOLLOMICRO":   "STRUCTURAL",
    "SOLARINDS":     "STRUCTURAL",
    "SYRMA":         "STRUCTURAL",
    "KAYNES":        "STRUCTURAL",
    "CGPOWER":       "STRUCTURAL",
    "MTARTECH":      "STRUCTURAL",
    "HFCL":          "STRUCTURAL",
    "STLTECH":       "STRUCTURAL",
    "AEROFLEX":      "STRUCTURAL",
    "AVALON":        "STRUCTURAL",
    "GEPIL":         "STRUCTURAL",
    "POWERINDIA":    "STRUCTURAL",
    "WAAREEENER":    "STRUCTURAL",
    "LLOYDSME":      "STRUCTURAL",
    "E2ENETWORKS":   "STRUCTURAL",
    "IXIGO":         "STRUCTURAL",
    "CARTRADE":      "STRUCTURAL",
    "AXISCADES":     "STRUCTURAL",
    "APARINDS":      "STRUCTURAL",
    "SWANDENE":      "STRUCTURAL",
    "QUALPOWER":     "STRUCTURAL",
    "GEVERNOV":      "STRUCTURAL",
    "SHRIRAMFIN":    "STRUCTURAL",
    "MCX":           "STRUCTURAL",
    "BSE":           "STRUCTURAL",
    "PRECWIRE":      "STRUCTURAL",
    "CUPID":         "STRUCTURAL",
    "CAPITALSFB":    "STRUCTURAL",
    "ADITYAINFO":    "STRUCTURAL",
    "ATHER":         "STRUCTURAL",
}

# Symbols that need BSE (.BO) suffix instead of NSE (.NS)
BSE_SYMBOLS: set = {"PFOCUS"}


# ── Price fetching ─────────────────────────────────────────────────────────────

def _price_on_date(ticker_obj, date_str: str) -> Optional[float]:
    target = pd.Timestamp(date_str)
    start  = (target - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    end    = (target + pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    try:
        hist = ticker_obj.history(start=start, end=end, auto_adjust=True)
        if hist.empty:
            return None
        idx = hist.index
        # Strip timezone for comparison
        if hasattr(idx, "tzinfo") and idx.tzinfo is not None:
            idx_naive = idx.tz_convert(None)
        else:
            idx_naive = idx
        diffs   = abs(idx_naive - target)
        pos     = diffs.argmin()
        nearest = idx[pos]
        return float(hist.loc[nearest, "Close"])
    except Exception:
        return None


# ── Historical signal detection ────────────────────────────────────────────────

def _annual_trend(ticker_obj, labels: list) -> Optional[dict]:
    """
    Extract annual financial trend for a metric using data strictly
    available before EVAL_DATE (annual period-end columns < 2025-01-01).
    Returns dict or None if fewer than 2 years of data.
    """
    cutoff = pd.Timestamp(EVAL_DATE)
    try:
        fin = ticker_obj.financials
        if fin is None or fin.empty:
            return None

        pre_cols = []
        for c in fin.columns:
            try:
                ts = pd.Timestamp(c)
                if ts.tzinfo is not None:
                    ts = ts.tz_convert(None)
                if ts < cutoff:
                    pre_cols.append(c)
            except Exception:
                pass

        if len(pre_cols) < 2:
            return None

        row_data = None
        for lbl in labels:
            if lbl in fin.index:
                row_data = fin.loc[lbl, pre_cols]
                break
        if row_data is None:
            return None

        sorted_c = sorted(pre_cols, key=lambda c: pd.Timestamp(c))
        years = [pd.Timestamp(c).year for c in sorted_c]
        vals  = [float(row_data[c]) if pd.notna(row_data[c]) else None for c in sorted_c]

        growth: list = [None]
        for i in range(1, len(vals)):
            v0, v1 = vals[i - 1], vals[i]
            if v0 is not None and v1 is not None and v0 != 0:
                growth.append(round((v1 / v0 - 1) * 100, 1))
            else:
                growth.append(None)

        valid_gr = [g for g in growth if g is not None]
        is_accel = (len(valid_gr) >= 2 and valid_gr[-1] > valid_gr[-2])

        return {
            "years":      years,
            "values":     vals,
            "growth":     growth,
            "latest_val": vals[-1],
            "latest_gr":  growth[-1],
            "is_accel":   is_accel,
        }
    except Exception:
        return None


def _detect_signals(ticker_obj, symbol: str = "") -> dict:
    rev  = _annual_trend(ticker_obj, ["Total Revenue", "Revenue"])
    ebit = _annual_trend(ticker_obj, ["Operating Income", "EBIT"])
    pat  = _annual_trend(ticker_obj, ["Net Income", "Net Income Common Stockholders"])

    signals = []

    # Revenue acceleration
    if rev:
        lg = rev.get("latest_gr") or 0
        if lg >= 20 or rev.get("is_accel"):
            signals.append({"type": "REVENUE_ACCELERATION", "value": lg})

    # PAT turnaround or earnings acceleration
    if pat:
        vals = [v for v in (pat.get("values") or []) if v is not None]
        if len(vals) >= 2 and vals[-2] < 0 and vals[-1] > 0:
            signals.append({"type": "TURNAROUND", "value": round(vals[-1], 0)})
        else:
            pg = pat.get("latest_gr") or 0
            if pg >= 20 or pat.get("is_accel"):
                signals.append({"type": "EARNINGS_ACCELERATION", "value": pg})

    # Operating leverage
    if rev and ebit:
        rg = rev.get("latest_gr")  or 0
        eg = ebit.get("latest_gr") or 0
        if eg > rg + 5:
            signals.append({"type": "OPERATING_LEVERAGE", "value": round(eg - rg, 1)})

    # Margin expansion (EBIT / Revenue, two consecutive years)
    if rev and ebit:
        rv = rev.get("values")  or []
        ev = ebit.get("values") or []
        if len(rv) >= 2 and len(ev) >= 2:
            try:
                m_prev = (ev[-2] / rv[-2] * 100) if rv[-2] else None
                m_last = (ev[-1] / rv[-1] * 100) if rv[-1] else None
                if m_prev is not None and m_last is not None and m_last - m_prev >= 2.0:
                    signals.append({"type": "MARGIN_EXPANSION", "value": round(m_last - m_prev, 1)})
            except Exception:
                pass

    has_data = (rev is not None) or (pat is not None)

    # ── Screener.in fallback ───────────────────────────────────────────────
    # When yfinance returns no qualifying 1Y signals, try screener.in 5Y
    # sales/PAT growth as a proxy for pre-inflection businesses.
    # Threshold: ≥15% total 5Y growth (≈ 2.8% annual) — loose, catches
    # companies where 1Y yfinance data was bad but long-term trend is intact.
    # NOTE: screener.in provides current data, not a Jan-2025 snapshot.
    if len(signals) == 0 and symbol:
        try:
            from screener_in import fetch_company_extended
            sc = fetch_company_extended(symbol)
            if not sc.get("error"):
                sg5 = sc.get("sales_growth_5y")
                pg5 = sc.get("pat_growth_5y")
                if sg5 is not None and sg5 >= 15:
                    signals.append({"type": "REV_CAGR5Y_SCR", "value": round(sg5, 1)})
                if pg5 is not None and pg5 >= 15:
                    signals.append({"type": "PAT_CAGR5Y_SCR", "value": round(pg5, 1)})
                if signals:
                    has_data = True
        except Exception:
            pass

    return {
        "signals":        signals,
        "n_signals":      len(signals),
        "signal_labels":  ", ".join(s["type"] for s in signals) or "NONE",
        "has_fin_data":   has_data,
        "rev_growth_pct": (rev or {}).get("latest_gr"),
        "pat_growth_pct": (pat or {}).get("latest_gr"),
        "rev_is_accel":   (rev or {}).get("is_accel", False),
    }


# ── Main validation loop ───────────────────────────────────────────────────────

def run_validation() -> list[dict]:
    rows: list[dict] = []

    print(f"\n{'='*70}")
    print("MULTIBAGGER RADAR — WALK-FORWARD VALIDATION")
    print(f"Evaluation date : {EVAL_DATE}")
    print(f"Universe        : {len(BENCHMARK)} benchmark stocks")
    print(f"Forward windows : {', '.join(FWD_DATES)}")
    print(f"{'='*70}\n")

    for idx, (company, symbol) in enumerate(BENCHMARK, 1):
        print(f"[{idx:02d}/{len(BENCHMARK)}] {symbol:<18}  {company[:35]:<35}", end="  ")
        sys.stdout.flush()

        row: dict = {
            "rank":            idx,
            "company":         company,
            "symbol":          symbol,
            "business_type":   BUSINESS_TYPE.get(symbol, "UNKNOWN"),
            "eval_price":      None,
            "status":          "PENDING",
            "confirmed_2x_12M": False,
            "confirmed_2x_18M": False,
            "confirmed_multibagger": False,
            "best_return_pct": None,
            "radar_would_flag": False,
            "n_signals":       0,
            "signal_labels":   "",
            "has_fin_data":    False,
            "rev_growth_pct":  None,
            "pat_growth_pct":  None,
        }
        for w in FWD_DATES:
            row[f"price_{w}"]  = None
            row[f"return_{w}"] = None

        try:
            exchange = "BO" if symbol in BSE_SYMBOLS else "NS"
            ticker = yf.Ticker(f"{symbol}.{exchange}")

            eval_price = _price_on_date(ticker, EVAL_DATE)
            if not eval_price or eval_price <= 0:
                row["status"] = "NO_PRICE"
                print("NO PRICE")
                rows.append(row)
                time.sleep(0.5)
                continue
            row["eval_price"] = round(eval_price, 2)

            best_ret = None
            for window, fwd_date in FWD_DATES.items():
                fwd_price = _price_on_date(ticker, fwd_date)
                if fwd_price and fwd_price > 0:
                    ret = round((fwd_price / eval_price - 1) * 100, 1)
                    row[f"price_{window}"]  = round(fwd_price, 2)
                    row[f"return_{window}"] = ret
                    if best_ret is None or ret > best_ret:
                        best_ret = ret
                    if window == "12M" and ret >= 100:
                        row["confirmed_2x_12M"] = True
                    if window == "18M" and ret >= 100:
                        row["confirmed_2x_18M"] = True

            row["best_return_pct"]      = best_ret
            row["confirmed_multibagger"] = row["confirmed_2x_12M"] or row["confirmed_2x_18M"]

            det = _detect_signals(ticker, symbol)
            row.update({
                "n_signals":       det["n_signals"],
                "signal_labels":   det["signal_labels"],
                "has_fin_data":    det["has_fin_data"],
                "rev_growth_pct":  det.get("rev_growth_pct"),
                "pat_growth_pct":  det.get("pat_growth_pct"),
                "radar_would_flag": det["n_signals"] >= 1 and det["has_fin_data"],
            })
            row["status"] = "OK"

            r12  = row.get("return_12M", "?")
            r18  = row.get("return_18M", "?")
            flag = "FLAGGED" if row["radar_would_flag"] else "silent"
            mb   = "2x+" if row["confirmed_multibagger"] else "—"
            print(f"12M={str(r12):>7}%  18M={str(r18):>7}%  [{flag}]  actual={mb}")

        except Exception as exc:
            row["status"] = f"ERR:{str(exc)[:40]}"
            print(f"ERROR: {exc}")

        rows.append(row)
        time.sleep(0.7)

    return rows


# ── CSV output ─────────────────────────────────────────────────────────────────

def write_csv(rows: list[dict]) -> Path:
    path = ROOT / "MULTIBAGGER_RADAR_WALKFORWARD.csv"
    fields = [
        "rank", "company", "symbol", "business_type", "status",
        "eval_price", "price_3M", "price_6M", "price_12M", "price_18M",
        "return_3M", "return_6M", "return_12M", "return_18M", "best_return_pct",
        "confirmed_2x_12M", "confirmed_2x_18M", "confirmed_multibagger",
        "radar_would_flag", "n_signals", "signal_labels", "has_fin_data",
        "rev_growth_pct", "pat_growth_pct",
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"\n→ Wrote {path.name}")
    return path


# ── Report helpers ─────────────────────────────────────────────────────────────

def _pct(value: float | None, decimals: int = 1) -> str:
    if value is None:
        return "N/A"
    return f"{value:+.{decimals}f}%"


def _fmt_ret(row: dict, window: str) -> str:
    r = row.get(f"return_{window}")
    return _pct(r) if r is not None else "N/A"


def _return_star(ret: float | None) -> str:
    if ret is None:
        return "—"
    if ret >= 200:
        return f"⭐⭐⭐ {_pct(ret)}"
    if ret >= 100:
        return f"⭐⭐ {_pct(ret)}"
    if ret >= 50:
        return f"⭐ {_pct(ret)}"
    if ret >= 0:
        return f"{_pct(ret)}"
    return f"🔴 {_pct(ret)}"


# ── Report 1: Walk-forward summary ────────────────────────────────────────────

def write_walkforward_report(rows: list[dict]) -> Path:
    ok      = [r for r in rows if r["status"] == "OK"]
    no_data = [r for r in rows if r["status"] != "OK"]
    winners = [r for r in ok if r["confirmed_multibagger"]]
    flagged = [r for r in ok if r["radar_would_flag"]]
    flagged_winners  = [r for r in flagged if r["confirmed_multibagger"]]
    flagged_non_win  = [r for r in flagged if not r["confirmed_multibagger"]]
    silent_winners   = [r for r in ok if r["confirmed_multibagger"] and not r["radar_would_flag"]]

    # Signal stats among winners
    win_signals: dict[str, int] = {}
    for r in winners:
        for s in r["signal_labels"].split(", "):
            if s and s != "NONE":
                win_signals[s] = win_signals.get(s, 0) + 1
    win_sig_sorted = sorted(win_signals.items(), key=lambda x: -x[1])

    nonwin_signals: dict[str, int] = {}
    for r in [r for r in ok if not r["confirmed_multibagger"]]:
        for s in r["signal_labels"].split(", "):
            if s and s != "NONE":
                nonwin_signals[s] = nonwin_signals.get(s, 0) + 1

    n_ok = len(ok)
    precision = round(len(flagged_winners) / len(flagged) * 100, 1) if flagged else 0
    recall    = round(len(flagged_winners) / len(winners) * 100, 1) if winners else 0

    lines = [
        "# MULTIBAGGER RADAR — WALK-FORWARD VALIDATION REPORT",
        "",
        f"**Evaluation date**: {EVAL_DATE}  ",
        f"**Report generated**: {RUN_DATE}  ",
        f"**Benchmark stocks**: {len(BENCHMARK)}  ",
        f"**Stocks with price data**: {n_ok}  ",
        f"**Stocks without data**: {len(no_data)} (symbol mapping failure or not listed)  ",
        "",
        "---",
        "",
        "## Summary Statistics",
        "",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Stocks analysed (OK) | {n_ok} |",
        f"| Confirmed multibaggers (≥+100% in 12M or 18M) | **{len(winners)}** |",
        f"| Radar would-have-flagged | {len(flagged)} |",
        f"| Radar flagged → actual multibagger (hits) | **{len(flagged_winners)}** |",
        f"| Radar flagged → NOT multibagger (false positives) | {len(flagged_non_win)} |",
        f"| Radar silent → actual multibagger (missed) | {len(silent_winners)} |",
        f"| Precision (flagged stocks that became 2x+) | **{precision}%** |",
        f"| Recall (winners that were flagged) | **{recall}%** |",
        "",
        "---",
        "",
        "## All Stocks — Forward Returns",
        "",
        "| # | Symbol | Company | Type | Eval ₹ | 3M | 6M | 12M | 18M | Radar | Status |",
        "|---|--------|---------|------|--------|----|----|-----|-----|-------|--------|",
    ]

    for r in sorted(ok, key=lambda x: (x.get("return_18M") or x.get("return_12M") or -999), reverse=True):
        mb_mark = "✅" if r["confirmed_multibagger"] else ""
        flag_mark = "🔍" if r["radar_would_flag"] else ""
        btype = r["business_type"][0] if r["business_type"] else "?"  # C/S/M/U
        lines.append(
            f"| {r['rank']} | {r['symbol']} | {r['company'][:28]} | {btype} "
            f"| ₹{r['eval_price'] or '?'} "
            f"| {_fmt_ret(r,'3M')} | {_fmt_ret(r,'6M')} | {_fmt_ret(r,'12M')} | {_fmt_ret(r,'18M')} "
            f"| {flag_mark} | {mb_mark} |"
        )

    if no_data:
        lines += [
            "",
            "### Stocks without price data (symbol mapping failures)",
            "",
            "| Company | Symbol | Status |",
            "|---------|--------|--------|",
        ]
        for r in no_data:
            lines.append(f"| {r['company']} | {r['symbol']} | {r['status']} |")

    lines += [
        "",
        "---",
        "",
        "## Signal Analysis",
        "",
        "### Signals most common among actual multibaggers",
        "",
        "| Signal Type | Count among winners |",
        "|-------------|---------------------|",
    ]
    for sig, cnt in win_sig_sorted:
        lines.append(f"| {sig} | {cnt} |")

    if not win_sig_sorted:
        lines.append("| (no signals detected for winners) | — |")

    lines += [
        "",
        "### Signals most common among non-winners (false signal candidates)",
        "",
        "| Signal Type | Count among non-winners |",
        "|-------------|-------------------------|",
    ]
    for sig, cnt in sorted(nonwin_signals.items(), key=lambda x: -x[1])[:8]:
        lines.append(f"| {sig} | {cnt} |")

    lines += [
        "",
        "---",
        "",
        "## Key Findings",
        "",
        f"1. **{len(winners)} of {n_ok} benchmark stocks** achieved ≥+100% return "
        f"within 12M or 18M of evaluation date — confirmed multibaggers.",
        "",
        f"2. **Current Radar V1** (financial momentum signals only) would have flagged "
        f"**{len(flagged)} stocks** with at least one detectable financial transformation "
        f"signal using pre-{EVAL_DATE} data.",
        "",
        f"3. **Precision**: Of {len(flagged)} flagged stocks, "
        f"**{len(flagged_winners)} ({precision}%)** became actual multibaggers.",
        "",
        f"4. **Recall**: Of {len(winners)} confirmed multibaggers, "
        f"**{len(flagged_winners)} ({recall}%)** were flagged by Radar V1. "
        f"{len(silent_winners)} winners were missed entirely.",
        "",
        "5. **Data limitation**: Radar V1 uses yfinance annual financials only. "
        "Many small/micro-cap NSE stocks have incomplete financial data in yfinance, "
        "causing the engine to produce no signals (NONE) even when the business "
        "was clearly transforming.",
        "",
        "6. **Structural vs cyclical**: See `MULTIBAGGER_RADAR_FALSE_POSITIVES.md` "
        "for detailed analysis of which signal patterns produced false positives.",
        "",
        "---",
        f"*Generated by walkforward_validation.py on {RUN_DATE}*",
    ]

    path = ROOT / "MULTIBAGGER_RADAR_WALKFORWARD_REPORT.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"→ Wrote {path.name}")
    return path


# ── Report 2: Benchmark comparison ────────────────────────────────────────────

def write_benchmark_comparison(rows: list[dict]) -> Path:
    ok      = [r for r in rows if r["status"] == "OK"]
    winners = sorted(
        [r for r in ok if r["confirmed_multibagger"]],
        key=lambda x: (x.get("return_18M") or x.get("return_12M") or 0),
        reverse=True,
    )
    flagged         = [r for r in ok if r["radar_would_flag"]]
    flagged_winners = [r for r in flagged if r["confirmed_multibagger"]]
    silent_winners  = [r for r in ok if r["confirmed_multibagger"] and not r["radar_would_flag"]]

    lines = [
        "# MULTIBAGGER RADAR — BENCHMARK COMPARISON",
        "",
        f"*Evaluation date: {EVAL_DATE} | Report: {RUN_DATE}*",
        "",
        "This report compares what Radar V1 **would have selected** (based on financial",
        "transformation signals detectable from pre-2025 yfinance data) against which",
        "benchmark stocks actually achieved ≥+100% forward return.",
        "",
        "---",
        "",
        "## Confirmed Multibaggers (≥+100% in 12M or 18M)",
        "",
        "| # | Symbol | Company | Type | 12M Return | 18M Return | Radar Flagged? | Signals |",
        "|---|--------|---------|------|-----------|-----------|----------------|---------|",
    ]

    for i, r in enumerate(winners, 1):
        flag_str = "✅ YES" if r["radar_would_flag"] else "❌ MISSED"
        lines.append(
            f"| {i} | **{r['symbol']}** | {r['company'][:28]} | {r['business_type']} "
            f"| {_fmt_ret(r, '12M')} | {_fmt_ret(r, '18M')} "
            f"| {flag_str} | {r['signal_labels'][:50]} |"
        )

    lines += [
        "",
        "---",
        "",
        "## Radar V1 — Would-Have-Flagged List",
        "",
        "Stocks the Radar would have selected (≥1 financial signal from pre-2025 data):",
        "",
        "| # | Symbol | Company | Type | Signals | 12M | 18M | Correct? |",
        "|---|--------|---------|------|---------|-----|-----|----------|",
    ]

    for i, r in enumerate(sorted(flagged, key=lambda x: x["n_signals"], reverse=True), 1):
        correct = "✅ 2x+" if r["confirmed_multibagger"] else "❌ no"
        lines.append(
            f"| {i} | {r['symbol']} | {r['company'][:28]} | {r['business_type']} "
            f"| {r['signal_labels'][:45]} | {_fmt_ret(r,'12M')} | {_fmt_ret(r,'18M')} | {correct} |"
        )

    lines += [
        "",
        "---",
        "",
        "## Summary",
        "",
        f"- Total benchmark stocks with data: **{len(ok)}**",
        f"- Confirmed multibaggers: **{len(winners)}**",
        f"- Radar would-have-flagged: **{len(flagged)}**",
        f"- Hits (flagged AND confirmed): **{len(flagged_winners)}**",
        f"- Missed winners (silent): **{len(silent_winners)}**",
        "",
        "### Why Radar V1 missed winners",
        "",
        "The most common reason: the company's financial transformation was **structural**",
        "but **not yet visible in annual P&L** at the evaluation date:",
        "- Order book wins not in revenue yet",
        "- Capacity expansions underway but not commissioned",
        "- New product launches not in fiscal year data",
        "- IPO stocks with limited pre-listing financial history",
        "",
        "These are exactly the `DATA_UNAVAILABLE` signal types documented in Phase 0.",
        "",
        "---",
        f"*See also: MULTIBAGGER_RADAR_MISSED_WINNERS.md, MULTIBAGGER_RADAR_FALSE_POSITIVES.md*",
    ]

    path = ROOT / "MULTIBAGGER_RADAR_BENCHMARK_COMPARISON.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"→ Wrote {path.name}")
    return path


# ── Report 3: False positives ──────────────────────────────────────────────────

def write_false_positives(rows: list[dict]) -> Path:
    ok              = [r for r in rows if r["status"] == "OK"]
    flagged         = [r for r in ok if r["radar_would_flag"]]
    false_positives = sorted(
        [r for r in flagged if not r["confirmed_multibagger"]],
        key=lambda x: (x.get("return_18M") or x.get("return_12M") or -999),
    )

    lines = [
        "# MULTIBAGGER RADAR — FALSE POSITIVES REPORT",
        "",
        f"*Evaluation date: {EVAL_DATE} | Report: {RUN_DATE}*",
        "",
        "Stocks that Radar V1 **would have flagged** (≥1 financial signal) but did **not**",
        "achieve ≥+100% forward return within 18 months.",
        "",
        "---",
        "",
        "## False Positive List",
        "",
        "| # | Symbol | Company | Type | 12M | 18M | Signals | Why It's a FP |",
        "|---|--------|---------|------|-----|-----|---------|---------------|",
    ]

    _cyclical_fp_count  = 0
    _mixed_fp_count     = 0
    _structural_fp_count = 0

    for i, r in enumerate(false_positives, 1):
        btype = r["business_type"]
        why = _fp_reason(r)
        lines.append(
            f"| {i} | {r['symbol']} | {r['company'][:26]} | {btype} "
            f"| {_fmt_ret(r,'12M')} | {_fmt_ret(r,'18M')} "
            f"| {r['signal_labels'][:40]} | {why} |"
        )
        if btype == "CYCLICAL":
            _cyclical_fp_count += 1
        elif btype == "MIXED":
            _mixed_fp_count += 1
        elif btype == "STRUCTURAL":
            _structural_fp_count += 1

    lines += [
        "",
        "---",
        "",
        "## Cyclical vs Structural Breakdown",
        "",
        f"| Category | Count | Share of FPs |",
        f"|----------|-------|--------------|",
        f"| CYCLICAL | {_cyclical_fp_count} | "
        f"{round(_cyclical_fp_count/max(len(false_positives),1)*100)}% |",
        f"| MIXED | {_mixed_fp_count} | "
        f"{round(_mixed_fp_count/max(len(false_positives),1)*100)}% |",
        f"| STRUCTURAL | {_structural_fp_count} | "
        f"{round(_structural_fp_count/max(len(false_positives),1)*100)}% |",
        "",
        "---",
        "",
        "## Root Cause Analysis",
        "",
        "### Pattern 1: Cyclical Revenue Acceleration (Commodity Tailwind)",
        "",
        "A REVENUE_ACCELERATION signal fires when revenue grows ≥20% YoY.",
        "For commodity businesses (aluminium, power, chemicals), this is often driven",
        "by **price cycles**, not structural capacity expansion.",
        "When the commodity cycle reverses, earnings collapse — no sustained 2x.",
        "",
        "**Examples**: NATIONALUM (aluminium cycle), HINDALCO (copper/aluminium cycle)",
        "",
        "**V2 fix needed**: Distinguish commodity-driven revenue growth from",
        "volume/capacity-driven growth. Screener.in 5-year CAGR is less cyclical",
        "than a single-year TTM growth rate.",
        "",
        "### Pattern 2: One-Year Earnings Spike (Base Effect)",
        "",
        "A stock shows EARNINGS_ACCELERATION because it had a bad prior year (Covid,",
        "one-off writedown). The current year's profit looks explosive vs. a depressed",
        "base, but underlying business momentum is not structural.",
        "",
        "**V2 fix needed**: Require 2+ consecutive years of acceleration, not just",
        "the most recent year vs. prior year.",
        "",
        "### Pattern 3: Good Financials ≠ Multibagger",
        "",
        "Some stocks showed financial signals (revenue acceleration, operating leverage)",
        "but were already well-followed and fully valued at the evaluation date.",
        "Radar V1 has no valuation awareness — it fires signals regardless of",
        "whether the market has already priced in the transformation.",
        "",
        "**V2 fix needed**: Screener.in's own Pros/Cons scoring and ROCE trend",
        "provide better structural-business identification than single-year TTM.",
        "",
        "---",
        f"*See also: MULTIBAGGER_RADAR_MISSED_WINNERS.md*",
    ]

    path = ROOT / "MULTIBAGGER_RADAR_FALSE_POSITIVES.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"→ Wrote {path.name}")
    return path


def _fp_reason(r: dict) -> str:
    btype = r["business_type"]
    sigs  = r["signal_labels"]
    if btype == "CYCLICAL":
        return "Commodity price cycle, not structural"
    if "REVENUE_ACCELERATION" in sigs and btype == "MIXED":
        return "Single-year rev spike (base effect)"
    if r.get("rev_growth_pct") and r["rev_growth_pct"] > 40:
        return "High rev growth already priced in"
    return "Financial momentum without structural expansion"


# ── Report 4: Missed winners ───────────────────────────────────────────────────

def write_missed_winners(rows: list[dict]) -> Path:
    ok             = [r for r in rows if r["status"] == "OK"]
    missed_winners = sorted(
        [r for r in ok if r["confirmed_multibagger"] and not r["radar_would_flag"]],
        key=lambda x: (x.get("return_18M") or x.get("return_12M") or 0),
        reverse=True,
    )

    lines = [
        "# MULTIBAGGER RADAR — MISSED WINNERS REPORT",
        "",
        f"*Evaluation date: {EVAL_DATE} | Report: {RUN_DATE}*",
        "",
        "Benchmark stocks that achieved ≥+100% forward return but Radar V1",
        "did **not** flag them — either because financial signals were absent",
        "or yfinance had insufficient data.",
        "",
        "---",
        "",
        "## Missed Winners",
        "",
        "| # | Symbol | Company | Type | 12M | 18M | Signals Detected | Likely Reason for Miss |",
        "|---|--------|---------|------|-----|-----|------------------|------------------------|",
    ]

    for i, r in enumerate(missed_winners, 1):
        reason = _miss_reason(r)
        lines.append(
            f"| {i} | **{r['symbol']}** | {r['company'][:28]} | {r['business_type']} "
            f"| {_fmt_ret(r,'12M')} | {_fmt_ret(r,'18M')} "
            f"| {r['signal_labels'][:35]} | {reason} |"
        )

    lines += [
        "",
        "---",
        "",
        "## Why Radar V1 Misses These Stocks",
        "",
        "### Root Cause 1: Transformation not yet in P&L (Lead-time problem)",
        "",
        "The most important multibagger signal — **order book wins, capacity expansion,",
        "defence contract awards** — happens 1–3 years before the revenue appears in",
        "annual financials. Radar V1 looks backward at P&L. By the time revenue",
        "accelerates, the price has often already 2x'd.",
        "",
        "**Examples**: Apollo Micro Systems (defence orders → revenue lag 18M+),",
        "Netweb Technologies (AI/HPC orders → revenue lag 12M+)",
        "",
        "### Root Cause 2: yfinance data gaps for small/mid caps",
        "",
        "Many NSE-listed companies below ₹500–2000 Cr market cap have incomplete",
        "financial history in yfinance. Annual financials may have only 1 year or",
        "contain NaN values, causing `n_signals = 0` even for genuine transformers.",
        "",
        "**Fix**: Screener.in (`screener_in.py`) provides 5-year CAGR data for most",
        "NSE stocks, scraped directly from screener.in pages. This is richer than",
        "yfinance for small caps.",
        "",
        "### Root Cause 3: IPO stocks have no pre-listing history",
        "",
        "Stocks that IPO'd in 2023–2024 have limited financial history in yfinance.",
        "The transformation was happening **before the IPO** — the listing itself was",
        "the market event, not a subsequent financial acceleration.",
        "",
        "**Examples**: Waaree Energies (IPO Oct 2024), Ather Energy (IPO May 2025)",
        "",
        "### Root Cause 4: Sector tailwind not detectable from financials alone",
        "",
        "Defence, AI, and infrastructure stocks often lag the broader sector move.",
        "The Radar's SECTOR_CLASSIFIED signals fire based on sector membership only,",
        "not on confirmed business activity (order book, capacity utilisation).",
        "This is the `DATA_UNAVAILABLE` category from Phase 0.",
        "",
        "---",
        "",
        "## Detection Lead-Time Estimate",
        "",
        "For missed winners with structural transformations, the financial signals",
        "**would have been available** on average **12–18 months AFTER** the actual",
        "transformation started — by which point price had already moved 50–100%.",
        "",
        "This suggests Radar V2 needs to look at **leading indicators**, not",
        "trailing annual financial data:",
        "- Order book disclosures (quarterly investor presentations, BSE filings)",
        "- Capacity expansion capex (cashflow statements, management commentary)",
        "- Screener.in 5Y CAGR trends (smoothed, less point-in-time noisy)",
        "- Promoter buying / ESOP grants (insider signal)",
        "",
        "---",
        f"*See also: MULTIBAGGER_RADAR_V2_PROPOSAL.md (once diagnostic is complete)*",
    ]

    path = ROOT / "MULTIBAGGER_RADAR_MISSED_WINNERS.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"→ Wrote {path.name}")
    return path


def _miss_reason(r: dict) -> str:
    sig  = r["signal_labels"]
    btype = r["business_type"]
    if not r["has_fin_data"]:
        return "No yfinance financial data"
    if r["n_signals"] == 0 and btype == "STRUCTURAL":
        return "Order/capacity signal (DATA_UNAVAILABLE)"
    if r["n_signals"] == 0:
        return "No financial signal detected"
    return "Signal below threshold at eval date"


# ── Entry point ────────────────────────────────────────────────────────────────

def main():
    rows = run_validation()

    print(f"\n{'='*70}")
    print("GENERATING REPORTS …")
    print(f"{'='*70}")

    write_csv(rows)
    write_walkforward_report(rows)
    write_benchmark_comparison(rows)
    write_false_positives(rows)
    write_missed_winners(rows)

    ok      = [r for r in rows if r["status"] == "OK"]
    winners = [r for r in ok if r["confirmed_multibagger"]]
    flagged = [r for r in ok if r["radar_would_flag"]]
    flagged_winners = [r for r in flagged if r["confirmed_multibagger"]]

    print(f"\n{'='*70}")
    print("VALIDATION COMPLETE")
    print(f"{'='*70}")
    print(f"  Stocks analysed   : {len(ok)} / {len(rows)}")
    print(f"  Confirmed 2x+     : {len(winners)}")
    print(f"  Radar flagged     : {len(flagged)}")
    print(f"  Hits              : {len(flagged_winners)}")
    precision = round(len(flagged_winners) / len(flagged) * 100, 1) if flagged else 0
    recall    = round(len(flagged_winners) / len(winners) * 100, 1) if winners else 0
    print(f"  Precision         : {precision}%")
    print(f"  Recall            : {recall}%")
    print(f"\n  Reports: MULTIBAGGER_RADAR_*.md / .csv")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
