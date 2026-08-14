# tab_multibagger_radar.py
# Streamlit tab: NEXT MULTIBAGGER RADAR — Research layer only.
# RESEARCH ONLY — NOT A BUY RECOMMENDATION.
# No imports from paper_engine, broker, paper_scheduler, or any trading module.
# VIVEK and OUR signals displayed in "Context Only" section — never drive scores.

import streamlit as st
from typing import List, Optional

from research.radar_types import CompanyRadarProfile


# ── Caching ──────────────────────────────────────────────────────────────────

@st.cache_data(ttl=3600, show_spinner=False)
def _load_radar_candidates(_dummy: int = 0) -> List[dict]:
    """Fetch and score up to 80-stock universe. Returns list of serialised dicts."""
    try:
        from services.multibagger_service import get_radar_candidates
        profiles = get_radar_candidates(n=30)
        return [_profile_to_dict(p) for p in profiles]
    except Exception as exc:
        return [{"_error": str(exc)}]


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


# ── Radar Table view ─────────────────────────────────────────────────────────

def _render_radar_table(candidates: list) -> None:
    if not candidates:
        st.info("No candidates loaded. Run a scan or check data availability.")
        return

    # ── Filter controls (4 columns) ───────────────────────────────────────
    col1, col2, col3, col4 = st.columns([2, 3, 3, 2])
    with col1:
        min_score = st.slider("Min Radar Score", 0, 100, 30, key="radar_min_score")
    with col2:
        classifications = list(_CLASSIFICATION_COLOR.keys())
        sel_class = st.multiselect(
            "Classifications", classifications,
            default=classifications, key="radar_class_filter",
        )
    with col3:
        all_themes = sorted(set(
            sig.get("label", "")
            for c in candidates
            for sig in c.get("active_transformations", [])
            if sig.get("evidence_quality") == "SECTOR_CLASSIFIED" and sig.get("label")
        ))
        sel_themes = st.multiselect(
            "Sector Theme", all_themes,
            default=[], key="radar_theme_filter",
            placeholder="All themes shown",
        )
    with col4:
        sort_by = st.selectbox("Sort by", [
            "multibagger_radar_score",
            "score_business_transformation",
            "score_earnings_inflection",
            "score_market_attention",
        ], key="radar_sort")

    # ── Apply filters ─────────────────────────────────────────────────────
    def _matches_theme(c: dict) -> bool:
        if not sel_themes:
            return True
        return any(
            sig.get("label") in sel_themes
            for sig in c.get("active_transformations", [])
            if sig.get("evidence_quality") == "SECTOR_CLASSIFIED"
        )

    filtered = [
        c for c in candidates
        if c.get("multibagger_radar_score", 0) >= min_score
        and c.get("radar_classification") in sel_class
        and not c.get("_error")
        and _matches_theme(c)
    ]
    filtered.sort(key=lambda x: x.get(sort_by, 0), reverse=True)

    if not filtered:
        st.info("No candidates match the current filters.")
        return

    st.markdown(
        f'<div style="font-size:11px;color:#666;margin-bottom:10px;letter-spacing:0.3px">'
        f'<b style="color:#aaa">{len(filtered)}</b> companies &nbsp;·&nbsp;'
        f' RESEARCH ONLY — NOT A TRADING SIGNAL'
        f'</div>',
        unsafe_allow_html=True,
    )

    # ── Ranked cards ──────────────────────────────────────────────────────
    for rank, c in enumerate(filtered, 1):
        cl       = c.get("radar_classification", "INSUFFICIENT_DATA")
        cl_color = _CLASSIFICATION_COLOR.get(cl, "#555")
        cl_icon  = _CLASSIFICATION_ICON.get(cl, cl)

        radar_score = c.get("multibagger_radar_score", 0)
        bt_score    = c.get("score_business_transformation", 0)
        ei_score    = c.get("score_earnings_inflection", 0)
        ma_score    = c.get("score_market_attention", 0)
        risk_score  = c.get("score_risk", 0)

        # Build transformation pill HTML
        signals       = c.get("active_transformations", [])
        financial_sigs = [s for s in signals
                          if s.get("evidence_quality") == "DERIVED"
                          and s.get("direction") == "POSITIVE"]
        sector_sigs   = [s for s in signals
                         if s.get("evidence_quality") == "SECTOR_CLASSIFIED"]

        pill_html = ""
        for s in financial_sigs:
            pill_html += _badge(s.get("label", ""), "#1565C0")
        for s in sector_sigs:
            pill_html += _badge(s.get("label", ""), "#BF360C")

        why     = c.get("why_on_radar", "")
        why_html = (
            f'<div style="font-size:11px;color:#666;margin-top:8px;line-height:1.5">'
            f'{why}</div>'
        ) if why else ""

        mcap_str = _fmt_optional(c.get("market_cap_cr"), fmt="₹{{:.0f}}Cr", na="MCap N/A")
        # Use standard format (no double-brace issue)
        mcap_val = c.get("market_cap_cr")
        mcap_str = ("₹{:.0f}Cr".format(mcap_val) if mcap_val is not None else "MCap N/A")

        st.markdown(
            f'<div style="background:rgba(255,255,255,0.025);'
            f'border:1px solid rgba(255,255,255,0.07);border-left:4px solid {cl_color};'
            f'border-radius:8px;padding:14px 16px;margin-bottom:8px">'

            # row: left block + right score block
            f'<div style="display:flex;align-items:flex-start;'
            f'justify-content:space-between;gap:16px">'

            # LEFT: rank + company + pills + why
            f'<div style="flex:1;min-width:0">'
            f'<div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap">'
            f'<span style="font-size:22px;font-weight:800;color:#444">#{rank}</span>'
            f'<span style="font-size:15px;font-weight:700;color:var(--text-color,#eee)">'
            f'{c.get("symbol","")} — {c.get("company_name","")}</span>'
            f'</div>'
            f'<div style="font-size:11px;color:#555;margin-top:2px">'
            f'{c.get("sector","")} · {mcap_str}'
            f'</div>'
            f'<div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:4px;align-items:center">'
            f'<span style="background:{cl_color};color:#fff;padding:3px 10px;'
            f'border-radius:12px;font-size:10px;font-weight:700;letter-spacing:0.5px">'
            f'{cl_icon}</span>'
            f'{pill_html}'
            f'</div>'
            f'{why_html}'
            f'</div>'

            # RIGHT: RADAR score + sub-scores
            f'<div style="display:flex;flex-direction:column;align-items:center;'
            f'gap:10px;min-width:120px;flex-shrink:0">'
            f'<div style="text-align:center">'
            f'<div style="font-size:42px;font-weight:900;color:{cl_color};line-height:1">'
            f'{radar_score}</div>'
            f'<div style="font-size:8px;letter-spacing:2px;color:#555;font-weight:600">'
            f'RADAR</div>'
            f'</div>'
            f'<div style="display:flex;gap:10px">'

            f'<div style="text-align:center">'
            f'<div style="font-size:17px;font-weight:700;color:#2196F3">{bt_score}</div>'
            f'<div style="font-size:8px;color:#444;letter-spacing:1px">BUSI</div>'
            f'</div>'

            f'<div style="text-align:center">'
            f'<div style="font-size:17px;font-weight:700;color:#4CAF50">{ei_score}</div>'
            f'<div style="font-size:8px;color:#444;letter-spacing:1px">EARN</div>'
            f'</div>'

            f'<div style="text-align:center">'
            f'<div style="font-size:17px;font-weight:700;color:#00BCD4">{ma_score}</div>'
            f'<div style="font-size:8px;color:#444;letter-spacing:1px">ATTN</div>'
            f'</div>'

            f'<div style="text-align:center">'
            f'<div style="font-size:17px;font-weight:700;color:#F44336">{risk_score}</div>'
            f'<div style="font-size:8px;color:#444;letter-spacing:1px">RISK</div>'
            f'</div>'

            f'</div>'  # sub-scores row
            f'</div>'  # RIGHT block
            f'</div>'  # main flex row
            f'</div>',  # card
            unsafe_allow_html=True,
        )


# ── Company Deep Dive view ────────────────────────────────────────────────────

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
        'color:var(--text-color,#eee);margin-bottom:2px">NEXT MULTIBAGGER RADAR</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div style="font-size:12px;color:#666;margin-bottom:14px">'
        'Identifies companies undergoing <b style="color:#aaa">measurable business transformations</b> '
        'before full price impact. &nbsp;'
        'Three sections: <b style="color:#aaa">WHAT IS CHANGING?</b> (financial) &nbsp;·&nbsp; '
        '<b style="color:#aaa">BUSINESS QUALITY</b> &nbsp;·&nbsp; '
        '<b style="color:#aaa">MARKET CONFIRMATION</b> (context only).'
        '</div>',
        unsafe_allow_html=True,
    )

    # Refresh control
    col_info, col_refresh = st.columns([5, 1])
    with col_info:
        st.markdown(
            '<div style="font-size:11px;color:#555">Universe: top opportunities · up to 80 stocks · 3h cache</div>',
            unsafe_allow_html=True,
        )
    with col_refresh:
        if st.button("Refresh Scan", key="radar_refresh"):
            _load_radar_candidates.clear()
            _load_company_profile.clear()
            st.rerun()

    # ── Load candidates ─────────────────────────────────────────────────────
    with st.spinner("Loading Multibagger Radar universe…"):
        raw_candidates = _load_radar_candidates()

    if raw_candidates and raw_candidates[0].get("_error"):
        st.error(f"Scan error: {raw_candidates[0]['_error']}")
        st.info("Check that fetch.py, market_data.py, and opportunity_finder.py are reachable.")
        return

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
    sub_tabs = st.tabs(["Radar Table", "Company Deep Dive", "Themes", "Case Studies"])

    with sub_tabs[0]:
        _render_radar_table(valid_candidates)

    with sub_tabs[1]:
        _render_company_deep_dive(valid_candidates)

    with sub_tabs[2]:
        _render_themes_view(valid_candidates)

    with sub_tabs[3]:
        _render_case_studies()
