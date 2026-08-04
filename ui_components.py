"""
ui_components.py — shared UI helpers for the swing_screener dashboard.

Tier : UI-only (no business logic, no data loading, no session_state).
Rules: Pure-Python functions return strings; st.* functions render directly.
       Nothing here imports from other project modules.
"""

from __future__ import annotations

import datetime
import streamlit as st


# ── Formatters (pure Python, no Streamlit) ────────────────────────────────────

def inr(val) -> str:
    """Format a number as Indian Rupees (₹1.23L for values ≥ 1 lakh)."""
    if val is None:
        return "—"
    if abs(val) >= 100_000:
        return f"₹{val / 100_000:.2f}L"
    return f"₹{val:,.0f}"


def pct(val, decimals: int = 1) -> str:
    """Format a number as a signed percentage string (+1.2% / -0.5%)."""
    if val is None:
        return "—"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.{decimals}f}%"


def age(ts_str: str) -> str:
    """Convert an ISO timestamp string to a human-readable 'Xm ago' label."""
    if not ts_str:
        return "—"
    try:
        dt   = datetime.datetime.fromisoformat(ts_str)
        diff = datetime.datetime.now() - dt
        mins = int(diff.total_seconds() / 60)
        if mins < 60:
            return f"{mins}m ago"
        return f"{mins // 60}h {mins % 60}m ago"
    except Exception:
        return "—"


def score_grade(score_val) -> str:
    """Convert a numeric score (0–100) to a letter grade: A+ / A / B+ / B / C."""
    try:
        v = float(score_val)
    except (TypeError, ValueError):
        return "—"
    if v >= 90:
        return "A+"
    if v >= 85:
        return "A"
    if v >= 75:
        return "B+"
    if v >= 70:
        return "B"
    return "C"


# ── CSS mappers (pure Python, no Streamlit) ───────────────────────────────────

def regime_css(regime: str) -> str:
    """Map a regime string to a CSS colour-token class."""
    r = (regime or "").upper()
    if "BULL" in r:
        return "c-green"
    if "BEAR" in r:
        return "c-red"
    if "SIDE" in r:
        return "c-amber"
    return "c-dim"


def signal_css(sig: str) -> str:
    """Map a signal string (GO / CAUTIOUS / other) to a CSS colour-token class."""
    s = (sig or "").upper()
    if s == "GO":
        return "c-green"
    if s == "CAUTIOUS":
        return "c-amber"
    return "c-red"


def action_color(rec: str) -> str:
    """Map an IPO recommendation word to a hex colour (matches design-system palette)."""
    r = (rec or "").strip().upper().split()[0] if (rec or "").strip() else ""
    if r in ("APPLY", "BUY", "SUBSCRIBE"):
        return "#00D4AA"
    if r in ("WATCH",):
        return "#FFB547"
    if r in ("AVOID", "SKIP", "NO"):
        return "#FF4757"
    return "#4A4A68"


# ── HTML fragment builders (return strings, caller does st.markdown) ──────────

def badge(text: str, kind: str = "neutral") -> str:
    """Return an HTML badge <span>; caller is responsible for st.markdown."""
    return f'<span class="badge badge-{kind}">{text}</span>'


def bar(label: str, val, max_val, color: str = "#FFB547") -> str:
    """Return an ASCII █░ progress-bar HTML row.

    Caller composes multiple rows into a wrapping block and calls st.markdown once.
    """
    filled_pct = int(val / max_val * 100) if max_val > 0 else 0
    filled     = int(filled_pct / 5)
    empty      = 20 - filled
    icon = "✅" if val >= max_val * 0.8 else ("⚠️" if val >= max_val * 0.5 else "❌")
    return (
        f'<div style="display:flex;align-items:center;gap:8px;margin:3px 0;'
        f'font-family:var(--font-mono),monospace;font-size:11px;">'
        f'<span style="color:#8A8AA8;width:52px;text-align:right;">{label}</span>'
        f'<span style="color:{color};">{"█" * filled}'
        f'<span style="color:#2A2A3D;">{"░" * empty}</span></span>'
        f'<span style="color:#6A6A88;">{val}/{max_val}</span>'
        f'<span>{icon}</span>'
        f'</div>'
    )


def score_ring(score, size: int = 54, label: str = "") -> str:
    """Return an SVG progress-ring HTML string for a 0–100 score."""
    try:
        score = int(round(float(score)))
    except (TypeError, ValueError):
        score = 0
    score = max(0, min(100, score))
    r      = size * 0.35
    cx = cy = size / 2
    circ   = 2 * 3.14159 * r
    offset = circ * (1 - score / 100)
    color  = "#00D4AA" if score >= 70 else ("#FFB547" if score >= 50 else "#FF4757")
    stroke_w = max(3, size * 0.09)
    font_sz  = max(10, int(size * 0.28))
    label_html = (
        f'<text x="{cx}" y="{size - 2}" text-anchor="middle" '
        f'fill="rgba(255,255,255,.4)" font-family="Inter,sans-serif" font-size="8">{label}</text>'
    ) if label else ""
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" style="flex-shrink:0;">'
        f'<circle cx="{cx}" cy="{cy}" r="{r:.1f}" fill="none" '
        f'stroke="rgba(255,255,255,0.08)" stroke-width="{stroke_w:.1f}"/>'
        f'<circle cx="{cx}" cy="{cy}" r="{r:.1f}" fill="none" '
        f'stroke="{color}" stroke-width="{stroke_w:.1f}" stroke-linecap="round" '
        f'stroke-dasharray="{circ:.1f}" stroke-dashoffset="{offset:.1f}" '
        f'transform="rotate(-90 {cx} {cy})"/>'
        f'<text x="{cx}" y="{cy}" text-anchor="middle" dominant-baseline="central" '
        f'fill="{color}" font-family="JetBrains Mono,monospace" '
        f'font-size="{font_sz}" font-weight="700">{score}</text>'
        f'{label_html}'
        f'</svg>'
    )


def metric_card(label: str, value: str, sub: str = "",
                variant: str = "neutral", glow: bool = False) -> str:
    """Return an HTML KPI metric card string (caller does st.markdown)."""
    _colors = {
        "gain": "#00D4AA", "loss": "#FF4757",
        "warn": "#FFB547", "accent": "#9D90FF", "neutral": "#E2E8F0",
    }
    _glow_map = {
        "gain": "0,212,170", "loss": "255,71,87",
        "warn": "255,181,71", "accent": "124,110,250",
    }
    clr      = _colors.get(variant, "#E2E8F0")
    glow_css = (
        f"box-shadow:0 0 20px rgba({_glow_map.get(variant, '124,110,250')},.15);"
        if glow else ""
    )
    sub_html = (
        f'<div style="font-size:11px;color:var(--text-muted);margin-top:4px;">{sub}</div>'
        if sub else ""
    )
    return (
        f'<div style="background:var(--bg-elevated);border:1px solid var(--border);'
        f'border-radius:12px;padding:16px 20px;{glow_css}">'
        f'<div style="font-size:10px;letter-spacing:.1em;text-transform:uppercase;'
        f'color:var(--text-muted);font-family:var(--font-sans),sans-serif;margin-bottom:6px;">{label}</div>'
        f'<div style="font-size:22px;font-weight:700;font-family:var(--font-mono),monospace;'
        f'color:{clr};font-variant-numeric:tabular-nums;">{value}</div>'
        f'{sub_html}'
        f'</div>'
    )


def section_header(title: str, count=None, action: str = "") -> str:
    """Return an HTML section-header divider with optional count badge and action link."""
    count_html = (
        f'<span style="font-size:10px;background:var(--accent-muted);color:var(--accent-bright);'
        f'border-radius:999px;padding:1px 7px;margin-left:6px;font-weight:600;">{count}</span>'
    ) if count is not None else ""
    action_html = (
        f'<span style="font-size:11px;color:var(--accent-bright);cursor:pointer;">{action}</span>'
    ) if action else ""
    return (
        f'<div style="display:flex;align-items:center;justify-content:space-between;'
        f'padding-bottom:8px;margin-bottom:12px;border-bottom:1px solid var(--border);">'
        f'<div style="font-size:11px;letter-spacing:.1em;text-transform:uppercase;'
        f'color:var(--text-muted);font-family:var(--font-sans),sans-serif;font-weight:600;">'
        f'{title}{count_html}</div>'
        f'{action_html}</div>'
    )


def status_badge(text: str, override_color: str = "") -> str:
    """Return an auto-coloured pill badge HTML string for categorical status."""
    t = (text or "").upper()
    _palette = {
        "BULL":     ("#00D4AA", "rgba(0,212,170,.15)"),
        "GO":       ("#00D4AA", "rgba(0,212,170,.15)"),
        "ADD":      ("#00D4AA", "rgba(0,212,170,.15)"),
        "BUY":      ("#00D4AA", "rgba(0,212,170,.15)"),
        "BEAR":     ("#FF4757", "rgba(255,71,87,.15)"),
        "EXIT":     ("#FF4757", "rgba(255,71,87,.15)"),
        "NO_GO":    ("#FF4757", "rgba(255,71,87,.15)"),
        "REDUCE":   ("#FF4757", "rgba(255,71,87,.15)"),
        "WARN":     ("#FFB547", "rgba(255,181,71,.15)"),
        "WATCH":    ("#FFB547", "rgba(255,181,71,.15)"),
        "CAUTION":  ("#FFB547", "rgba(255,181,71,.15)"),
        "HOLD":     ("#33BBFF", "rgba(51,187,255,.15)"),
        "SIDEWAYS": ("#33BBFF", "rgba(51,187,255,.15)"),
    }
    fg, bg = _palette.get(t, ("#94A3B8", "rgba(148,163,184,.12)"))
    if override_color:
        fg = override_color
        bg = override_color + "26"
    return (
        f'<span style="display:inline-block;font-size:10px;font-weight:600;'
        f'letter-spacing:.05em;padding:3px 9px;border-radius:999px;'
        f'background:{bg};color:{fg};border:1px solid {fg}40;'
        f'font-family:var(--font-sans),sans-serif;">{text}</span>'
    )


def journey_bar(stop: float, entry: float, cmp: float,
                t1: float, t2: float = None) -> str:
    """Return HTML for a 5-zone SL→Entry→CMP→T1→T2 price journey bar."""
    try:
        lo  = float(stop)  * 0.995
        hi  = float(t2 or t1) * 1.005
        rng = (hi - lo) or 1

        def _p(price):
            return max(2, min(98, int((float(price) - lo) / rng * 100)))

        sl_x = _p(stop)
        en_x = _p(entry)
        t1_x = _p(t1)
        t2_x = _p(t2) if t2 else None
        cm_x = _p(cmp)
        cmp_clr = "#00D4AA" if float(cmp) >= float(entry) else "#FF4757"
    except (TypeError, ValueError, ZeroDivisionError):
        return ""

    zones = (
        f'<div style="position:absolute;left:0;width:{sl_x}%;height:100%;'
        f'background:rgba(255,71,87,.15);border-radius:4px 0 0 4px;"></div>'
        f'<div style="position:absolute;left:{sl_x}%;width:{en_x - sl_x}%;height:100%;'
        f'background:rgba(255,181,71,.10);"></div>'
        f'<div style="position:absolute;left:{en_x}%;width:{t1_x - en_x}%;height:100%;'
        f'background:rgba(0,212,170,.10);"></div>'
    )
    if t2_x:
        zones += (
            f'<div style="position:absolute;left:{t1_x}%;width:{t2_x - t1_x}%;height:100%;'
            f'background:rgba(0,212,170,.18);border-radius:0 4px 4px 0;"></div>'
        )

    labels = (
        f'<div style="display:flex;justify-content:space-between;font-size:9px;'
        f'color:var(--text-muted);margin-bottom:3px;font-family:var(--font-mono),monospace;">'
        f'<span style="color:#FF4757;">SL &#8377;{stop:,.0f}</span>'
        f'<span style="color:var(--accent-bright);">E &#8377;{entry:,.0f}</span>'
        f'<span style="color:#00D4AA;">T1 &#8377;{t1:,.0f}</span>'
        + (f'<span style="color:#00FFCC;">T2 &#8377;{t2:,.0f}</span>' if t2 else "")
        + f'</div>'
    )

    bar_html = (
        f'<div style="position:relative;height:8px;background:rgba(255,255,255,.05);'
        f'border-radius:4px;overflow:hidden;">'
        + zones
        + f'<div style="position:absolute;left:{cm_x}%;top:50%;'
        f'transform:translate(-50%,-50%);width:12px;height:12px;'
        f'background:{cmp_clr};border-radius:50%;border:2px solid var(--bg-base);'
        f'z-index:2;"></div>'
        f'</div>'
    )
    return labels + bar_html


def alert_row(title: str, value: str, variant: str = "info") -> str:
    """Return an HTML left-bordered intelligence alert row string."""
    _colors = {"gain": "#00D4AA", "loss": "#FF4757", "warn": "#FFB547", "info": "#33BBFF"}
    clr = _colors.get(variant, "#33BBFF")
    return (
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;'
        f'padding:9px 12px;background:var(--bg-elevated);border:1px solid var(--border);'
        f'border-left:3px solid {clr};border-radius:8px;margin-bottom:6px;">'
        f'<div style="font-size:11px;font-weight:600;color:var(--text-secondary);">{title}</div>'
        f'<div style="font-size:11px;color:{clr};font-family:var(--font-mono),monospace;'
        f'text-align:right;max-width:55%;font-variant-numeric:tabular-nums;">{value}</div>'
        f'</div>'
    )


def glass_panel(content_html: str, glow_color: str = "rgba(124,110,250,0.15)") -> str:
    """Return a frosted-glass hero container HTML string."""
    return (
        f'<div style="position:relative;'
        f'background:linear-gradient(135deg,var(--bg-surface),var(--bg-elevated));'
        f'border:1px solid var(--border-medium);border-radius:var(--radius-xl);'
        f'padding:24px;overflow:hidden;'
        f'box-shadow:0 8px 32px rgba(0,0,0,0.6),0 0 40px {glow_color};">'
        f'<div style="position:absolute;top:0;left:0;right:0;height:1px;'
        f'background:linear-gradient(90deg,transparent,rgba(255,255,255,.15),transparent);"></div>'
        + content_html
        + f'</div>'
    )


def kpi_strip(cells: list) -> str:
    """Return a horizontal N-cell metric strip HTML string.

    Each cell is a tuple/list: (label, value) or (label, value, sub).
    """
    items = ""
    for i, cell in enumerate(cells):
        if isinstance(cell, dict):
            label = cell.get("label", "")
            value = cell.get("value", "")
            sub   = cell.get("sub", cell.get("css", ""))
        else:
            label = cell[0]
            value = cell[1]
            sub   = cell[2] if len(cell) > 2 else ""
        border_left = "border-left:1px solid var(--border);" if i > 0 else ""
        sub_html = (
            f'<div style="font-size:10px;color:var(--text-muted);margin-top:2px;">{sub}</div>'
            if sub else ""
        )
        items += (
            f'<div style="flex:1;padding:10px 16px;text-align:center;{border_left}">'
            f'<div style="font-size:10px;letter-spacing:.08em;text-transform:uppercase;'
            f'color:var(--text-muted);margin-bottom:4px;">{label}</div>'
            f'<div style="font-size:16px;font-weight:700;font-family:var(--font-mono),monospace;'
            f'font-variant-numeric:tabular-nums;">{value}</div>'
            f'{sub_html}'
            f'</div>'
        )
    return (
        f'<div style="display:flex;background:var(--bg-surface);'
        f'border:1px solid var(--border);border-radius:10px;overflow:hidden;margin-bottom:20px;">'
        + items + f'</div>'
    )


def sparkline(prices: list, width: int = 80, height: int = 24) -> str:
    """Return a tiny inline SVG line chart string."""
    if not prices or len(prices) < 2:
        return f'<svg width="{width}" height="{height}"></svg>'
    mn, mx = min(prices), max(prices)
    rng    = (mx - mn) or 1
    pad    = 2
    pts    = []
    for i, p in enumerate(prices):
        x = pad + (i / (len(prices) - 1)) * (width - 2 * pad)
        y = (height - pad) - ((p - mn) / rng) * (height - 2 * pad)
        pts.append(f"{x:.1f},{y:.1f}")
    color    = "#00D4AA" if prices[-1] >= prices[0] else "#FF4757"
    polyline = " ".join(pts)
    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'style="overflow:visible;">'
        f'<polyline points="{polyline}" fill="none" stroke="{color}" '
        f'stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>'
        f'</svg>'
    )


def empty_state(icon: str, title: str, subtitle: str, cta: str = "") -> str:
    """Return a centered zero-data placeholder HTML string."""
    cta_html = (
        f'<div style="margin-top:12px;display:inline-block;padding:8px 20px;'
        f'background:var(--accent-muted);color:var(--accent-bright);'
        f'border:1px solid var(--border-accent);border-radius:8px;'
        f'font-size:12px;font-weight:600;">{cta}</div>'
    ) if cta else ""
    return (
        f'<div style="text-align:center;padding:40px 20px;color:var(--text-muted);">'
        f'<div style="font-size:36px;margin-bottom:12px;">{icon}</div>'
        f'<div style="font-size:15px;font-weight:600;color:var(--text-secondary);'
        f'margin-bottom:6px;">{title}</div>'
        f'<div style="font-size:12px;">{subtitle}</div>'
        + cta_html
        + f'</div>'
    )


def ai_card(positive: list, warnings: list) -> str:
    """Return an AI insight bullet card HTML string."""
    rows = ""
    for b in (positive or []):
        rows += (
            f'<div style="padding:3px 0;font-size:12px;color:var(--text-secondary);">✓ {b}</div>'
        )
    for w in (warnings or []):
        rows += (
            f'<div style="padding:3px 0;font-size:12px;color:var(--warn);">⚠ {w}</div>'
        )
    if not rows:
        return ""
    return (
        f'<div style="background:var(--bg-sunken,#08080F);border:1px solid var(--border);'
        f'border-radius:10px;padding:14px 16px;">'
        f'<div style="font-size:10px;letter-spacing:.1em;text-transform:uppercase;'
        f'color:var(--text-muted);margin-bottom:10px;">AI Analysis</div>'
        + rows
        + f'</div>'
    )


def sector_bars(allocations: dict) -> str:
    """Return HTML horizontal bars showing sector/name allocation as % of total."""
    total = sum(allocations.values()) or 1
    _colors = [
        "#7C6EFA", "#00D4AA", "#FFB547", "#FF4757",
        "#4ECDC4", "#A8E063", "#FF6B6B", "#C44DFF",
    ]
    html = ""
    for i, (sec, val) in enumerate(sorted(allocations.items(), key=lambda x: -x[1])):
        p   = val / total * 100
        clr = _colors[i % len(_colors)]
        html += (
            f'<div style="margin-bottom:8px;">'
            f'<div style="display:flex;justify-content:space-between;'
            f'font-size:11px;margin-bottom:3px;">'
            f'<span style="color:var(--text-secondary);">{sec}</span>'
            f'<span style="color:var(--text-muted);font-family:var(--font-mono),monospace;'
            f'font-variant-numeric:tabular-nums;">{p:.1f}%</span>'
            f'</div>'
            f'<div style="height:5px;background:rgba(255,255,255,.06);border-radius:3px;">'
            f'<div style="height:100%;width:{p:.1f}%;background:{clr};'
            f'border-radius:3px;opacity:.85;"></div>'
            f'</div></div>'
        )
    return html


def skeleton(width: str = "100%", height: str = "20px", radius: str = "6px") -> str:
    """Return a shimmer loading placeholder HTML string.

    Requires @keyframes skeletonPulse and .skeleton CSS in the global block.
    """
    return (
        f'<div class="skeleton" style="width:{width};height:{height};'
        f'border-radius:{radius};margin-bottom:8px;"></div>'
    )


# ── Streamlit renderers (call st.markdown internally) ────────────────────────

def section(label: str) -> None:
    """Render a section-header div."""
    st.markdown(
        f'<div class="section-header">{label}</div>',
        unsafe_allow_html=True,
    )


def spacer(px: int = 16) -> None:
    """Render a blank vertical spacer div."""
    st.markdown(
        f'<div style="height:{px}px"></div>',
        unsafe_allow_html=True,
    )


def kpi(col, label: str, value: str, css_class: str = "c-text") -> None:
    """Render a premium kpi-card tile inside the given Streamlit column."""
    col.markdown(
        f'<div style="background:var(--bg-elevated);border:1px solid var(--border);'
        f'border-radius:10px;padding:14px 16px;text-align:center;">'
        f'<div style="font-size:10px;letter-spacing:.08em;color:var(--text-muted);'
        f'text-transform:uppercase;font-family:var(--font-sans),sans-serif;margin-bottom:6px;">{label}</div>'
        f'<div class="{css_class}" style="font-size:18px;font-weight:700;'
        f'font-family:var(--font-mono),monospace;font-variant-numeric:tabular-nums;">{value}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def section_pill(label: str, count: int) -> None:
    """Render a section header with a small count pill (used in the IPO tab)."""
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:8px;margin:16px 0 10px;">'
        f'<span style="font-family:var(--font-mono),monospace;font-size:11px;'
        f'text-transform:uppercase;letter-spacing:.06em;color:#8A8AA8;">{label}</span>'
        f'<span style="background:#1A1A2E;border:1px solid #242433;border-radius:4px;'
        f'padding:1px 7px;font-size:10px;color:#6A6A88;">{count}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def signal_row(
    label: str,
    value: str = "",
    color_class: str = "",
    extra: str = "",
) -> None:
    """Render a single .signal-row div."""
    value_html = (
        f'<span class="signal-val {color_class}">{value}</span>' if value else ""
    )
    extra_html = (
        f'<span class="signal-name">{extra}</span>' if extra else ""
    )
    st.markdown(
        f'<div class="signal-row">'
        f'<span class="signal-name">{label}</span>'
        f'{value_html}{extra_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def warn_card(text: str, style: str = "") -> None:
    """Render a .warn-card div."""
    style_attr = f' style="{style}"' if style else ""
    st.markdown(
        f'<div class="warn-card"{style_attr}>{text}</div>',
        unsafe_allow_html=True,
    )


def hr_divider() -> None:
    """Render a thin horizontal rule separator."""
    st.markdown(
        '<hr style="border:none;border-top:1px solid #242433;margin:10px 0;">',
        unsafe_allow_html=True,
    )


# ── Plotly ────────────────────────────────────────────────────────────────────

def plotly_layout() -> dict:
    """Return a dark-theme Plotly layout dict aligned with the design-system palette."""
    return dict(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="JetBrains Mono, monospace", color="#8A8AA8", size=11),
        margin=dict(l=0, r=0, t=20, b=0),
        xaxis=dict(gridcolor="#242433", showgrid=True, zeroline=False),
        yaxis=dict(gridcolor="#242433", showgrid=True, zeroline=False),
        showlegend=False,
    )

