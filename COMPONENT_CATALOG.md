# Component Catalog — Platform v2
> All components are Python f-string templates for `st.markdown(..., unsafe_allow_html=True)`
> CSS classes defined here must be added to the global CSS block in `dashboard.py`
> Never invent new CSS per sprint — use or extend a catalog component.

---

## How to use

```python
# 1. Define CSS in global block (once, at top of dashboard.py)
# 2. Call helper function anywhere in the dashboard
st.markdown(_score_ring(score=87, size=54), unsafe_allow_html=True)
st.markdown(_metric_card("Win Rate", "72%", "+3% vs last month", "gain"), unsafe_allow_html=True)
```

---

## Component 1: ScoreRing

**Purpose:** SVG circle ring showing 0–100 score with color-coded fill.

**Variants:** `green` (≥70), `amber` (50–69), `red` (<50), `gray` (no data)

**Props:** `score: int`, `size: int = 54`, `label: str = ""`

**States:** default, loading (gray ring)

**Used in:** Home (hero, 96px), Screener cards (54px), Entry cards (44px), Portfolio (44px)

**CSS classes:** `.score-ring`

```python
def _score_ring(score: int, size: int = 54, label: str = "") -> str:
    r = size * 0.35
    cx = cy = size / 2
    circ = 2 * 3.14159 * r
    offset = circ * (1 - score / 100)
    color = "#00D4AA" if score >= 70 else ("#FFB547" if score >= 50 else "#FF4757")
    stroke_w = max(3, size * 0.09)
    font_sz = max(10, int(size * 0.28))
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" style="flex-shrink:0;">'
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" '
        f'stroke="rgba(255,255,255,0.08)" stroke-width="{stroke_w}"/>'
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" '
        f'stroke="{color}" stroke-width="{stroke_w}" stroke-linecap="round" '
        f'stroke-dasharray="{circ:.1f}" stroke-dashoffset="{offset:.1f}" '
        f'transform="rotate(-90 {cx} {cy})"/>'
        f'<text x="{cx}" y="{cy}" text-anchor="middle" dominant-baseline="central" '
        f'fill="{color}" font-family="JetBrains Mono,monospace" '
        f'font-size="{font_sz}" font-weight="700">{score}</text>'
        f'{"<text x=" + str(cx) + " y=" + str(size-2) + " text-anchor=middle fill=rgba(255,255,255,.4) font-family=Inter font-size=8>" + label + "</text>" if label else ""}'
        f'</svg>'
    )
```

---

## Component 2: MetricCard

**Purpose:** Single KPI: label + large value + optional sub-label + optional trend arrow.

**Variants:** `neutral`, `gain`, `loss`, `warn`, `accent`

**Props:** `label: str`, `value: str`, `sub: str = ""`, `variant: str = "neutral"`, `glow: bool = False`

**States:** default, loading (skeleton pulse)

**Used in:** KPI strips on Home, Portfolio hero, Paper Trading header

**CSS classes:** `.metric-card`, `.mc-label`, `.mc-value`, `.mc-sub`

```python
def _metric_card(label: str, value: str, sub: str = "", variant: str = "neutral", glow: bool = False) -> str:
    colors = {
        "gain":    "#00D4AA", "loss": "#FF4757",
        "warn":    "#FFB547", "accent": "#9D90FF", "neutral": "#E2E8F0",
    }
    clr = colors.get(variant, "#E2E8F0")
    glow_css = f"box-shadow:0 0 20px rgba({{'gain':'0,212,170','loss':'255,71,87','warn':'255,181,71','accent':'124,110,250'}.get(variant,'124,110,250')},.15);" if glow else ""
    return (
        f'<div style="background:var(--bg-elevated);border:1px solid var(--border);border-radius:12px;'
        f'padding:16px 20px;{glow_css}">'
        f'<div style="font-size:10px;letter-spacing:.1em;text-transform:uppercase;'
        f'color:var(--text-muted);font-family:Inter,sans-serif;margin-bottom:6px;">{label}</div>'
        f'<div style="font-size:22px;font-weight:700;font-family:JetBrains Mono,monospace;'
        f'color:{clr};font-variant-numeric:tabular-nums;">{value}</div>'
        + (f'<div style="font-size:11px;color:var(--text-muted);margin-top:4px;">{sub}</div>' if sub else "")
        + f'</div>'
    )
```

---

## Component 3: SectionHeader

**Purpose:** Thin all-caps section label with optional count badge and right-side action link.

**Props:** `title: str`, `count: int = None`, `action: str = ""`

**Used in:** All tabs — between major content blocks

**CSS classes:** `.section-hdr`

```python
def _section_header(title: str, count: int = None, action: str = "") -> str:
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
        f'color:var(--text-muted);font-family:Inter,sans-serif;font-weight:600;">'
        f'{title}{count_html}</div>'
        f'{action_html}</div>'
    )
```

---

## Component 4: StatusBadge

**Purpose:** Pill badge for categorical status. Auto-colors by value.

**Variants:** `BULL`/`GO`/`ADD`/`HOLD`/`WATCH`/`EXIT`/`BEAR`/`CAUTION`/`NO_GO`

**Props:** `text: str`, `override_color: str = None`

**Used in:** Everywhere — regime strip, signal cards, holdings, entry screen

```python
def _status_badge(text: str, override_color: str = None) -> str:
    t = text.upper()
    palette = {
        "BULL": ("#00D4AA", "rgba(0,212,170,.15)"),
        "GO":   ("#00D4AA", "rgba(0,212,170,.15)"),
        "ADD":  ("#00D4AA", "rgba(0,212,170,.15)"),
        "BEAR": ("#FF4757", "rgba(255,71,87,.15)"),
        "EXIT": ("#FF4757", "rgba(255,71,87,.15)"),
        "NO_GO":("#FF4757", "rgba(255,71,87,.15)"),
        "WARN": ("#FFB547", "rgba(255,181,71,.15)"),
        "WATCH":("#FFB547", "rgba(255,181,71,.15)"),
        "CAUTION":("#FFB547","rgba(255,181,71,.15)"),
        "HOLD": ("#33BBFF", "rgba(51,187,255,.15)"),
        "SIDEWAYS":("#33BBFF","rgba(51,187,255,.15)"),
    }
    fg, bg = palette.get(t, ("#94A3B8", "rgba(148,163,184,.12)"))
    if override_color:
        fg = override_color
        bg = override_color + "26"
    return (
        f'<span style="display:inline-block;font-size:10px;font-weight:600;'
        f'letter-spacing:.05em;padding:3px 9px;border-radius:999px;'
        f'background:{bg};color:{fg};border:1px solid {fg}40;'
        f'font-family:Inter,sans-serif;">{text}</span>'
    )
```

---

## Component 5: JourneyBar

**Purpose:** Horizontal 5-zone price journey: SL → Entry → CMP → T1 → T2.
Shows current price position relative to stop and targets.

**Props:** `stop`, `entry`, `cmp`, `t1`, `t2=None`

**Used in:** Screener cards, Entry cards, Portfolio position cards

**CSS classes:** `.journey-bar`

```python
def _journey_bar(stop: float, entry: float, cmp: float, t1: float, t2: float = None) -> str:
    lo = stop * 0.995
    hi = (t2 or t1) * 1.005
    rng = hi - lo or 1

    def pct(p):
        return max(2, min(98, int((p - lo) / rng * 100)))

    sl_x = pct(stop); en_x = pct(entry); t1_x = pct(t1)
    t2_x = pct(t2) if t2 else None; cm_x = pct(cmp)
    cmp_clr = "#00D4AA" if cmp >= entry else "#FF4757"

    zones = (
        f'<div style="position:absolute;left:0;width:{sl_x}%;height:100%;'
        f'background:rgba(255,71,87,.15);border-radius:4px 0 0 4px;"></div>'
        f'<div style="position:absolute;left:{sl_x}%;width:{en_x - sl_x}%;height:100%;'
        f'background:rgba(255,181,71,.10);"></div>'
        f'<div style="position:absolute;left:{en_x}%;width:{t1_x - en_x}%;height:100%;'
        f'background:rgba(0,212,170,.10);"></div>'
    )
    if t2_x:
        zones += (f'<div style="position:absolute;left:{t1_x}%;width:{t2_x - t1_x}%;height:100%;'
                  f'background:rgba(0,212,170,.18);border-radius:0 4px 4px 0;"></div>')

    labels = (
        f'<div style="display:flex;justify-content:space-between;font-size:9px;'
        f'color:var(--text-muted);margin-bottom:3px;font-family:JetBrains Mono,monospace;">'
        f'<span style="color:#FF4757;">SL &#8377;{stop:,.0f}</span>'
        f'<span style="color:var(--accent-bright);">E &#8377;{entry:,.0f}</span>'
        f'<span style="color:#00D4AA;">T1 &#8377;{t1:,.0f}</span>'
        + (f'<span style="color:#00FFCC;">T2 &#8377;{t2:,.0f}</span>' if t2 else "")
        + f'</div>'
    )

    bar = (
        f'<div style="position:relative;height:8px;background:rgba(255,255,255,.05);'
        f'border-radius:4px;overflow:hidden;">'
        + zones
        + f'<div style="position:absolute;left:{cm_x}%;top:50%;'
        f'transform:translate(-50%,-50%);width:12px;height:12px;'
        f'background:{cmp_clr};border-radius:50%;border:2px solid var(--bg-base);'
        f'z-index:2;"></div>'
        f'</div>'
    )

    return labels + bar
```

---

## Component 6: IntelligenceAlert

**Purpose:** Left-bordered alert row showing actionable intelligence (best performer, exit signals, concentration warnings).

**Variants:** `gain`, `loss`, `warn`, `info`

**Props:** `title: str`, `value: str`, `variant: str = "info"`

**Used in:** Portfolio sidebar, Home right panel, Paper Trading risk panel

```python
def _alert_row(title: str, value: str, variant: str = "info") -> str:
    colors = {"gain":"#00D4AA","loss":"#FF4757","warn":"#FFB547","info":"#33BBFF"}
    clr = colors.get(variant, "#33BBFF")
    return (
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;'
        f'padding:9px 12px;background:var(--bg-elevated);border:1px solid var(--border);'
        f'border-left:3px solid {clr};border-radius:8px;margin-bottom:6px;">'
        f'<div style="font-size:11px;font-weight:600;color:var(--text-secondary);">{title}</div>'
        f'<div style="font-size:11px;color:{clr};font-family:JetBrains Mono,monospace;'
        f'text-align:right;max-width:55%;">{value}</div>'
        f'</div>'
    )
```

---

## Component 7: GlassPanel (Aceternity UI inspired)

**Purpose:** Frosted-glass hero container with gradient border glow. Used for the most important card on a page.

**Props:** `content_html: str`, `glow_color: str = "var(--accent-glow)"`

**Used in:** Home hero opportunity card, Portfolio total value hero

**CSS classes:** `.glass-panel`

```python
def _glass_panel(content_html: str, glow_color: str = "rgba(124,110,250,0.20)") -> str:
    return (
        f'<div style="position:relative;background:linear-gradient(135deg,var(--bg-surface),var(--bg-elevated));'
        f'border:1px solid var(--border-medium);border-radius:var(--radius-xl);'
        f'padding:24px;overflow:hidden;'
        f'box-shadow:0 8px 32px rgba(0,0,0,0.6),0 0 40px {glow_color};">'
        f'<div style="position:absolute;top:0;left:0;right:0;height:1px;'
        f'background:linear-gradient(90deg,transparent,rgba(255,255,255,.15),transparent);"></div>'
        + content_html
        + f'</div>'
    )
```

---

## Component 8: ActiveSignalCard (with BorderBeam)

**Purpose:** Trade card with animated border orbit — visually distinguishes live-actionable signals.

**Requires:** `@property --angle` and `@keyframes borderOrbit` in global CSS.

**CSS classes:** `.signal-card-active`

Global CSS to add:
```css
@property --angle { syntax: '<angle>'; inherits: false; initial-value: 0deg; }
@keyframes borderOrbit { to { --angle: 360deg; } }
.signal-card-active {
  border: 1px solid transparent !important;
  background:
    linear-gradient(var(--bg-elevated), var(--bg-elevated)) padding-box,
    conic-gradient(from var(--angle), transparent 30%, #FFB547, #7C6EFA, transparent 70%) border-box;
  animation: borderOrbit 4s linear infinite;
}
```

---

## Component 9: KPIStrip

**Purpose:** Horizontal row of N evenly-spaced metric cells. Used at top of major tabs.

**Props:** `cells: list[tuple[str, str, str]]` — each tuple is `(label, value, sub)`

**Used in:** Home command strip, Portfolio hero, Paper Trading header

```python
def _kpi_strip(cells: list, highlight_idx: int = None) -> str:
    items = ""
    for i, cell in enumerate(cells):
        label, value, sub = cell[0], cell[1], (cell[2] if len(cell) > 2 else "")
        border_left = "border-left:1px solid var(--border);" if i > 0 else ""
        items += (
            f'<div style="flex:1;padding:10px 16px;text-align:center;{border_left}">'
            f'<div style="font-size:10px;letter-spacing:.08em;text-transform:uppercase;'
            f'color:var(--text-muted);margin-bottom:4px;">{label}</div>'
            f'<div style="font-size:16px;font-weight:700;font-family:JetBrains Mono,monospace;">{value}</div>'
            + (f'<div style="font-size:10px;color:var(--text-muted);margin-top:2px;">{sub}</div>' if sub else "")
            + f'</div>'
        )
    return (
        f'<div style="display:flex;background:var(--bg-surface);'
        f'border:1px solid var(--border);border-radius:10px;overflow:hidden;margin-bottom:20px;">'
        + items + f'</div>'
    )
```

---

## Component 10: SparklineInline

**Purpose:** Tiny inline SVG line chart (no axes), 80×24px. Stroke color based on trend.

**Props:** `prices: list[float]`, `width: int = 80`, `height: int = 24`

**Used in:** Screener cards, Holdings cards, Watchlist rows

```python
def _sparkline(prices: list, width: int = 80, height: int = 24) -> str:
    if not prices or len(prices) < 2:
        return f'<svg width="{width}" height="{height}"></svg>'
    mn, mx = min(prices), max(prices)
    rng = (mx - mn) or 1
    pad = 2
    pts = []
    for i, p in enumerate(prices):
        x = pad + (i / (len(prices) - 1)) * (width - 2 * pad)
        y = (height - pad) - ((p - mn) / rng) * (height - 2 * pad)
        pts.append(f"{x:.1f},{y:.1f}")
    color = "#00D4AA" if prices[-1] >= prices[0] else "#FF4757"
    polyline = " ".join(pts)
    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'style="overflow:visible;">'
        f'<polyline points="{polyline}" fill="none" stroke="{color}" '
        f'stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>'
        f'</svg>'
    )
```

---

## Component 11: EmptyState

**Purpose:** Centered illustration + heading + subtext for empty data states.

**Props:** `icon: str`, `title: str`, `subtitle: str`, `cta: str = ""`

**Used in:** Empty portfolio, no screener results, no open trades

```python
def _empty_state(icon: str, title: str, subtitle: str, cta: str = "") -> str:
    cta_html = (
        f'<div style="margin-top:12px;display:inline-block;padding:8px 20px;'
        f'background:var(--accent-muted);color:var(--accent-bright);border:1px solid var(--border-accent);'
        f'border-radius:8px;font-size:12px;font-weight:600;">{cta}</div>'
    ) if cta else ""
    return (
        f'<div style="text-align:center;padding:40px 20px;color:var(--text-muted);">'
        f'<div style="font-size:36px;margin-bottom:12px;">{icon}</div>'
        f'<div style="font-size:15px;font-weight:600;color:var(--text-secondary);margin-bottom:6px;">{title}</div>'
        f'<div style="font-size:12px;">{subtitle}</div>'
        + cta_html + f'</div>'
    )
```

---

## Component 12: AIInsightCard

**Purpose:** Dark card with bullet-point AI-generated insights.

**Props:** `bullets: list[str]`, `positive: list[str] = []`, `warnings: list[str] = []`

**Used in:** Home AI brief, Portfolio intelligence, Entry AI decision

```python
def _ai_card(positive: list, warnings: list) -> str:
    rows = ""
    for b in positive:
        rows += f'<div style="padding:3px 0;font-size:12px;color:var(--text-secondary);">✓ {b}</div>'
    for w in warnings:
        rows += f'<div style="padding:3px 0;font-size:12px;color:var(--warn);">⚠ {w}</div>'
    return (
        f'<div style="background:var(--bg-sunken);border:1px solid var(--border);'
        f'border-radius:10px;padding:14px 16px;">'
        f'<div style="font-size:10px;letter-spacing:.1em;text-transform:uppercase;'
        f'color:var(--text-muted);margin-bottom:10px;">AI Analysis</div>'
        + rows + f'</div>'
    )
```

---

## Component 13: SectorBar

**Purpose:** Horizontal bar chart showing sector allocation as % of portfolio.

**Props:** `allocations: dict[str, float]` — `{sector_name: amount}`

**Used in:** Portfolio analytics sidebar

```python
def _sector_bars(allocations: dict) -> str:
    total = sum(allocations.values()) or 1
    colors = ["#7C6EFA","#00D4AA","#FFB547","#FF4757","#4ECDC4","#A8E063","#FF6B6B","#C44DFF"]
    html = ""
    for i, (sec, val) in enumerate(sorted(allocations.items(), key=lambda x: -x[1])):
        pct = val / total * 100
        clr = colors[i % len(colors)]
        html += (
            f'<div style="margin-bottom:8px;">'
            f'<div style="display:flex;justify-content:space-between;font-size:11px;margin-bottom:3px;">'
            f'<span style="color:var(--text-secondary);">{sec}</span>'
            f'<span style="color:var(--text-muted);font-family:JetBrains Mono,monospace;">{pct:.1f}%</span>'
            f'</div>'
            f'<div style="height:5px;background:rgba(255,255,255,.06);border-radius:3px;">'
            f'<div style="height:100%;width:{pct:.1f}%;background:{clr};border-radius:3px;opacity:.85;"></div>'
            f'</div></div>'
        )
    return html
```

---

## Component 14: FilterChip

**Purpose:** Selectable pill for filter rows. Active state uses accent color.

**Props:** `label: str`, `active: bool = False`, `count: int = None`

**Used in:** Screener filter chips (future), Entry status filters

```python
def _filter_chip(label: str, active: bool = False, count: int = None) -> str:
    bg  = "var(--accent-muted)" if active else "var(--bg-elevated)"
    clr = "var(--accent-bright)" if active else "var(--text-secondary)"
    bdr = "var(--border-accent)" if active else "var(--border)"
    cnt = f' <span style="opacity:.7;">({count})</span>' if count is not None else ""
    return (
        f'<span style="display:inline-block;padding:4px 12px;border-radius:999px;'
        f'background:{bg};color:{clr};border:1px solid {bdr};'
        f'font-size:11px;font-weight:{"600" if active else "400"};cursor:pointer;'
        f'font-family:Inter,sans-serif;margin-right:6px;">{label}{cnt}</span>'
    )
```

---

## Component 15: Skeleton (Loading State)

**Purpose:** Animated pulse placeholder while data loads.

**Requires:** `@keyframes skeletonPulse` in global CSS.

**Props:** `width: str = "100%"`, `height: str = "20px"`, `radius: str = "6px"`

**Used in:** All tabs during cache miss / first load

Global CSS:
```css
@keyframes skeletonPulse {
  0%, 100% { opacity: 0.4; }
  50%       { opacity: 0.8; }
}
.skeleton {
  background: linear-gradient(90deg, var(--bg-elevated), var(--bg-overlay), var(--bg-elevated));
  background-size: 200% 100%;
  animation: skeletonPulse 1.5s ease-in-out infinite;
}
```

```python
def _skeleton(width: str = "100%", height: str = "20px", radius: str = "6px") -> str:
    return (
        f'<div class="skeleton" style="width:{width};height:{height};'
        f'border-radius:{radius};margin-bottom:8px;"></div>'
    )
```

---

## Usage Map

| Component | Home | Screener | Entry | Portfolio | Paper | Journal |
|-----------|:----:|:--------:|:-----:|:---------:|:-----:|:-------:|
| ScoreRing | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| MetricCard | ✅ | — | ✅ | ✅ | ✅ | ✅ |
| SectionHeader | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| StatusBadge | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| JourneyBar | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| IntelligenceAlert | ✅ | — | — | ✅ | ✅ | — |
| GlassPanel | ✅ | — | — | ✅ | — | — |
| ActiveSignalCard | — | ✅ | ✅ | — | ✅ | — |
| KPIStrip | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| SparklineInline | ✅ | ✅ | — | ✅ | — | — |
| EmptyState | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| AIInsightCard | ✅ | — | ✅ | ✅ | — | — |
| SectorBar | — | — | — | ✅ | — | — |
| FilterChip | — | ✅ | ✅ | — | ✅ | — |
| Skeleton | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

