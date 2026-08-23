# tab_multibagger_radar.py
# Streamlit tab: NEXT MULTIBAGGER RADAR — Research layer only.
# RESEARCH ONLY — NOT A BUY RECOMMENDATION.
# No imports from paper_engine, broker, paper_scheduler, or any trading module.
# VIVEK and OUR signals displayed in "Context Only" section — never drive scores.

import streamlit as st
import json
import os
import time
from typing import List, Optional

from research.radar_types import CompanyRadarProfile


# ── Caching ──────────────────────────────────────────────────────────────────

# Cross-process disk cache for the radar scan result. The scan builds up to 80
# live company profiles (a few minutes cold), so we persist the serialised
# result and share it across Streamlit instances/restarts. Without this, every
# process (and every 1h in-memory TTL expiry) triggers a fresh multi-minute
# scan and the tab looks empty while it runs. Never persists errors/empties.
_RADAR_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 ".radar_candidates_cache.json")
_RADAR_CACHE_TTL = 6 * 3600  # 6h freshness; manual "Refresh Scan" forces a rebuild


def _read_radar_disk_cache() -> Optional[List[dict]]:
    """Return cached candidate dicts if the disk cache is fresh and valid, else None."""
    try:
        with open(_RADAR_CACHE_FILE, "r") as fh:
            blob = json.load(fh)
        if time.time() - float(blob.get("ts", 0)) > _RADAR_CACHE_TTL:
            return None
        data = blob.get("data")
        if isinstance(data, list) and data and not data[0].get("_error"):
            return data
    except (FileNotFoundError, json.JSONDecodeError, ValueError, OSError, AttributeError):
        pass
    return None


def _write_radar_disk_cache(data: List[dict]) -> None:
    """Persist a successful scan result atomically. Never persists errors/empties.

    Uses ``default=str`` and swallows all errors so a serialization/IO problem
    can never bubble up into the Streamlit render path.
    """
    if not data or (isinstance(data, list) and data and data[0].get("_error")):
        return
    try:
        ts = time.time()
        blob = {"ts": ts, "data": data}
        # Embed the canonical run-metadata contract so the artifact is
        # self-describing and BOTH frontends read one run identity/versions
        # (source of truth). Never let a metadata error block the cache write.
        try:
            import multibagger_run as _mrun
            blob["run_metadata"] = _mrun.build_run_metadata(
                ts, data, source="live_scan"
            ).to_dict()
        except Exception:
            pass
        tmp = _RADAR_CACHE_FILE + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(blob, fh, default=str)
        os.replace(tmp, _RADAR_CACHE_FILE)
    except Exception:
        try:
            os.remove(_RADAR_CACHE_FILE + ".tmp")
        except OSError:
            pass


def _clear_radar_disk_cache() -> None:
    """Remove the disk cache so the next load performs a fresh scan."""
    try:
        os.remove(_RADAR_CACHE_FILE)
    except OSError:
        pass


@st.cache_data(ttl=3600, show_spinner=False)
def _load_radar_candidates(_dummy: int = 0) -> List[dict]:
    """Fetch and score up to 80-stock universe. Returns list of serialised dicts.

    Reads a shared disk cache first so cold starts populate in seconds; only
    performs the full multi-minute scan when the disk cache is missing/stale.
    """
    cached = _read_radar_disk_cache()
    if cached is not None:
        return cached
    try:
        from services.multibagger_service import get_radar_candidates
        # Source the scan universe from the corrected multi-path Discovery Funnel
        # (discovery_queue.json) so the tab researches the SAME candidates the
        # pipeline does — this is what surfaces the structural mid-caps the old
        # cheap-score triage dropped. Falls back to the service default
        # (opportunity_finder) when the queue is missing/empty. Does NOT touch
        # Conviction V2 / TS / the evidence gate — only which symbols are scanned.
        universe = None
        try:
            from discovery_funnel import get_research_queue_symbols
            universe = get_research_queue_symbols(top_n=80) or None
        except Exception:
            universe = None
        profiles = get_radar_candidates(universe=universe, n=30)
        result = [_profile_to_dict(p) for p in profiles]
    except Exception as exc:
        return [{"_error": str(exc)}]
    _write_radar_disk_cache(result)
    return result


@st.cache_data(ttl=1800, show_spinner=False)
def _load_company_profile(symbol: str, _dummy: int = 0) -> Optional[dict]:
    """Build a single deep-dive profile. Returns serialised dict or None."""
    try:
        from services.multibagger_service import build_company_profile
        profile = build_company_profile(symbol)
        return _profile_to_dict(profile) if profile else None
    except Exception:
        return None


def _profile_to_dict(p: CompanyRadarProfile) -> dict:
    """Serialise a CompanyRadarProfile to a plain dict for Streamlit caching."""
    if p is None:
        return {}
    return {
        "symbol": p.symbol,
        "company_name": p.company_name,
        "sector": p.sector,
        "yf_sector": p.yf_sector,
        "industry": p.industry,
        "market_cap_cr": p.market_cap_cr,
        # Scores
        "multibagger_radar_score": p.multibagger_radar_score,
        "radar_classification": p.radar_classification,
        # Evidence gate (label tier — never affects the score)
        "multibagger_tier": getattr(p, "multibagger_tier", "RESEARCH_CANDIDATE"),
        "multibagger_tier_label": getattr(p, "multibagger_tier_label", "Research Candidate"),
        "multibagger_tier_rank": getattr(p, "multibagger_tier_rank", 1),
        "scale_band": getattr(p, "scale_band", "UNKNOWN"),
        "scale_constrained": getattr(p, "scale_constrained", False),
        "scale_asymmetry": getattr(p, "scale_asymmetry", "UNKNOWN"),
        "cyclicality": getattr(p, "cyclicality", "UNKNOWN"),
        "multibagger_section": getattr(p, "multibagger_section", "DISCOVERY"),
        "data_incomplete": getattr(p, "data_incomplete", False),
        "evidence_gate_note": getattr(p, "evidence_gate_note", ""),
        "score_business_transformation": p.score_business_transformation,
        "score_earnings_inflection": p.score_earnings_inflection,
        "score_runway_proxy": p.score_runway_proxy,
        "score_valuation": p.score_valuation,
        "valuation_data_available": p.valuation_data_available,
        "score_market_attention": p.score_market_attention,
        "score_risk": p.score_risk,
        # WHAT IS CHANGING?
        "transformation_count": p.transformation_count,
        "primary_theme": p.primary_theme,
        "secondary_themes": p.secondary_themes,
        "active_transformations": [
            {
                "type": s.type,
                "label": s.label,
                "metric": s.metric,
                "source": s.source,
                "evidence_quality": s.evidence_quality,
                "confidence": s.confidence,
                "direction": s.direction,
            }
            for s in p.active_transformations
        ],
        # Financial growth
        "revenue_growth_pct": p.revenue_growth_pct,
        "eps_growth_pct": p.eps_growth_pct,
        # Revenue trend
        "revenue_trend": _trend_to_dict(p.revenue_trend),
        "ebitda_trend": _trend_to_dict(p.ebitda_trend),
        "pat_trend": _trend_to_dict(p.pat_trend),
        "ebitda_margin_trend": _trend_to_dict(p.ebitda_margin_trend),
        # BUSINESS QUALITY
        "roe_pct": p.roe_pct,
        "roce_pct": p.roce_pct,
        "debt_to_equity": p.debt_to_equity,
        "pe_trailing": p.pe_trailing,
        "fcf_cr": p.fcf_cr,
        "ebitda_margin_latest_pct": p.ebitda_margin_latest_pct,
        # MARKET CONFIRMATION
        "our_score": p.our_score,
        "our_setup_type": p.our_setup_type,
        "vol_ratio": p.vol_ratio,
        "rsi": p.rsi,
        "adx": p.adx,
        "price_vs_200d_pct": p.price_vs_200d_pct,
        "ret_1m_pct": p.ret_1m_pct,
        "ret_3m_pct": p.ret_3m_pct,
        "vivek_signal": p.vivek_signal,
        "vivek_trend": p.vivek_trend,
        "vivek_golden_cross": p.vivek_golden_cross,
        "vivek_ema_alignment": p.vivek_ema_alignment,
        # Narrative
        "why_on_radar": p.why_on_radar,
        "top_risks": p.top_risks,
        "what_must_happen": p.what_must_happen,
        # Data quality
        "data_completeness_pct": p.data_completeness_pct,
        "data_gaps": p.data_gaps,
        "data_timestamp": p.data_timestamp,
    }


def _trend_to_dict(trend) -> Optional[dict]:
    if trend is None:
        return None
    return {
        "metric_name": trend.metric_name,
        "years": trend.years,
        "values": trend.values,
        "growth_rates": trend.growth_rates,
        "is_accelerating": trend.is_accelerating,
        "latest_value": trend.latest_value,
        "evidence_quality": trend.evidence_quality,
    }


# ── Classification colours ────────────────────────────────────────────────────

_CLASSIFICATION_COLOR = {
    "EARLY_TRANSFORMATION": "#2196F3",   # blue — undiscovered
    "ACCELERATING":         "#4CAF50",   # green — emerging
    "SCALING":              "#FF9800",   # amber — well-discovered
    "WATCH":                "#9E9E9E",   # grey — watch list
    "HIGH_RISK":            "#F44336",   # red — caution
    "INSUFFICIENT_DATA":    "#607D8B",   # blue-grey
}

_CLASSIFICATION_ICON = {
    "EARLY_TRANSFORMATION": "UNDISCOVERED",
    "ACCELERATING":         "ACCELERATING",
    "SCALING":              "SCALING",
    "WATCH":                "WATCH",
    "HIGH_RISK":            "HIGH RISK",
    "INSUFFICIENT_DATA":    "DATA LIMITED",
}

_PILLAR_LABELS = {
    "score_business_transformation": "Business Transformation (30%)",
    "score_earnings_inflection":     "Earnings Inflection (20%)",
    "score_runway_proxy":            "Size/Theme Runway Proxy (15%)",
    "score_valuation":               "Valuation (10%)",
    "score_market_attention":        "Market Attention (15%)",
    "score_risk":                    "Risk (10% inverted)",
}

_EQ_LABEL = {
    "REPORTED":         "REPORTED",
    "DERIVED":          "DERIVED (financial)",
    "SECTOR_CLASSIFIED": "SECTOR (theme only)",
    "UNAVAILABLE":      "DATA UNAVAILABLE",
}

_EQ_COLOR = {
    "REPORTED":         "#4CAF50",
    "DERIVED":          "#2196F3",
    "SECTOR_CLASSIFIED": "#FF9800",
    "UNAVAILABLE":      "#9E9E9E",
}


# ── Helper renderers ─────────────────────────────────────────────────────────

def _fmt_optional(v, fmt="{:.1f}", suffix="", na="N/A") -> str:
    if v is None:
        return na
    try:
        return fmt.format(v) + suffix
    except Exception:
        return str(v)


def _score_bar(label: str, score: int, color: str = "#2196F3") -> None:
    pct = max(0, min(100, score))
    st.markdown(
        f"""
        <div style="margin-bottom:8px">
          <div style="display:flex;justify-content:space-between;font-size:12px;
                      color:var(--text-color,#ccc);margin-bottom:2px">
            <span>{label}</span><span><b>{pct}</b>/100</span>
          </div>
          <div style="background:rgba(255,255,255,0.07);border-radius:4px;height:8px;overflow:hidden">
            <div style="background:{color};width:{pct}%;height:8px;border-radius:4px;
                        transition:width 0.3s"></div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _metric_card(label: str, value: str, note: str = "") -> None:
    note_html = (
        f'<div style="font-size:10px;color:#777;margin-top:2px">{note}</div>'
        if note else ""
    )
    st.markdown(
        f"""
        <div style="border:1px solid rgba(255,255,255,0.08);border-radius:6px;
                    padding:8px 12px;margin-bottom:6px;background:rgba(255,255,255,0.02)">
          <div style="font-size:10px;color:#666;text-transform:uppercase;
                      letter-spacing:0.5px">{label}</div>
          <div style="font-size:16px;font-weight:600;color:var(--text-color,#eee);
                      margin-top:2px">{value}</div>
          {note_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _section_header(title: str, icon: str = "") -> None:
    st.markdown(
        f'<div style="border-left:3px solid #2196F3;padding-left:10px;'
        f'margin:18px 0 10px 0;font-size:13px;font-weight:700;letter-spacing:0.8px;'
        f'text-transform:uppercase;color:#aaa">'
        f'{icon + " " if icon else ""}{title}</div>',
        unsafe_allow_html=True,
    )


def _badge(text: str, color: str = "#555") -> str:
    return (
        f'<span style="display:inline-block;padding:3px 9px;border-radius:12px;'
        f'font-size:10px;font-weight:600;background:{color};color:#fff;'
        f'margin-right:4px;margin-bottom:3px;white-space:nowrap">'
        f'{text}</span>'
    )


# ── Sub-section: WHAT IS CHANGING? ───────────────────────────────────────────

def _render_what_is_changing(p: dict) -> None:
    _section_header("WHAT IS CHANGING?")

    signals = p.get("active_transformations", [])
    financial = [s for s in signals if s.get("evidence_quality") == "DERIVED"
                 and s.get("direction") == "POSITIVE"]
    sector_cls = [s for s in signals if s.get("evidence_quality") == "SECTOR_CLASSIFIED"]
    unavailable = [s for s in signals if s.get("evidence_quality") == "UNAVAILABLE"]

    # Financial signals (derived from financial data)
    if financial:
        st.markdown("**Measurable Financial Transformations** *(derived from reported data)*")
        for sig in financial:
            eq_color = _EQ_COLOR.get(sig.get("evidence_quality", "UNAVAILABLE"), "#555")
            eq_label = _EQ_LABEL.get(sig.get("evidence_quality", ""), "")
            conf = sig.get("confidence", "")
            st.markdown(
                f"""
                <div style="border:1px solid {eq_color}33;border-left:3px solid {eq_color};
                     border-radius:4px;padding:8px 12px;margin-bottom:6px;
                     background:rgba(255,255,255,0.02)">
                  <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;
                              flex-wrap:wrap">
                    <span style="font-size:13px;font-weight:600;color:#eee">
                      {sig.get('label','')}
                    </span>
                    {_badge(eq_label, eq_color)}
                    {_badge(conf) if conf else ''}
                  </div>
                  <div style="font-size:12px;color:#aaa">{sig.get('metric','')}</div>
                  <div style="font-size:10px;color:#555;margin-top:2px">
                    Source: {sig.get('source','')}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    else:
        st.markdown(
            '<div style="color:#666;font-size:12px;padding:8px 0">'
            'No measurable financial transformation detected. '
            'Revenue, earnings, and margin data did not meet thresholds.</div>',
            unsafe_allow_html=True,
        )

    # Sector theme signals
    if sector_cls:
        st.markdown("**Sector Theme Positioning** *(sector classification — not measured outcome)*")
        for sig in sector_cls:
            eq_color = _EQ_COLOR.get("SECTOR_CLASSIFIED", "#FF9800")
            st.markdown(
                f"""
                <div style="border:1px solid {eq_color}33;border-left:3px solid {eq_color};
                     border-radius:4px;padding:8px 12px;margin-bottom:6px;
                     background:rgba(255,255,255,0.02)">
                  <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;
                              flex-wrap:wrap">
                    <span style="font-size:13px;font-weight:600;color:#eee">
                      {sig.get('label','')}
                    </span>
                    {_badge('SECTOR THEME', eq_color)}
                  </div>
                  <div style="font-size:12px;color:#aaa">{sig.get('metric','')}</div>
                  <div style="font-size:10px;color:#555;margin-top:2px">
                    Sector themes describe industry positioning, not financial outcomes.
                    Treat as contextual background, not a transformation signal.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # DATA_UNAVAILABLE signals — collapsed
    with st.expander(f"DATA UNAVAILABLE — {len(unavailable)} types require filing data not in yfinance"):
        for sig in unavailable:
            st.markdown(f"- **{sig.get('label','')}**: {sig.get('metric','')}")
        st.markdown(
            "*Order book, capacity, exports, new products, etc. require quarterly filing "
            "data not available from yfinance. Never inferred from sector or price.*"
        )


# ── Sub-section: BUSINESS QUALITY ────────────────────────────────────────────

def _render_business_quality(p: dict) -> None:
    _section_header("BUSINESS QUALITY")
    c1, c2, c3 = st.columns(3)

    with c1:
        _metric_card("ROE (%)", _fmt_optional(p.get("roe_pct"), suffix="%"),
                     "Return on Equity")
        _metric_card("ROCE (%)", _fmt_optional(p.get("roce_pct"), suffix="%"),
                     "Return on Capital Employed")

    with c2:
        de = p.get("debt_to_equity")
        de_note = "Low leverage" if de is not None and de < 0.5 else (
            "High leverage — monitor" if de is not None and de > 1.5 else "Moderate")
        _metric_card("D/E Ratio", _fmt_optional(de, fmt="{:.2f}"), de_note)
        _metric_card("FCF (Cr)", _fmt_optional(p.get("fcf_cr"), fmt="₹{:.0f}"),
                     "Free Cash Flow (Operating CF − Capex)")

    with c3:
        _metric_card("EBITDA Margin",
                     _fmt_optional(p.get("ebitda_margin_latest_pct"), suffix="%"),
                     "Latest annual EBITDA margin")
        pe = p.get("pe_trailing")
        pe_note = "Valuation data available" if pe else "P/E not available from yfinance"
        _metric_card("P/E (trailing)", _fmt_optional(pe, fmt="{:.1f}x"), pe_note)

    # Trend (text table)
    rev_t = p.get("revenue_trend")
    ebt_t = p.get("ebitda_trend")
    pat_t = p.get("pat_trend")

    if rev_t or ebt_t or pat_t:
        st.markdown("**Multi-Year Financial Trend** *(from yfinance.financials)*")
        for trend in [rev_t, ebt_t, pat_t]:
            if trend is None:
                continue
            years  = trend.get("years", [])
            values = trend.get("values", [])
            rates  = trend.get("growth_rates", [])
            if not years or not values:
                continue
            rows = []
            for i, yr in enumerate(years):
                v = values[i] if i < len(values) else None
                r = rates[i]  if i < len(rates)  else None
                v_str = "₹{:.0f}Cr".format(v / 1e7) if v is not None else "N/A"
                r_str = "{:+.1f}%".format(r) if r is not None else "—"
                rows.append(f"{yr}: {v_str} ({r_str})")
            accel_label = " — ACCELERATING" if trend.get("is_accelerating") else ""
            st.markdown(
                f"<div style='font-size:12px;color:#888;padding:4px 0'>"
                f"<b>{trend.get('metric_name','')}</b>{accel_label}: "
                f"{' | '.join(rows)}</div>",
                unsafe_allow_html=True,
            )


# ── Sub-section: MARKET CONFIRMATION ─────────────────────────────────────────

def _render_market_confirmation(p: dict) -> None:
    _section_header("MARKET CONFIRMATION")

    st.info(
        "Context Only — NOT part of Business Transformation or Earnings score. "
        "OUR and VIVEK signals are read-only references from existing strategies. "
        "They do not drive the Multibagger Radar score."
    )

    c1, c2, c3, c4 = st.columns(4)

    with c1:
        our = p.get("our_score")
        _metric_card("OUR Score", str(our) if our is not None else "N/A",
                     f"Setup: {p.get('our_setup_type') or 'N/A'}")
        _metric_card("RSI", _fmt_optional(p.get("rsi"), fmt="{:.1f}"), "14-period")

    with c2:
        _metric_card("ADX", _fmt_optional(p.get("adx"), fmt="{:.1f}"), "Trend strength")
        _metric_card("Vol Ratio", _fmt_optional(p.get("vol_ratio"), fmt="{:.1f}x"),
                     "vs 20-day avg")

    with c3:
        _metric_card("Vs 200DMA", _fmt_optional(p.get("price_vs_200d_pct"), suffix="%"),
                     "Price vs 200-day EMA")
        _metric_card("1M Return", _fmt_optional(p.get("ret_1m_pct"), suffix="%"), "")

    with c4:
        _metric_card("3M Return", _fmt_optional(p.get("ret_3m_pct"), suffix="%"), "")
        vivek = p.get("vivek_signal") or "N/A"
        vivek_trend = p.get("vivek_trend") or "N/A"
        _metric_card("VIVEK Signal", vivek, f"Trend: {vivek_trend}")

    vivek_gc = p.get("vivek_golden_cross")
    vivek_ea = p.get("vivek_ema_alignment") or "N/A"
    gc_str   = "Yes" if vivek_gc is True else ("No" if vivek_gc is False else "N/A")
    st.markdown(
        f'<div style="font-size:11px;color:#555;padding:4px 0">'
        f'VIVEK: Golden Cross = {gc_str} | EMA Alignment = {vivek_ea}'
        f' &nbsp;·&nbsp; <i>Context Only — not used in business score</i></div>',
        unsafe_allow_html=True,
    )


# ── Pillar score bar chart ────────────────────────────────────────────────────

def _render_pillar_scores(p: dict) -> None:
    _section_header("SIX PILLAR SCORES")

    colors = {
        "score_business_transformation": "#2196F3",
        "score_earnings_inflection":     "#4CAF50",
        "score_runway_proxy":            "#9C27B0",
        "score_valuation":               "#FF9800",
        "score_market_attention":        "#00BCD4",
        "score_risk":                    "#F44336",
    }

    for key, label in _PILLAR_LABELS.items():
        score   = p.get(key, 0)
        display = score
        note    = ""
        if key == "score_risk":
            display = 100 - score
            note = f"(Risk score {score} → inverted contribution {display})"
        if key == "score_valuation" and not p.get("valuation_data_available"):
            note = "P/E not available — neutral 50"
        _score_bar(f"{label} {note}", display, colors.get(key, "#555"))


# ── Watchlist helpers (Phase C) ──────────────────────────────────────────────

_THEME_DISPLAY: dict = {
    "Revenue Acceleration": "Revenue Growth",
    "Earnings Acceleration": "Earnings Growth",
    "Margin Expansion": "Margin Improvement",
    "Operating Leverage": "Operational Efficiency",
    "Turnaround": "Business Turnaround",
    "Debt Reduction": "Deleveraging",
    "ROCE Improvement": "Capital Efficiency",
    "Defence Indigenisation": "Defence",
    "Renewable Energy": "Solar / Renewable",
    "Power Transmission": "Power Infrastructure",
    "Government Capex Tailwind": "Govt Capex",
    "Semiconductor Expansion": "Semiconductor",
    "AI Infrastructure": "AI / Data Centre",
    "Data Center Expansion": "Data Centre",
    "Telecom Capex": "Telecom",
    "Network Infrastructure": "Network Infra",
}


def _theme_label(c: dict) -> str:
    primary = c.get("primary_theme") or ""
    label = _THEME_DISPLAY.get(primary, primary)
    if label:
        return label
    for sig in c.get("active_transformations", []):
        if sig.get("evidence_quality") == "SECTOR_CLASSIFIED" and sig.get("label"):
            return _THEME_DISPLAY.get(sig["label"], sig["label"])
    return c.get("sector", "General")


def _confidence_label(c: dict) -> tuple:
    cl    = c.get("radar_classification", "")
    score = c.get("multibagger_radar_score", 0)
    if cl == "EARLY_TRANSFORMATION" and score >= 60:
        return ("HIGH", "#4CAF50")
    if cl == "ACCELERATING" and score >= 55:
        return ("HIGH", "#4CAF50")
    if cl == "SCALING" and score >= 60:
        return ("MEDIUM-HIGH", "#8BC34A")
    if cl in ("EARLY_TRANSFORMATION", "ACCELERATING") and score >= 45:
        return ("MEDIUM", "#FF9800")
    if cl == "HIGH_RISK":
        return ("LOW", "#F44336")
    if cl == "INSUFFICIENT_DATA":
        return ("LOW", "#F44336")
    if score >= 55:
        return ("MEDIUM", "#FF9800")
    return ("LOW", "#F44336")


def _potential_stars(score: int) -> str:
    if score >= 75:
        return "⭐⭐⭐⭐⭐"
    if score >= 60:
        return "⭐⭐⭐⭐"
    if score >= 45:
        return "⭐⭐⭐"
    if score >= 30:
        return "⭐⭐"
    return "⭐"


def _short_risk(c: dict) -> str:
    risks = c.get("top_risks", [])
    if not risks:
        return "HIGH RISK" if c.get("score_risk", 0) > 70 else "UNKNOWN"
    raw = (risks[0] or "").lower()
    if any(k in raw for k in ("valuation", "p/e", "overvalued", "expensive")):
        return "HIGH VALUATION"
    if "debt" in raw:
        return "HIGH DEBT"
    if "margin" in raw and any(k in raw for k in ("compress", "pressure", "declin")):
        return "MARGIN PRESSURE"
    if "execution" in raw:
        return "EXECUTION"
    if "liquid" in raw:
        return "LOW LIQUIDITY"
    if "competit" in raw:
        return "COMPETITION"
    if any(k in raw for k in ("regulation", "policy", "government")):
        return "POLICY RISK"
    if any(k in raw for k in ("commodity", "raw material", "input cost")):
        return "INPUT COST"
    return (risks[0][:25]).upper()


# ── Radar Table view ─────────────────────────────────────────────────────────

_TIER_COLOR = {
    "HIGH_POTENTIAL_TRANSFORMATION": "#4CAF50",
    "MULTIBAGGER_WATCH": "#8BC34A",
    "RESEARCH_CANDIDATE": "#FF9800",
    "DATA_INCOMPLETE": "#777",
}


def _tier_order_key(c: dict) -> tuple:
    """Evidence-tier-first ordering (mirrors evidence_gate.order_rank).

    Structural-transformation evidence (tier) leads, then conviction score.
    Scale-constrained large/mega-caps are demoted one band. Display only —
    never changes the frozen Conviction V2 score.
    """
    rank = int(c.get("multibagger_tier_rank", 1) or 1)
    order = max(1, rank - 1) if c.get("scale_constrained") else rank
    score = int(c.get("multibagger_radar_score", 0) or 0)
    return (-order, -score)


def _tier_badge_html(c: dict) -> str:
    tier  = c.get("multibagger_tier", "RESEARCH_CANDIDATE")
    label = c.get("multibagger_tier_label", "Research Candidate")
    color = _TIER_COLOR.get(tier, "#777")
    ts    = c.get("transformation_count", 0)
    txt   = f"{label} · Active Signals {ts}"
    if c.get("scale_constrained"):
        txt += " · scale-constrained"
    return (f'<span style="background:{color}22;color:{color};border:1px solid {color}66;'
            f'padding:3px 10px;border-radius:12px;font-size:11px;font-weight:700;'
            f'margin-left:6px">{txt}</span>')


_ASYM_COLOR = {"HIGH": "#4CAF50", "MEDIUM": "#FFB300", "LOW": "#EF5350", "UNKNOWN": "#777"}


def _asym_badge_html(c: dict) -> str:
    asym  = c.get("scale_asymmetry", "UNKNOWN")
    color = _ASYM_COLOR.get(asym, "#777")
    return (f'<span style="background:{color}18;color:{color};border:1px solid {color}55;'
            f'padding:2px 9px;border-radius:12px;font-size:10.5px;font-weight:700;'
            f'margin-left:6px">Scale asym: {asym}</span>')


def _section_of(c: dict) -> str:
    """Bucket a candidate for display: REVIEW / SHORTLIST / WATCHLIST / DISCOVERY."""
    if c.get("data_incomplete"):
        return "REVIEW"
    return c.get("multibagger_section", "DISCOVERY")


def format_radar_telegram(rows, max_watch: int = 12) -> str:
    """Render the Multibagger Radar as a Telegram-ready HTML digest.

    Mirrors the dashboard's Radar Table: the same evidence-gate partition
    (shortlist / watchlist), the same tier-first ordering, and the same
    potential / confidence / risk labels — condensed to fit Telegram. Sent by
    ``automate.py radar`` so Telegram carries the identical research cohort the
    dashboard shows (fixes the "I see no change" blind spot on mobile).

    RESEARCH ONLY — never a buy recommendation.
    """
    import html as _h
    from datetime import datetime as _dt

    rows = rows or []
    usable     = [c for c in rows if isinstance(c, dict) and not c.get("_error")]
    incomplete = [c for c in usable if c.get("data_incomplete")]
    complete   = sorted([c for c in usable if not c.get("data_incomplete")],
                        key=_tier_order_key)
    shortlist  = [c for c in complete if _section_of(c) == "MULTIBAGGER_SHORTLIST"]
    watchlist  = [c for c in complete if _section_of(c) == "TRANSFORMATION_WATCHLIST"]

    label = _dt.now().strftime("%d %b %Y  %H:%M")
    out = [
        "\U0001F525 <b>NEXT MULTIBAGGER WATCHLIST</b>  \u2014  " + label,
        "Scanned {} \u00b7 Shortlist {} \u00b7 Watch {}".format(
            len(complete), len(shortlist), len(watchlist)),
        "<i>RESEARCH ONLY \u2014 NOT A BUY RECOMMENDATION</i>",
    ]

    medals = {1: "\U0001F947", 2: "\U0001F948", 3: "\U0001F949"}
    if shortlist:
        out.append("")
        out.append("<b>\U0001F525 MULTIBAGGER SHORTLIST</b>")
        for i, c in enumerate(shortlist, 1):
            sym   = _h.escape(str(c.get("symbol", "?")))
            sec   = _h.escape(str(c.get("sector") or "\u2014"))
            theme = _h.escape(str(c.get("primary_theme") or "\u2014"))
            score = int(c.get("multibagger_radar_score", 0) or 0)
            sig   = c.get("transformation_count", 0)
            asym  = c.get("scale_asymmetry", "UNKNOWN")
            conf  = _confidence_label(c)[0]
            stars = _potential_stars(score)
            risk  = _h.escape(_short_risk(c))
            tag   = medals.get(i, "{}.".format(i))
            out.append("{} <b>{}</b> \u00b7 {}".format(tag, sym, sec))
            out.append("    {}  conv {} \u00b7 {} \u00b7 {} signals \u00b7 asym {}".format(
                stars, score, conf, sig, asym))
            out.append("    Theme: {} \u00b7 Risk: {}".format(theme, risk))

    if watchlist:
        out.append("")
        out.append("<b>\U0001F4CB TRANSFORMATION WATCHLIST</b>")
        for c in watchlist[:max_watch]:
            sym   = _h.escape(str(c.get("symbol", "?")))
            score = int(c.get("multibagger_radar_score", 0) or 0)
            sig   = c.get("transformation_count", 0)
            asym  = c.get("scale_asymmetry", "UNKNOWN")
            cyc   = " \u00b7 Cyclical" if str(c.get("cyclicality", "")).upper() == "CYCLICAL" else ""
            out.append("\u2022 <b>{}</b> \u2014 {} signals \u00b7 asym {} \u00b7 conv {}{}".format(
                sym, sig, asym, score, cyc))
        if len(watchlist) > max_watch:
            out.append("  \u2026and {} more on the dashboard".format(len(watchlist) - max_watch))

    if incomplete:
        syms = ", ".join(_h.escape(str(c.get("symbol", "?"))) for c in incomplete[:12])
        out.append("")
        out.append("\u26a0 Data incomplete ({}): {}".format(len(incomplete), syms))

    if not shortlist and not watchlist:
        out.append("")
        out.append("No qualifying transformation candidates in this run.")

    return "\n".join(out)


def _render_shortlist_card(c: dict, rank: int, medals: dict) -> None:
    """Rich hero card for a qualified Multibagger-shortlist candidate."""
    cl_color               = _CLASSIFICATION_COLOR.get(c.get("radar_classification"), "#555")
    medal                  = medals.get(rank, str(rank))
    theme                  = _theme_label(c)
    conf_label, conf_color = _confidence_label(c)
    stars                  = _potential_stars(c.get("multibagger_radar_score", 0))
    risk_lbl               = _short_risk(c)
    thesis                 = (c.get("why_on_radar", "") or "Research pending.")[:220]

    st.markdown(
        f'<div style="background:rgba(255,255,255,0.025);'
        f'border:1px solid rgba(255,255,255,0.07);border-left:4px solid {cl_color};'
        f'border-radius:8px;padding:14px 18px;margin-bottom:10px">'

        f'<div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap">'
        f'<span style="font-size:26px;line-height:1">{medal}</span>'
        f'<span style="font-size:17px;font-weight:700;color:var(--text-color,#eee)">'
        f'{c.get("company_name","")}</span>'
        f'<span style="font-size:11px;color:#555">'
        f'{c.get("symbol","")} &nbsp;·&nbsp; {c.get("sector","")}</span>'
        f'</div>'

        f'<div style="margin-top:7px">'
        f'<span style="background:{cl_color}22;color:{cl_color};'
        f'border:1px solid {cl_color}55;'
        f'padding:3px 10px;border-radius:12px;font-size:11px;font-weight:600">'
        f'{theme}</span>'
        f'{_tier_badge_html(c)}'
        f'{_asym_badge_html(c)}'
        f'</div>'

        f'<div style="font-size:12px;color:#888;font-style:italic;'
        f'margin-top:9px;line-height:1.55;'
        f'border-left:2px solid rgba(255,255,255,0.1);padding-left:10px">'
        f'&ldquo;{thesis}&rdquo;</div>'

        f'<div style="display:flex;gap:18px;flex-wrap:wrap;margin-top:10px;'
        f'font-size:11px;color:#555">'
        f'<div><span style="color:#666;letter-spacing:0.3px">Potential&nbsp;</span>'
        f'<span style="color:#FFD700;letter-spacing:1px">{stars}</span></div>'
        f'<div><span style="color:#666;letter-spacing:0.3px">Confidence&nbsp;</span>'
        f'<span style="color:{conf_color};font-weight:700">{conf_label}</span></div>'
        f'<div><span style="color:#666;letter-spacing:0.3px">Key Risk&nbsp;</span>'
        f'<span style="color:#F44336;font-weight:600">{risk_lbl}</span></div>'
        f'</div>'

        f'</div>',
        unsafe_allow_html=True,
    )


def _compact_row_html(c: dict) -> str:
    """One dense row for Watchlist / Discovery candidates."""
    ts    = c.get("transformation_count", 0)
    cyc   = c.get("cyclicality", "UNKNOWN")
    asym  = c.get("scale_asymmetry", "UNKNOWN")
    score = int(c.get("multibagger_radar_score", 0) or 0)
    acolor = _ASYM_COLOR.get(asym, "#777")
    thesis = (c.get("why_on_radar", "") or "")[:150]
    cyc_txt = f" · {cyc.title()}" if cyc and cyc != "UNKNOWN" else ""
    return (
        f'<div style="padding:8px 0;border-bottom:1px solid rgba(255,255,255,0.05)">'
        f'<span style="font-size:12.5px;font-weight:700;color:var(--text-color,#ddd)">'
        f'{c.get("symbol","")}</span>'
        f'<span style="font-size:11px;color:#666;margin-left:8px">{c.get("sector","")}</span>'
        f'<span style="float:right;font-size:11px;color:#888">'
        f'Active Signals {ts}{cyc_txt} · '
        f'<span style="color:{acolor}">asym {asym}</span> · '
        f'conv {score}</span>'
        + (f'<div style="font-size:11px;color:#777;font-style:italic;margin-top:3px;'
           f'line-height:1.5">{thesis}</div>' if thesis else '')
        + '</div>'
    )


def _render_compact_section(rows: list, *, title: str, color: str, note: str) -> None:
    if not rows:
        return
    body = "".join(_compact_row_html(c) for c in rows)
    st.markdown(
        f'<div style="background:rgba(255,255,255,0.02);'
        f'border:1px solid {color}22;border-left:3px solid {color};border-radius:8px;'
        f'padding:14px 18px;margin-top:14px">'
        f'<div style="font-size:12px;font-weight:700;letter-spacing:0.6px;'
        f'color:{color};margin-bottom:4px">{title} ({len(rows)})</div>'
        f'<div style="font-size:10.5px;color:#666;margin-bottom:10px">{note}</div>'
        f'{body}'
        f'</div>',
        unsafe_allow_html=True,
    )


def _render_radar_table(candidates: list) -> None:
    if not candidates:
        st.info("No candidates loaded. Run a scan or check data availability.")
        return

    top_n_opt = st.selectbox("Discovery rows", ["Top 5", "Top 10", "Top 20", "All"], index=1, key="radar_top_n")
    top_n = {"Top 5": 5, "Top 10": 10, "Top 20": 20}.get(top_n_opt, 9999) if top_n_opt else 10

    usable     = [c for c in candidates if not c.get("_error")]
    incomplete = [c for c in usable if c.get("data_incomplete")]
    complete   = sorted([c for c in usable if not c.get("data_incomplete")], key=_tier_order_key)

    # Qualification-then-ranking: partition by the transformation-evidence gate.
    shortlist  = [c for c in complete if _section_of(c) == "MULTIBAGGER_SHORTLIST"]
    watchlist  = [c for c in complete if _section_of(c) == "TRANSFORMATION_WATCHLIST"]
    discovery  = [c for c in complete if _section_of(c) == "DISCOVERY"]

    if not complete and not incomplete:
        st.info("No candidates match the current filters.")
        return

    st.markdown(
        '<div style="font-size:11px;color:#666;margin-bottom:14px;letter-spacing:0.3px">'
        'Research candidates — not guaranteed multibaggers. &nbsp;'
        '<b style="color:#888">RESEARCH ONLY — NOT A TRADING SIGNAL</b>'
        '</div>',
        unsafe_allow_html=True,
    )

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}

    # ── 🔥 MULTIBAGGER SHORTLIST (TS 4-5 with structural evidence) ────────────
    st.markdown(
        '<div style="font-size:14px;font-weight:800;letter-spacing:0.5px;color:#4CAF50;'
        'margin:6px 0 4px">🔥 MULTIBAGGER SHORTLIST</div>'
        '<div style="font-size:10.5px;color:#666;margin-bottom:10px">'
        'Passed the transformation-evidence gate (4+ active signals, structural). '
        'Ranked by Conviction V2 — scale asymmetry shown as context.</div>',
        unsafe_allow_html=True,
    )
    if shortlist:
        for rank, c in enumerate(shortlist, 1):
            _render_shortlist_card(c, rank, medals)
    else:
        st.markdown(
            '<div style="background:rgba(119,119,119,0.06);border:1px dashed #555;'
            'border-radius:8px;padding:16px 18px;margin-bottom:10px;font-size:12px;'
            'color:#999">No strong multibagger candidates today. No stock currently '
            'clears the transformation-evidence gate — preferable to labelling ordinary '
            'quality companies as multibaggers.</div>',
            unsafe_allow_html=True,
        )

    # ── WHY THESE STOCKS? (shortlist only) ───────────────────────────────────
    if shortlist:
        rows_html = ""
        for rank, c in enumerate(shortlist, 1):
            medal      = medals.get(rank, str(rank))
            symbol     = c.get("symbol", "")
            signals    = c.get("active_transformations", [])
            fin_labels = [
                s.get("label", "") for s in signals
                if s.get("evidence_quality") == "DERIVED" and s.get("direction") == "POSITIVE"
            ][:2]
            sec_labels = [
                _THEME_DISPLAY.get(s.get("label", ""), s.get("label", "")) for s in signals
                if s.get("evidence_quality") == "SECTOR_CLASSIFIED"
            ][:1]
            reason = " &nbsp;·&nbsp; ".join(fin_labels + sec_labels) or "See deep dive"
            rows_html += (
                f'<div style="padding:5px 0;border-bottom:1px solid rgba(255,255,255,0.04)">'
                f'<span style="font-size:13px">{medal}</span>'
                f'<span style="font-size:12px;font-weight:600;color:var(--text-color,#ddd);'
                f'margin:0 8px">{symbol}</span>'
                f'<span style="font-size:11px;color:#666">{reason}</span>'
                f'</div>'
            )
        st.markdown(
            f'<div style="background:rgba(255,255,255,0.02);'
            f'border:1px solid rgba(255,255,255,0.06);border-radius:8px;'
            f'padding:14px 18px;margin-top:14px">'
            f'<div style="font-size:11px;font-weight:700;letter-spacing:1px;'
            f'color:#555;margin-bottom:10px">WHY THESE STOCKS?</div>'
            f'{rows_html}'
            f'</div>',
            unsafe_allow_html=True,
        )

    # ── 📋 TRANSFORMATION WATCHLIST (TS 2-3, or a cyclical high-TS spike) ─────
    _render_compact_section(
        watchlist,
        title="📋 TRANSFORMATION WATCHLIST",
        color="#8BC34A",
        note="Early / partial structural evidence (few active signals), or a high-signal spike that "
             "looks cyclical rather than structural. Not yet shortlist-eligible.",
    )

    # ── 🔎 DISCOVERY CANDIDATES (TS 0-1 — quant-interesting only) ─────────────
    _render_compact_section(
        discovery[:top_n],
        title="🔎 DISCOVERY CANDIDATES",
        color="#FF9800",
        note="Quantitatively interesting (growth / value / quality) but no transformation "
             "evidence yet. A high Conviction score alone does not make a multibagger.",
    )

    # ── DATA INCOMPLETE / REVIEW ─────────────────────────────────────────────
    # Incomplete profiles are shown but NOT ranked as peers (a candidate must be
    # complete enough to rank; otherwise it is flagged for review).
    if incomplete:
        inc_rows = ""
        for c in incomplete:
            note = c.get("evidence_gate_note", "") or "Incomplete profile — review before ranking."
            inc_rows += (
                f'<div style="padding:6px 0;border-bottom:1px solid rgba(255,255,255,0.04)">'
                f'<span style="font-size:12px;font-weight:700;color:#ddd;margin-right:8px">'
                f'{c.get("symbol","")}</span>'
                f'<span style="font-size:11px;color:#888">{c.get("company_name","")}</span>'
                f'<div style="font-size:11px;color:#777;margin-top:2px">{note}</div>'
                f'</div>'
            )
        st.markdown(
            f'<div style="background:rgba(119,119,119,0.06);'
            f'border:1px solid rgba(119,119,119,0.25);border-radius:8px;'
            f'padding:14px 18px;margin-top:14px">'
            f'<div style="font-size:11px;font-weight:700;letter-spacing:1px;'
            f'color:#999;margin-bottom:10px">⚠ DATA INCOMPLETE / REVIEW '
            f'({len(incomplete)}) — not ranked in the shortlist</div>'
            f'{inc_rows}'
            f'</div>',
            unsafe_allow_html=True,
        )


def _render_company_deep_dive(candidates: list) -> None:
    symbols = [c.get("symbol", "") for c in candidates if not c.get("_error")]
    if not symbols:
        st.info("No candidates loaded. Use the Radar Table tab to run a scan first.")
        return

    manual = st.text_input(
        "Type any NSE symbol for deep dive:", key="radar_manual_symbol",
        placeholder="e.g. TATAPOWER",
    ).strip().upper()
    if manual:
        symbols = [manual] + [s for s in symbols if s != manual]

    selected = st.selectbox("Select company", symbols, key="radar_deep_dive_symbol")
    if not selected:
        return

    with st.spinner(f"Loading deep-dive for {selected}…"):
        p = _load_company_profile(selected)

    if not p:
        st.error(f"Could not load profile for {selected}. Data may be unavailable.")
        return

    cl       = p.get("radar_classification", "INSUFFICIENT_DATA")
    cl_color = _CLASSIFICATION_COLOR.get(cl, "#555")
    cl_icon  = _CLASSIFICATION_ICON.get(cl, cl)
    radar_score = p.get("multibagger_radar_score", 0)

    # ── Polished header card ──────────────────────────────────────────────
    mcap_val = p.get("market_cap_cr")
    mcap_str = "₹{:.0f}Cr".format(mcap_val) if mcap_val is not None else "N/A"

    st.markdown(
        f'<div style="background:rgba(255,255,255,0.025);'
        f'border:1px solid rgba(255,255,255,0.08);border-left:5px solid {cl_color};'
        f'border-radius:8px;padding:16px 20px;margin-bottom:12px">'
        f'<div style="display:flex;align-items:center;gap:20px">'

        # Score block
        f'<div style="text-align:center;min-width:72px">'
        f'<div style="font-size:46px;font-weight:900;color:{cl_color};line-height:1">'
        f'{radar_score}</div>'
        f'<div style="font-size:8px;letter-spacing:2px;color:#555;font-weight:600">'
        f'RADAR</div>'
        f'</div>'

        # Company info
        f'<div style="flex:1">'
        f'<div style="font-size:19px;font-weight:700;color:var(--text-color,#eee);'
        f'line-height:1.2">'
        f'{p.get("symbol","")} &nbsp;—&nbsp; {p.get("company_name","")}</div>'
        f'<div style="font-size:12px;color:#555;margin-top:4px">'
        f'{p.get("sector","")} · {mcap_str}</div>'
        f'<div style="margin-top:8px">'
        f'<span style="background:{cl_color};color:#fff;padding:4px 12px;'
        f'border-radius:12px;font-size:11px;font-weight:700;letter-spacing:0.5px">'
        f'{cl_icon}</span>'
        f'</div>'
        f'</div>'

        f'</div></div>',
        unsafe_allow_html=True,
    )

    # Data completeness indicator
    dc = p.get("data_completeness_pct", 0)
    dc_color = "#F44336" if dc < 40 else ("#FF9800" if dc < 70 else "#4CAF50")
    st.markdown(
        f'<div style="font-size:11px;color:{dc_color};margin-bottom:6px">'
        f'Data completeness: {dc}% &nbsp;·&nbsp; Updated: {p.get("data_timestamp","—")}'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Why on radar
    why = p.get("why_on_radar", "")
    if why:
        st.markdown(
            f'<div style="background:rgba(33,150,243,0.08);'
            f'border-left:3px solid #2196F3;padding:10px 14px;'
            f'border-radius:4px;font-size:13px;color:#ccc;margin:10px 0">{why}</div>',
            unsafe_allow_html=True,
        )

    # Three sections
    _render_what_is_changing(p)
    _render_business_quality(p)
    _render_market_confirmation(p)

    st.divider()
    _render_pillar_scores(p)

    # Top risks
    risks = p.get("top_risks", [])
    if risks:
        _section_header("TOP RISKS")
        for risk in risks:
            st.markdown(
                f'<div style="border-left:3px solid #F44336;padding:4px 10px;'
                f'margin-bottom:4px;font-size:12px;color:#aaa">{risk}</div>',
                unsafe_allow_html=True,
            )

    # What must happen
    wm = p.get("what_must_happen", [])
    if wm:
        _section_header("WHAT MUST HAPPEN NEXT")
        for milestone in wm:
            st.markdown(
                f'<div style="border-left:3px solid #4CAF50;padding:4px 10px;'
                f'margin-bottom:4px;font-size:12px;color:#aaa">{milestone}</div>',
                unsafe_allow_html=True,
            )

    # Data gaps
    gaps = p.get("data_gaps", [])
    if gaps:
        with st.expander(f"Data Gaps ({len(gaps)} fields unavailable) — {dc}% completeness"):
            for gap in gaps:
                st.markdown(f"- {gap}")
            st.markdown(
                "*Missing data is never substituted with estimates. "
                "Scores are scaled to available data only.*"
            )


# ── Themes view ───────────────────────────────────────────────────────────────

_THEME_DESCRIPTIONS = {
    "POWER_TRANSMISSION": (
        "India's power grid upgrade + renewable capacity additions are driving sustained "
        "demand for transformers, cables, switchgear, and transmission equipment. "
        "Sector: Power-Renewables, Cables-Wires."
    ),
    "RENEWABLE_ENERGY": (
        "Government targets of 500 GW renewable capacity by 2030 create multi-year tailwind "
        "for solar, wind, and hybrid energy players. "
        "Sector: Power-Renewables."
    ),
    "DEFENCE_INDIGENISATION": (
        "Defence indigenisation mandates (iDEX, DPP, DRDO programs) create order book "
        "visibility for domestic defence manufacturers. "
        "Sector: Defence."
    ),
    "GOVERNMENT_CAPEX_TAILWIND": (
        "Central and state government infrastructure capex (roads, railways, water, smart cities) "
        "creates multi-year demand for capital goods, EPC, and materials. "
        "Sectors: Capital-Goods, Railways, Cables-Wires, Infrastructure."
    ),
    "SEMICONDUCTOR_EXPANSION": (
        "India semiconductor policy (₹76,000Cr PLI) aims to build a domestic chip ecosystem. "
        "Relevant for ATMP, packaging, EMS, and supporting infrastructure. "
        "Sector: Semiconductor."
    ),
    "AI_INFRASTRUCTURE": (
        "Global AI infrastructure buildout is driving demand for servers, cooling, power, "
        "and networking components. Sector: IT, Semiconductor."
    ),
    "DATA_CENTER_EXPANSION": (
        "India's data centre capacity is expanding rapidly with hyperscaler and colocation "
        "investments. Relevant for power, cooling, and networking suppliers. Sector: IT."
    ),
    "TELECOM_CAPEX": (
        "5G rollout and Jio/Airtel capex cycles drive demand for tower equipment, "
        "fibre, and active network components. Sectors: Telecom, Telecom-Infra."
    ),
    "NETWORK_INFRASTRUCTURE": (
        "Optical fibre network buildout (BharatNet, enterprise connectivity) creates "
        "sustained demand for OFC, connectors, and passive networking. Sectors: Telecom-Infra."
    ),
}


def _render_themes_view(candidates: list) -> None:
    st.markdown("**Structural Themes in the Current Universe**")
    st.markdown(
        '*Sector themes are classified from `config.SECTOR_MAP` — they describe industry '
        'positioning, not measured financial outcomes. Business transformation score uses '
        'financial data only.*'
    )

    # Count companies per theme
    theme_counts: dict = {}
    for c in candidates:
        for sig in c.get("active_transformations", []):
            if sig.get("evidence_quality") == "SECTOR_CLASSIFIED":
                t = sig.get("type", "")
                theme_counts[t] = theme_counts.get(t, 0) + 1

    for theme_type, description in _THEME_DESCRIPTIONS.items():
        count = theme_counts.get(theme_type, 0)
        if count == 0:
            continue

        companies = [
            c.get("symbol", "")
            for c in candidates
            if any(
                s.get("type") == theme_type and s.get("evidence_quality") == "SECTOR_CLASSIFIED"
                for s in c.get("active_transformations", [])
            )
        ]

        with st.expander(f"{theme_type.replace('_', ' ')} — {count} companies"):
            st.markdown(description)
            st.markdown(f"**Companies in this theme:** {', '.join(companies)}")
            st.markdown("*Note: Sector theme signals are SECTOR_CLASSIFIED — context only.*")


# ── Case Studies (static) ─────────────────────────────────────────────────────

def _render_case_studies() -> None:
    st.markdown(
        "**How to Read a Multibagger Radar Company**\n\n"
        "These examples illustrate the three-section framework using generic patterns. "
        "They are not recommendations.\n\n"
        "---\n\n"
        "**Pattern 1: Revenue Acceleration + Sector Theme**\n"
        "- **WHAT IS CHANGING?** — Revenue grew 28% YoY (DERIVED), EBITDA margin expanded 3pp (DERIVED), "
        "Defence Indigenisation (SECTOR_CLASSIFIED)\n"
        "- **BUSINESS QUALITY** — ROE 18%, D/E 0.3, FCF positive\n"
        "- **MARKET CONFIRMATION** — OUR 72, RSI 58, Vol ratio 2.1x, above 200DMA\n"
        "- **WHAT TO WATCH** — Order book confirmation (currently DATA_UNAVAILABLE), "
        "sustained margin in next quarter\n\n"
        "---\n\n"
        "**Pattern 2: Turnaround (PAT Negative → Positive)**\n"
        "- **WHAT IS CHANGING?** — PAT moved from −₹25Cr to +₹18Cr (DERIVED = HIGH confidence)\n"
        "- **BUSINESS QUALITY** — D/E falling but still 1.8x, FCF marginal\n"
        "- **MARKET CONFIRMATION** — OUR 45, still below 200DMA\n"
        "- **WHAT TO WATCH** — D/E reduction, FCF turning positive, 3 consecutive profitable quarters\n\n"
        "---\n\n"
        "**Pattern 3: Sector Theme Only (No Financial Confirmation Yet)**\n"
        "- **WHAT IS CHANGING?** — Renewable Energy Sector (SECTOR_CLASSIFIED), "
        "no financial transformation detected\n"
        "- Classification: WATCH (not EARLY_TRANSFORMATION — business score too low)\n"
        "- **WHAT TO WATCH** — Revenue acceleration threshold not yet met; "
        "needs financial confirmation before upgrading\n"
    )


# ══════════════════════════════════════════════════════════════════════════════
# LIVE VALIDATION / OUTCOME-TRACKING VIEW  (DISPLAY ONLY)
#
# This block only READS the isolated telemetry store (outcome_store /
# outcome_report). It never writes, never scores, and never alters Conviction V2,
# the Discovery Funnel, the Outcome Engine, or Kronos. It shows what the engines
# already produced — it never displays a multibagger-likelihood score or an
# invented/forecast return figure, and adds no broker/execution actions.
# ══════════════════════════════════════════════════════════════════════════════

_TS_QUESTION_LABELS = {
    "new_growth_engine":              "New growth engine",
    "expansion":                      "Capacity / order-book / customer expansion",
    "structurally_larger_opportunity": "Structurally larger opportunity",
    "durable_vs_cyclical":            "Durable (not merely cyclical)",
    "path_to_larger_earnings":        "Credible path to larger earnings",
}
_ANSWER_COLOR = {"YES": "#4CAF50", "NO": "#F44336", "UNKNOWN": "#9E9E9E"}

_SHORTLIST_N = 7        # "Top 5–7" focused shortlist
_FIRST_HORIZON_DAYS = 30


def _first_maturity_date(snapshot_date: str, horizon_days: int = _FIRST_HORIZON_DAYS) -> Optional[str]:
    """Snapshot date + horizon → ISO date (pure). Returns None if unparseable."""
    from datetime import datetime, timedelta
    try:
        d = datetime.strptime(snapshot_date, "%Y-%m-%d").date()
        return (d + timedelta(days=horizon_days)).isoformat()
    except Exception:
        return None


def _load_research_profile(snap: dict) -> dict:
    import json
    raw = snap.get("research_profile_json")
    if not raw:
        return {}
    try:
        return json.loads(raw) if isinstance(raw, str) else dict(raw)
    except Exception:
        return {}


def _load_meta(snap: dict) -> dict:
    import json
    raw = snap.get("meta_json")
    if not raw:
        return {}
    try:
        return json.loads(raw) if isinstance(raw, str) else dict(raw)
    except Exception:
        return {}


def _ts_grounded_count(snap: dict, rp: dict) -> int:
    """YES-count telemetry (0–5). Reads the frozen ts_score verbatim; falls back
    to counting YES answers. Never computes a strategy score."""
    if snap.get("ts_score") is not None:
        try:
            return int(round(float(snap["ts_score"])))
        except Exception:
            pass
    return sum(1 for a in rp.get("ts_answers", []) if str(a.get("answer", "")).upper() == "YES")


def _thesis_line(theme: str, ts_grounded: int, ts_unknown: Optional[int]) -> str:
    """One-line, telemetry-derived thesis label. No forward return / likelihood."""
    theme = theme or "Transformation candidate"
    if ts_grounded and ts_grounded >= 1:
        return f"{theme} — {ts_grounded}/5 transformation signals grounded in company disclosures."
    unk = ts_unknown if ts_unknown is not None else 5
    return f"{theme} — no disclosure-grounded transformation signal yet ({unk}/5 UNKNOWN)."


def _main_risk_line(ts_grounded: int, ts_unknown: Optional[int], rp: dict) -> str:
    """Main risk, derived from frozen research telemetry only."""
    u = ts_unknown if ts_unknown is not None else max(0, 5 - (ts_grounded or 0))
    if u >= 4:
        return "Transformation thesis largely unverified — 4–5/5 questions UNKNOWN."
    if (ts_grounded or 0) >= 5:
        return "Thesis fully evidence-backed; forward delivery still unproven (execution / valuation risk)."
    if rp.get("needs_human_review"):
        return "Flagged for human review — mixed evidence across the 5 questions."
    return f"Partial evidence — {u}/5 transformation questions still UNKNOWN."


def _ts_evidence_rows(snap: dict) -> List[dict]:
    """TS1–TS5 rows for one snapshot: answer + short evidence + source/page."""
    rp = _load_research_profile(snap)
    rows: List[dict] = []
    for i, a in enumerate(rp.get("ts_answers", []), 1):
        qid = a.get("question_id", "")
        rows.append({
            "id": f"TS{i}",
            "question_id": qid,
            "label": _TS_QUESTION_LABELS.get(qid, a.get("question", qid)),
            "answer": str(a.get("answer", "UNKNOWN")).upper(),
            "evidence": (a.get("evidence", "") or "").strip()[:260],
            "source": (a.get("source", "") or "").strip(),
            "source_page": (a.get("source_page", "") or "").strip(),
        })
    return rows


def _shortlist_row(snap: dict) -> dict:
    rp = _load_research_profile(snap)
    meta = _load_meta(snap)
    ts_grounded = _ts_grounded_count(snap, rp)
    ts_unknown = snap.get("ts_unknown_count")
    theme = meta.get("primary_theme") or "—"
    return {
        "rank": snap.get("rank"),
        "symbol": snap.get("symbol"),
        "sector": snap.get("sector") or "—",
        "theme": theme,
        "conviction": snap.get("conviction_score"),
        "ts_grounded": ts_grounded,
        "ts_total": 5,
        "ts_unknown": ts_unknown,
        "kronos_state": snap.get("kronos_state") or "unavailable",
        "thesis": _thesis_line(theme, ts_grounded, ts_unknown),
        "main_risk": _main_risk_line(ts_grounded, ts_unknown, rp),
        "needs_review": bool(rp.get("needs_human_review")),
    }


def _build_outcome_overview(db_path: Optional[str] = None) -> dict:
    """Pure read-only assembly of the live-validation view from the telemetry
    store. Returns a plain (cache-serialisable) dict. Never writes / never scores."""
    from collections import Counter
    import outcome_store as store

    db_path = db_path or store.DEFAULT_DB
    tops = store.get_snapshots(db_path, cohort="radar_top10")
    if not tops:
        return {"available": False}

    snapshot_date = max(s["snapshot_date"] for s in tops)
    tops = [s for s in tops if s["snapshot_date"] == snapshot_date]
    tops_sorted = sorted(tops, key=lambda s: (s.get("rank") or 99, s.get("symbol") or ""))
    control = store.get_snapshots(db_path, cohort="control", snapshot_date=snapshot_date)

    shortlist = [_shortlist_row(s) for s in tops_sorted[:_SHORTLIST_N]]
    research = {s["symbol"]: _ts_evidence_rows(s) for s in tops_sorted}

    outcomes = store.get_outcomes(db_path)
    by_status = dict(Counter(o["status"] for o in outcomes))
    horizons = sorted({o["horizon_days"] for o in outcomes})
    matured = sum(v for k, v in by_status.items() if k in ("complete", "partial"))
    pending = by_status.get("pending", 0)

    kronos_states = dict(Counter((s.get("kronos_state") or "unavailable") for s in tops_sorted))
    any_kronos = any(k not in ("unavailable", None) for k in kronos_states)

    from datetime import datetime, date as _date
    try:
        age_days = (_date.today() - datetime.strptime(snapshot_date, "%Y-%m-%d").date()).days
    except Exception:
        age_days = None
    freshness = "unknown" if age_days is None else ("fresh" if age_days <= 7 else "stale")

    grounded = sum(1 for s in tops_sorted if _ts_grounded_count(s, _load_research_profile(s)) >= 1)

    return {
        "available": True,
        "snapshot_date": snapshot_date,
        "shortlist": shortlist,
        "research": research,
        "cohort_symbols": [s["symbol"] for s in tops_sorted],
        "validation": {
            "discovery_funnel": "PIT-tested — weak standalone edge (manageability filter)",
            "conviction_v2": "Partially PIT-validated — frozen (not tuned to history)",
            "outcome_engine": "LIVE",
            "first_maturity_horizon": _FIRST_HORIZON_DAYS,
            "first_maturity_date": _first_maturity_date(snapshot_date, _FIRST_HORIZON_DAYS),
        },
        "cohort": {
            "top10": len(tops_sorted),
            "control": len(control),
            "outcomes_total": len(outcomes),
            "pending": pending,
            "matured": matured,
            "by_status": by_status,
            "horizons": horizons,
        },
        "kronos": {
            "status": "PROMISING / RESEARCH ONLY",
            "affects_conviction": False,
            "states": kronos_states,
            "any_confirmation": any_kronos,
            "confirmations": {"5D": None, "10D": None, "20D": None},
            "note": ("Recorded as metadata only — never used in Conviction V2 or any "
                     "score. Best treated as a short-horizon (~5–20D) confirmation "
                     "signal, not a multibagger predictor."),
        },
        "data_quality": {
            "snapshot_age_days": age_days,
            "freshness": freshness,
            "n": len(tops_sorted),
            "priced": sum(1 for s in tops_sorted if s.get("entry_price")),
            "with_research": sum(1 for s in tops_sorted if s.get("research_profile_json")),
            "grounded": grounded,
            "control_n": len(control),
            "control_priced": sum(1 for s in control if s.get("entry_price")),
        },
    }


@st.cache_data(ttl=900, show_spinner=False)
def _load_outcome_overview(_dummy: int = 0) -> dict:
    """Cached wrapper around the read-only overview builder."""
    try:
        return _build_outcome_overview()
    except Exception as exc:
        return {"available": False, "_error": str(exc)}


# ── Live-validation renderers ────────────────────────────────────────────────

def _render_todays_shortlist(overview: dict) -> None:
    _section_header("TODAY'S MULTIBAGGER RESEARCH SHORTLIST", "🔥")
    shortlist = overview.get("shortlist", [])
    if not shortlist:
        st.info("No shortlist recorded yet. Take a live snapshot to freeze today's cohort.")
        return
    st.markdown(
        f'<div style="font-size:11px;color:#666;margin-bottom:10px">'
        f'Top {len(shortlist)} of the frozen Radar Top-10 for '
        f'<b>{overview.get("snapshot_date","—")}</b>. Conviction V2 &amp; TS are read '
        f'verbatim from the telemetry store — <b style="color:#888">no likelihood '
        f'score or projected return is shown</b>.</div>',
        unsafe_allow_html=True,
    )
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    for row in shortlist:
        rank = row.get("rank") or 0
        medal = medals.get(rank, str(rank))
        conv = row.get("conviction")
        conv_txt = f"{conv:.0f}" if isinstance(conv, (int, float)) else "—"
        tsg, tst = row.get("ts_grounded", 0), row.get("ts_total", 5)
        review_badge = _badge("HUMAN REVIEW", "#FF9800") if row.get("needs_review") else ""
        st.markdown(
            f'<div style="background:rgba(255,255,255,0.025);'
            f'border:1px solid rgba(255,255,255,0.07);border-left:4px solid #2196F3;'
            f'border-radius:8px;padding:13px 18px;margin-bottom:9px">'

            f'<div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap">'
            f'<span style="font-size:22px;line-height:1">{medal}</span>'
            f'<span style="font-size:16px;font-weight:700;color:var(--text-color,#eee)">'
            f'{row.get("symbol","")}</span>'
            f'<span style="font-size:11px;color:#555">{row.get("sector","")}</span>'
            f'<span style="flex:1"></span>'
            f'<span style="font-size:11px;color:#666">Conviction V2</span>'
            f'<span style="font-size:18px;font-weight:800;color:#2196F3">{conv_txt}</span>'
            f'<span style="font-size:11px;color:#666;margin-left:6px">TS</span>'
            f'<span style="font-size:14px;font-weight:700;color:#4CAF50">{tsg}/{tst}</span>'
            f'</div>'

            f'<div style="margin-top:7px">'
            f'<span style="background:#2196F322;color:#2196F3;border:1px solid #2196F355;'
            f'padding:3px 10px;border-radius:12px;font-size:11px;font-weight:600">'
            f'{row.get("theme","—")}</span> {review_badge}'
            f'</div>'

            f'<div style="font-size:12px;color:#999;font-style:italic;margin-top:9px;'
            f'line-height:1.5;border-left:2px solid rgba(255,255,255,0.1);padding-left:10px">'
            f'{row.get("thesis","")}</div>'

            f'<div style="font-size:11px;color:#555;margin-top:8px">'
            f'<span style="color:#666">Main risk&nbsp;</span>'
            f'<span style="color:#F44336;font-weight:600">{row.get("main_risk","")}</span>'
            f'</div>'

            f'</div>',
            unsafe_allow_html=True,
        )


def _render_research_evidence(overview: dict) -> None:
    _section_header("RESEARCH EVIDENCE — TRANSFORMATION SIGNALS (TS1–TS5)", "🧪")
    research = overview.get("research", {})
    if not research:
        st.info("No frozen ResearchProfile attached to the cohort yet.")
        return
    st.markdown(
        '<div style="font-size:11px;color:#666;margin-bottom:8px">'
        'Answers, evidence and source/page are the frozen ResearchProfile captured on '
        'the recommendation date. UNKNOWN is shown honestly — the system reports absence '
        'of evidence rather than inventing an answer.</div>',
        unsafe_allow_html=True,
    )
    for symbol in overview.get("cohort_symbols", list(research.keys())):
        rows = research.get(symbol, [])
        if not rows:
            continue
        yes_n = sum(1 for r in rows if r["answer"] == "YES")
        with st.expander(f"{symbol}  —  {yes_n}/5 grounded", expanded=False):
            for r in rows:
                color = _ANSWER_COLOR.get(r["answer"], "#9E9E9E")
                src = r.get("source", "")
                page = r.get("source_page", "")
                src_html = ""
                if src:
                    pg = f" · p.{page}" if page else ""
                    src_html = (f'<div style="font-size:10px;color:#557;margin-top:3px">'
                                f'Source: {src}{pg}</div>')
                ev = r.get("evidence", "")
                ev_html = (f'<div style="font-size:11px;color:#999;margin-top:3px;'
                           f'line-height:1.5">{ev}</div>') if ev else ""
                st.markdown(
                    f'<div style="border-left:3px solid {color};padding:5px 0 5px 10px;'
                    f'margin-bottom:7px">'
                    f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">'
                    f'{_badge(r["answer"], color)}'
                    f'<span style="font-size:12px;font-weight:600;color:#ddd">'
                    f'{r["id"]} · {r["label"]}</span>'
                    f'</div>{ev_html}{src_html}</div>',
                    unsafe_allow_html=True,
                )


def _render_validation_status(overview: dict) -> None:
    _section_header("VALIDATION STATUS", "📊")
    v = overview.get("validation", {})
    rows = [
        ("Discovery Funnel", v.get("discovery_funnel", "—"), "#FF9800"),
        ("Conviction V2", v.get("conviction_v2", "—"), "#2196F3"),
        ("Outcome Engine", v.get("outcome_engine", "—"), "#4CAF50"),
        (f"First {v.get('first_maturity_horizon', 30)}D maturity",
         v.get("first_maturity_date") or "pending", "#9C27B0"),
    ]
    html = '<div style="display:flex;flex-direction:column;gap:6px">'
    for label, value, color in rows:
        html += (
            f'<div style="display:flex;gap:10px;align-items:center;'
            f'border:1px solid rgba(255,255,255,0.06);border-left:3px solid {color};'
            f'border-radius:6px;padding:8px 12px;background:rgba(255,255,255,0.02)">'
            f'<span style="font-size:11px;color:#888;min-width:150px;font-weight:600">{label}</span>'
            f'<span style="font-size:12px;color:#ccc">{value}</span></div>'
        )
    html += '</div>'
    st.markdown(html, unsafe_allow_html=True)


def _render_live_cohort(overview: dict) -> None:
    _section_header("LIVE OUTCOME COHORT", "🧪")
    c = overview.get("cohort", {})
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        _metric_card("Radar Top-10", str(c.get("top10", 0)), "frozen recommendations")
    with col2:
        _metric_card("Control", str(c.get("control", 0)), "cap-matched, not selected")
    with col3:
        _metric_card("Pending outcomes", str(c.get("pending", 0)), "awaiting maturity")
    with col4:
        _metric_card("Matured outcomes", str(c.get("matured", 0)), "priced & elapsed")
    horizons = c.get("horizons", [])
    if horizons:
        st.markdown(
            f'<div style="font-size:11px;color:#555;margin-top:4px">'
            f'{c.get("outcomes_total", 0)} observations = {c.get("top10",0)+c.get("control",0)} '
            f'stocks × {len(horizons)} horizons '
            f'({", ".join(str(h) + "D" for h in horizons)}). '
            f'Status: <b style="color:#888">'
            f'{"pending maturity" if c.get("matured",0) == 0 else "accruing"}</b>.</div>',
            unsafe_allow_html=True,
        )


def _render_kronos_status(overview: dict) -> None:
    _section_header("KRONOS", "🤖")
    k = overview.get("kronos", {})
    conf = k.get("confirmations", {})
    conf_available = k.get("any_confirmation") or any(v is not None for v in conf.values())
    conf_txt = (" · ".join(f"{h}: {conf.get(h)}" for h in ("5D", "10D", "20D"))
                if conf_available else
                "5D / 10D / 20D confirmation not wired — recorded as metadata only.")
    st.markdown(
        f'<div style="border:1px solid #7E57C233;border-left:3px solid #7E57C2;'
        f'border-radius:6px;padding:10px 14px;background:rgba(126,87,194,0.06)">'
        f'<div style="font-size:12px;font-weight:700;color:#B39DDB">'
        f'STATUS: {k.get("status","PROMISING / RESEARCH ONLY")}</div>'
        f'<div style="font-size:11px;color:#aaa;margin-top:5px">{conf_txt}</div>'
        f'<div style="font-size:11px;color:#F44336;margin-top:6px;font-weight:600">'
        f'Kronos does NOT affect Conviction V2.</div>'
        f'<div style="font-size:10px;color:#777;margin-top:4px">{k.get("note","")}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _render_data_quality(overview: dict) -> None:
    _section_header("DATA QUALITY", "🔎")
    dq = overview.get("data_quality", {})
    fresh_color = {"fresh": "#4CAF50", "stale": "#FF9800"}.get(dq.get("freshness"), "#9E9E9E")
    age = dq.get("snapshot_age_days")
    age_txt = f"{age}d old" if isinstance(age, int) else "age unknown"
    col1, col2, col3 = st.columns(3)
    with col1:
        _metric_card("Snapshot freshness",
                     f'{str(dq.get("freshness","unknown")).upper()}', age_txt)
    with col2:
        _metric_card("Entry prices",
                     f'{dq.get("priced",0)}/{dq.get("n",0)}', "Top-10 priced")
    with col3:
        _metric_card("Evidence-grounded",
                     f'{dq.get("grounded",0)}/{dq.get("n",0)}', "≥1 TS signal from disclosures")
    st.markdown(
        f'<div style="font-size:11px;color:{fresh_color};margin-top:4px">'
        f'ResearchProfile attached: {dq.get("with_research",0)}/{dq.get("n",0)} · '
        f'Control priced: {dq.get("control_priced",0)}/{dq.get("control_n",0)}</div>',
        unsafe_allow_html=True,
    )


def _render_live_validation() -> None:
    """Container for the display-only Live Validation view (6 sections)."""
    st.markdown(
        '<div style="font-size:11px;color:#666;margin-bottom:10px">'
        'Display-only view of the live forward-validation experiment. It reads the '
        'isolated telemetry store and never alters any score, the Discovery Funnel, '
        'Conviction V2, the Outcome Engine, or Kronos.</div>',
        unsafe_allow_html=True,
    )
    overview = _load_outcome_overview()
    if not overview.get("available"):
        msg = overview.get("_error")
        if msg:
            st.info(f"Live validation store not available yet ({msg}).")
        else:
            st.info("No live cohort recorded yet. Freeze a Radar Top-10 snapshot to start "
                    "the forward experiment.")
        return
    _render_todays_shortlist(overview)
    _render_validation_status(overview)
    _render_live_cohort(overview)
    _render_research_evidence(overview)
    _render_kronos_status(overview)
    _render_data_quality(overview)


# ── Main entry point ──────────────────────────────────────────────────────────

def render_multibagger_radar_tab() -> None:
    """
    Main render function for the Multibagger Radar tab.
    Called by dashboard.py: with tab_radar: render_multibagger_radar_tab()
    """

    # ── Mandatory disclaimer — always top-level, never inside expander ─────
    st.warning(
        "RESEARCH ONLY — NOT A BUY RECOMMENDATION\n\n"
        "This radar identifies companies that may be undergoing business transformations. "
        "It is a research assistant, not a prediction engine. It does not recommend buying "
        "or selling any security. Data sourced from public market data and may be "
        "incomplete, delayed, or inaccurate. Past business transformations do not "
        "guarantee future outperformance. VIVEK and OUR signals are read-only references; "
        "they are shown for context only and do not drive transformation scores."
    )

    # ── Header ─────────────────────────────────────────────────────────────
    st.markdown(
        '<div style="font-size:22px;font-weight:800;letter-spacing:1px;'
        'color:var(--text-color,#eee);margin-bottom:2px">🔥 NEXT MULTIBAGGER WATCHLIST</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div style="font-size:12px;color:#666;margin-bottom:14px">'
        'Research candidates ranked by transformation strength — not guaranteed multibaggers.'
        '</div>',
        unsafe_allow_html=True,
    )

    # Refresh control
    col_info, col_refresh = st.columns([5, 1])
    with col_info:
        st.markdown(
            '<div style="font-size:11px;color:#555">Universe: top opportunities · up to 80 stocks · cached (auto-refreshes a few times daily; use Refresh Scan to force)</div>',
            unsafe_allow_html=True,
        )
    with col_refresh:
        if st.button("Refresh Scan", key="radar_refresh"):
            _load_radar_candidates.clear()
            _load_company_profile.clear()
            _clear_radar_disk_cache()
            st.rerun()

    # ── Load candidates ─────────────────────────────────────────────────────
    # First run builds up to 80 live company profiles (fundamentals + technicals),
    # so a cold scan can take a few minutes; results are cached for 3h thereafter.
    with st.spinner("Scanning Multibagger Radar universe — first run builds up to 80 live "
                    "profiles, this can take a few minutes (cached 3h)…"):
        raw_candidates = _load_radar_candidates()

    # A live-data failure must NOT blank the whole tab: Case Studies and Live
    # Validation are independent of the live scan, and Deep Dive still supports
    # manual symbol lookup. Surface the error non-fatally and keep rendering.
    scan_error = (
        raw_candidates[0]["_error"]
        if (raw_candidates and raw_candidates[0].get("_error"))
        else None
    )
    if scan_error:
        st.error(f"Radar scan could not complete: {scan_error}")
        st.info(
            "Case Studies and Live Validation below still work. For live candidates, "
            "check that fetch.py, market_data.py, and opportunity_finder.py are "
            "reachable, then press ‘Refresh Scan’."
        )

    valid_candidates = [c for c in raw_candidates if not c.get("_error")]

    # ── Summary bar ─────────────────────────────────────────────────────────
    if valid_candidates:
        avg_dc           = sum(c.get("data_completeness_pct", 0) for c in valid_candidates) / len(valid_candidates)
        strong_transforms = sum(1 for c in valid_candidates if c.get("score_business_transformation", 0) >= 50)
        undiscovered     = sum(1 for c in valid_candidates if c.get("radar_classification") == "EARLY_TRANSFORMATION")
        last_updated     = valid_candidates[0].get("data_timestamp", "—")
    else:
        avg_dc            = 0
        strong_transforms = 0
        undiscovered      = 0
        last_updated      = "—"

    # ── Current-run badge (canonical run identity — one source of truth) ─────
    # Loaded through the shared multibagger_run loader so the dashboard and the
    # terminal display the SAME run_id / evaluation_date / versions.
    try:
        import multibagger_run as _mrun
        _run = _mrun.load_current_run()
    except Exception:
        _run = None
    if _run is not None:
        _m = _run.metadata
        st.markdown(
            f'<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;'
            f'margin-bottom:8px;font-size:10px;letter-spacing:0.5px">'
            f'<span style="background:rgba(33,150,243,0.14);color:#5BB4FF;'
            f'border:1px solid rgba(33,150,243,0.3);border-radius:4px;'
            f'padding:2px 8px;font-weight:800">● {_m.cohort_label}</span>'
            f'<span style="color:#666">run <b style="color:#aaa">{_m.run_id}</b></span>'
            f'<span style="color:#666">eval <b style="color:#aaa">{_m.evaluation_date}</b></span>'
            f'<span style="color:#666">status <b style="color:#aaa">{_m.status}</b></span>'
            f'<span style="color:#666">conviction <b style="color:#aaa">{_m.conviction_version}</b> · '
            f'selection <b style="color:#aaa">{_m.selection_version}</b></span>'
            f'</div>',
            unsafe_allow_html=True,
        )

    st.markdown(
        f'<div style="background:rgba(255,255,255,0.025);'
        f'border:1px solid rgba(255,255,255,0.06);border-radius:6px;'
        f'padding:10px 16px;margin-bottom:14px;'
        f'display:flex;gap:24px;flex-wrap:wrap;align-items:center">'

        f'<div>'
        f'<span style="font-size:20px;font-weight:800;color:var(--text-color,#eee)">'
        f'{len(valid_candidates)}</span>'
        f'<span style="font-size:10px;color:#555;letter-spacing:1px"> SCANNED</span>'
        f'</div>'

        f'<div>'
        f'<span style="font-size:20px;font-weight:800;color:#4CAF50">{strong_transforms}</span>'
        f'<span style="font-size:10px;color:#555;letter-spacing:1px"> STRONG SIGNALS</span>'
        f'</div>'

        f'<div>'
        f'<span style="font-size:20px;font-weight:800;color:#2196F3">{undiscovered}</span>'
        f'<span style="font-size:10px;color:#555;letter-spacing:1px"> UNDISCOVERED</span>'
        f'</div>'

        f'<div>'
        f'<span style="font-size:20px;font-weight:800;color:var(--text-color,#eee)">'
        f'{avg_dc:.0f}%</span>'
        f'<span style="font-size:10px;color:#555;letter-spacing:1px"> AVG DATA</span>'
        f'</div>'

        f'<div style="flex:1"></div>'
        f'<div style="font-size:10px;color:#444">Updated: {last_updated}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # ── Sub-tabs ─────────────────────────────────────────────────────────────
    sub_tabs = st.tabs(["Radar Table", "Company Deep Dive", "Themes",
                        "Case Studies", "Live Validation"])

    with sub_tabs[0]:
        _render_radar_table(valid_candidates)

    with sub_tabs[1]:
        _render_company_deep_dive(valid_candidates)

    with sub_tabs[2]:
        _render_themes_view(valid_candidates)

    with sub_tabs[3]:
        _render_case_studies()

    with sub_tabs[4]:
        _render_live_validation()
