#!/usr/bin/env python3
"""tab_52week.py — Streamlit presentation for the 52-Week Levels screen.

Read-only. Renders what levels_52w.scan() observed. No business logic here,
no scoring, and nothing on this tab feeds an entry decision.
"""

import html

import streamlit as st

from ui_components import empty_state

_CSS = """
<style>
.w52-wrap { color:#F5F5F5; }
.w52-sub { color:#A3A3A3; font-size:12px; margin:0 0 12px 0; }
.w52-grid { border:1px solid #262626; border-radius:14px; overflow:hidden; background:#141414; }
.w52-header, .w52-row { display:grid;
  grid-template-columns: 92px minmax(120px,1fr) 84px 84px 78px 62px 82px 88px 118px;
  font-family:'JetBrains Mono', monospace; font-size:11px; }
.w52-header { background:#171717; color:#A3A3A3; font-weight:700; letter-spacing:.03em; }
.w52-header > div, .w52-row > div { padding:9px 10px; border-bottom:1px solid #262626; }
.w52-row:last-child > div { border-bottom:none; }
.w52-row.at { background:rgba(245,158,11,0.06); }
.w52-num { text-align:right; }
.w52-co { color:#A3A3A3; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.w52-badge { display:inline-block; padding:2px 7px; border-radius:999px;
  font-size:10px; font-weight:700; }
.w52-badge.at-h { background:rgba(34,197,94,0.14); color:#86EFAC; border:1px solid rgba(34,197,94,0.28); }
.w52-badge.near-h { background:rgba(34,197,94,0.07); color:#4ADE80; border:1px solid rgba(34,197,94,0.18); }
.w52-badge.at-l { background:rgba(239,68,68,0.14); color:#FCA5A5; border:1px solid rgba(239,68,68,0.28); }
.w52-badge.near-l { background:rgba(239,68,68,0.07); color:#F87171; border:1px solid rgba(239,68,68,0.18); }
.w52-badge.stale { background:rgba(245,158,11,0.12); color:#FCD34D; border:1px solid rgba(245,158,11,0.25); }
.w52-note { color:#93C5FD; font-size:10px; }
.w52-health { border:1px solid #262626; border-radius:10px; background:#141414;
  padding:10px 12px; font-family:'JetBrains Mono', monospace; font-size:11px;
  color:#A3A3A3; margin-bottom:14px; }
.w52-health b { color:#F5F5F5; font-weight:600; }
.w52-health .warn { color:#FCD34D; }
.w52-disc { color:#737373; font-size:11px; margin-top:10px; font-style:italic; }
</style>
"""

_BADGE_CLASS = {
    "AT_HIGH": ("at-h", "AT HIGH"),
    "NEAR_HIGH": ("near-h", "NEAR"),
    "AT_LOW": ("at-l", "AT LOW"),
    "NEAR_LOW": ("near-l", "NEAR"),
}


@st.cache_data(ttl=900, show_spinner=False)
def _load_52w():
    from levels_52w import scan
    return scan()


def _fmt(value, decimals=2, suffix=""):
    """Numbers only when the number is real; an em dash when it is not.

    Never substitutes 0 for a missing value -- a zero distance-from-high means
    'at the high', which is the single most significant reading on this tab.
    NaN has to be caught explicitly: it is a float, so it sails through a
    try/except and formats as the literal 'nan'."""
    from levels_52w import _finite
    clean = _finite(value)
    if clean is None:
        return "—"
    return "{:,.{p}f}{s}".format(clean, p=decimals, s=suffix)


def _health_line(data):
    scanned = data.get("scanned") or 0
    eligible = data.get("eligible") or 0
    skipped = data.get("skipped_short_history") or 0
    stale = data.get("stale_symbols") or 0

    bits = [
        "Prices as of <b>%s</b>" % html.escape(str(data.get("data_timestamp") or "unknown")),
        "%d of %d symbols have a full 52-week history" % (eligible, scanned),
    ]
    if skipped:
        bits.append("%d excluded (under 252 sessions)" % skipped)

    if data.get("session_partial"):
        bits.append(
            "<span class='warn'>session still open — volume read from the last "
            "close (%s)</span>" % html.escape(str(data.get("volume_asof") or "—")))
    if stale:
        bits.append("<span class='warn'>%d symbol(s) a session behind, marked "
                    "STALE</span>" % stale)

    return "<div class='w52-health'>%s</div>" % " &nbsp;·&nbsp; ".join(bits)


def _table(rows, is_high):
    extreme_label = "52W High" if is_high else "52W Low"
    dist_label = "From High" if is_high else "From Low"

    out = ["<div class='w52-grid'>", "<div class='w52-header'>",
           "<div>Symbol</div><div>Company</div>",
           "<div class='w52-num'>CMP</div>",
           "<div class='w52-num'>%s</div>" % extreme_label,
           "<div class='w52-num'>%s</div>" % dist_label,
           "<div class='w52-num'>Vol</div>",
           "<div>VIVEK</div><div>OUR</div><div>Band / Note</div>", "</div>"]

    for r in rows:
        band = r.get("band") or ""
        cls, text = _BADGE_CLASS.get(band, ("near-h", band))
        is_at = band.startswith("AT_")
        dist = r.get("pct_from_high") if is_high else r.get("pct_from_low")

        tail = "<span class='w52-badge %s'>%s</span>" % (cls, text)
        if r.get("stale"):
            tail += " <span class='w52-badge stale'>STALE</span>"
        if r.get("note"):
            tail += "<div class='w52-note'>%s</div>" % html.escape(str(r["note"]))

        vr = r.get("vol_ratio")
        vol_txt = "—" if vr is None else "%.1fx" % vr

        our_txt = html.escape(str(r.get("our_state") or "—"))
        our_score = r.get("our_score")
        if our_score is not None:
            our_txt += " <span class='w52-note'>%.0f</span>" % our_score

        out.append(
            "<div class='w52-row%s'>"
            "<div>%s</div><div class='w52-co' title='%s'>%s</div>"
            "<div class='w52-num'>%s</div><div class='w52-num'>%s</div>"
            "<div class='w52-num'>%s</div><div class='w52-num'>%s</div>"
            "<div>%s</div><div>%s</div><div>%s</div></div>" % (
                " at" if is_at else "",
                html.escape(str(r.get("symbol") or "")),
                html.escape(str(r.get("company") or "")),
                html.escape(str(r.get("company") or "—")),
                _fmt(r.get("close")),
                _fmt(r.get("high_52w") if is_high else r.get("low_52w")),
                _fmt(dist, 2, "%"),
                vol_txt,
                html.escape(str(r.get("vivek_state") or "—")),
                our_txt,
                tail,
            ))

    out.append("</div>")
    return "".join(out)


_SORTS = {
    "Nearest to level": "distance",
    "Volume ratio": "volume",
    "Symbol": "symbol",
    "Price": "price",
}


def _sort_rows(rows, mode, is_high):
    """Order rows for display. 'distance' puts the closest to the extreme
    first, which differs by table: the high side counts up toward zero from
    negative, the low side counts up from zero."""
    if mode == "symbol":
        return sorted(rows, key=lambda r: str(r.get("symbol") or ""))
    if mode == "volume":
        return sorted(rows, key=lambda r: -(r.get("vol_ratio") or -1))
    if mode == "price":
        return sorted(rows, key=lambda r: -(r.get("close") or -1))
    if is_high:
        return sorted(rows, key=lambda r: -(r.get("pct_from_high") if r.get("pct_from_high") is not None else -999))
    return sorted(rows, key=lambda r: (r.get("pct_from_low") if r.get("pct_from_low") is not None else 999))


def _section(data, key, is_high):
    rows = data.get(key) or []
    at_pct = data.get("at_pct", 1.0)
    near_pct = data.get("near_pct", 3.0)
    word = "high" if is_high else "low"

    c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.1, 1.3])
    with c1:
        show_at = st.checkbox("At (0–%g%%)" % at_pct, value=True,
                              key="w52_at_%s" % word)
    with c2:
        show_near = st.checkbox("Near (%g–%g%%)" % (at_pct, near_pct), value=True,
                                key="w52_near_%s" % word)
    with c3:
        surge_only = st.checkbox("Volume surge only", value=False,
                                 key="w52_surge_%s" % word)
    with c4:
        sort_label = st.selectbox("Sort by", list(_SORTS.keys()), index=0,
                                  key="w52_sort_%s" % word,
                                  label_visibility="collapsed")

    keep = []
    for r in rows:
        band = r.get("band") or ""
        if band.startswith("AT_") and not show_at:
            continue
        if band.startswith("NEAR_") and not show_near:
            continue
        if surge_only and not r.get("volume_surge"):
            continue
        keep.append(r)

    if not keep:
        st.markdown(empty_state(
            "📈" if is_high else "📉",
            "Nothing at these levels",
            "No symbol sits within %g%% of its 52-week %s under the current "
            "filters." % (near_pct, word)), unsafe_allow_html=True)
        return

    keep = _sort_rows(keep, _SORTS.get(sort_label, "distance"), is_high)
    st.markdown("<div class='w52-sub'>%d of %d shown.</div>"
                % (len(keep), len(rows)), unsafe_allow_html=True)
    st.markdown(_table(keep, is_high), unsafe_allow_html=True)


def render_52week_tab():
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown("<div class='w52-wrap'>", unsafe_allow_html=True)

    try:
        data = _load_52w()
    except Exception as exc:
        st.error("52-week scan unavailable: %s" % exc)
        st.markdown("</div>", unsafe_allow_html=True)
        return

    if data.get("error"):
        st.error("Price data unavailable — %s" % data["error"])
        st.caption("This tab reads the daily price cache. If the screener has "
                   "not run today the cache may not exist yet.")
        st.markdown("</div>", unsafe_allow_html=True)
        return

    st.markdown(_health_line(data), unsafe_allow_html=True)

    hi_tab, lo_tab = st.tabs([
        "52W High (%d)" % len(data.get("highs") or []),
        "52W Low (%d)" % len(data.get("lows") or []),
    ])
    with hi_tab:
        _section(data, "highs", True)
    with lo_tab:
        _section(data, "lows", False)

    st.markdown(
        "<div class='w52-disc'>Observational only. Proximity to a 52-week "
        "level is context, not a signal — these rows do not affect VIVEK, OUR, "
        "Conviction V2, entry decisions or the learning engine.</div>",
        unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)
