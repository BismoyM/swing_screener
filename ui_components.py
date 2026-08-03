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
        f'text-transform:uppercase;font-family:var(--font-sans);margin-bottom:6px;">{label}</div>'
        f'<div class="{css_class}" style="font-size:18px;font-weight:700;'
        f'font-family:var(--font-mono);">{value}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def section_pill(label: str, count: int) -> None:
    """Render a section header with a small count pill (used in the IPO tab)."""
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:8px;margin:16px 0 10px;">'
        f'<span style="font-family:var(--font-mono);font-size:11px;text-transform:uppercase;'
        f'letter-spacing:.06em;color:#8A8AA8;">{label}</span>'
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
    """Render a single .signal-row div.

    Parameters
    ----------
    label       : Left-side .signal-name text.
    value       : Optional right-side .signal-val text.
    color_class : CSS class applied to the value span (e.g. "c-green").
    extra       : Optional third span rendered as .signal-name (e.g. a reason string).
    """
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
    """Render a .warn-card div.

    Parameters
    ----------
    text  : Inner HTML (may include ⚠ / ★ prefix and <strong> tags).
    style : Optional inline-style overrides, e.g. 'border-color:rgba(0,212,170,.3);'.
    """
    style_attr = f' style="{style}"' if style else ""
    st.markdown(
        f'<div class="warn-card"{style_attr}>{text}</div>',
        unsafe_allow_html=True,
    )


def hr_divider() -> None:
    """Render a thin horizontal rule separator (matches existing HR pattern)."""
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
