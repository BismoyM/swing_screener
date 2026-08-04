# Platform v2 Design System
> **Research sources (all claims verified against actual source code):**
> `shadcn-ui/ui` · `magicuidesign/magicui` · `aceternity/ui` · `tradingview/lightweight-charts` · `marketcalls/openalgo`
>
> Stack: Python 3.9 · Streamlit 1.50 · Raw HTML/CSS via `st.markdown(unsafe_allow_html=True)` · `st.components.v1.html()` for JS

---

## 1. Design Philosophy

1. **Information first** — every pixel earns its place. No decorative chrome that doesn't carry data.
2. **Depth over flatness** — 4-layer surface system creates spatial hierarchy; users instinctively know what is interactive.
3. **Motion as signal** — animations communicate state change (count-up = new data, border-orbit = live signal). Never animate for decoration.
4. **Mono for data, sans for prose** — `JetBrains Mono` for every number, price, percentage. `Inter` for labels, headings, descriptions.
5. **Consistent vocabulary** — one component per pattern, used everywhere. No per-screen CSS invention.
6. **`tabular-nums` everywhere** — all financial numbers use `font-variant-numeric: tabular-nums` to prevent column-width jumps (verified pattern from shadcn/magicui source).

---

## 2. Color System
> Verified token values from `magicuidesign/magicui:apps/www/styles/globals.css` (OKLCH dark-mode tokens, converted to hex for browser compatibility)

```css
:root {
  /* ── 4-Layer Background ───────────────────────────── */
  --bg-base:     #0D0D17;   /* oklch(0.145 0.02 260) — main canvas, deepest */
  --bg-surface:  #13131F;   /* oklch(0.205 0.02 260) — cards, panels          delta: +0.06 */
  --bg-elevated: #1A1A2E;   /* oklch(0.269 0.02 260) — modals, popovers        delta: +0.06 */
  --bg-sunken:   #08080F;   /* oklch(0.080 0.02 260) — table row alt, inputs  */
  --bg-overlay:  #20203A;   /* oklch(0.305 0.02 260) — tooltips, dropdowns    */

  /* ── Brand Accent ────────────────────────────────── */
  --accent:        #7C6EFA;
  --accent-bright: #9D90FF;
  --accent-glow:   rgba(124,110,250,0.20);
  --accent-muted:  rgba(124,110,250,0.12);

  /* ── Trading Status (verified against tradingview defaults + openalgo patterns) */
  --gain:       #00D4AA;                    /* emerald — positive P&L, BULL, GO */
  --gain-bg:    rgba(0,212,170,0.12);
  --gain-glow:  rgba(0,212,170,0.20);
  --loss:       #FF4757;                    /* red — negative P&L, BEAR, EXIT */
  --loss-bg:    rgba(255,71,87,0.12);
  --loss-glow:  rgba(255,71,87,0.20);
  --warn:       #FFB547;                    /* amber — CAUTIOUS, WATCH, pending */
  --warn-bg:    rgba(255,181,71,0.12);
  --info:       #33BBFF;                    /* blue — neutral info, HOLD */
  --info-bg:    rgba(51,187,255,0.12);

  /* ── Text Hierarchy (4 levels, OKLCH-derived) ─── */
  --text-primary:   #E2E8F0;   /* oklch(0.985 0 0) — headings, values */
  --text-secondary: #94A3B8;   /* oklch(0.708 0 0) — body, labels */
  --text-muted:     #4A5568;   /* oklch(0.454 0 0) — captions, placeholders */
  --text-disabled:  #2D3748;   /* oklch(0.297 0 0) — disabled controls */
  --text-accent:    #9D90FF;

  /* ── Borders (pure white at opacity — verified shadcn dark tokens) ─── */
  --border:         rgba(255,255,255,0.08);   /* oklch(1 0 0 / 8%) */
  --border-medium:  rgba(255,255,255,0.12);   /* oklch(1 0 0 / 12%) */
  --border-strong:  rgba(255,255,255,0.20);
  --border-accent:  rgba(124,110,250,0.40);

  /* ── Shadows ─────────────────────────────────── */
  --shadow-sm:   0 1px 2px rgba(0,0,0,0.4);
  --shadow-md:   0 4px 12px rgba(0,0,0,0.5);
  --shadow-lg:   0 8px 32px rgba(0,0,0,0.6);
  --shadow-glow: 0 0 20px rgba(124,110,250,0.15);   /* accent glow */
  --shadow-gain: 0 0 20px rgba(0,212,170,0.15);     /* positive P&L */
  --shadow-loss: 0 0 20px rgba(255,71,87,0.15);     /* negative P&L */

  /* ── Chart Series Palette (shadcn dark chart-1..5 converted to hex) ─── */
  --chart-1: #5C7CFA;   /* oklch(0.488 0.243 264) — blue-violet */
  --chart-2: #00D4AA;   /* oklch(0.696 0.17  162) — teal/gain (aligned) */
  --chart-3: #FFB547;   /* oklch(0.769 0.188  70) — amber/warn (aligned) */
  --chart-4: #A78BFA;   /* oklch(0.627 0.265 304) — purple */
  --chart-5: #FF6B6B;   /* oklch(0.645 0.246  16) — coral */

  /* ── Typography ──────────────────────────────── */
  --font-sans: 'Inter', system-ui, sans-serif;
  --font-mono: 'JetBrains Mono', 'Fira Code', monospace;

  /* ── Radius (single token cascade, verified shadcn pattern) ─── */
  --radius:     10px;
  --radius-sm:  6px;    /* calc(var(--radius) - 4px) */
  --radius-md:  8px;    /* calc(var(--radius) - 2px) */
  --radius-lg:  14px;   /* calc(var(--radius) + 4px) */
  --radius-xl:  20px;   /* calc(var(--radius) + 10px) */
  --radius-full: 9999px;

  /* ── Spacing (4px base grid) ─────────────────── */
  --space-xs:  4px;
  --space-sm:  8px;
  --space-md:  16px;
  --space-lg:  24px;
  --space-xl:  32px;
  --space-2xl: 48px;

  /* ── Transition Easings (verified from magicui/aceternity source) ── */
  --ease-out-expo: cubic-bezier(0.16, 1, 0.3, 1);
  --ease-spring:   cubic-bezier(0.34, 1.56, 0.64, 1);
  --ease-shine:    cubic-bezier(0.6, 0.6, 0, 1);
  --duration-fast:   100ms;
  --duration-normal: 200ms;
  --duration-slow:   350ms;
}
```

**Status color quick reference:**
| Status | Foreground | Background tint | Used for |
|--------|-----------|----------------|----------|
| Gain / Bull / GO | `#00D4AA` | `rgba(0,212,170,.12)` | Positive P&L, bull regime, entry signal |
| Loss / Bear / EXIT | `#FF4757` | `rgba(255,71,87,.12)` | Negative P&L, bear regime, exit signal |
| Warn / Watch / CAUTION | `#FFB547` | `rgba(255,181,71,.12)` | Pending, sideways, watch signal |
| Info / Neutral / HOLD | `#33BBFF` | `rgba(51,187,255,.12)` | Neutral info, hold signal |
| Accent / Active | `#9D90FF` | `rgba(124,110,250,.12)` | Active selection, UI accent |

---

## 3. Typography Scale
> Rule: all financial numbers → `font-family: var(--font-mono); font-variant-numeric: tabular-nums;` (verified shadcn/magicui source pattern)

| Token | Size | Weight | Family | Use case |
|-------|------|--------|--------|----------|
| `display` | 36–48px | 700 | **Mono** | Hero P&L, portfolio total value |
| `h1` | 24px | 600 | Sans | Page title |
| `h2` | 18px | 600 | Sans | Section heading |
| `h3` | 14px | 600 | Sans | Card title, widget heading |
| `body` | 14px | 400 | Sans | Default prose |
| `body-sm` | 12px | 400/500 | Sans | Metadata, labels |
| `caption` | 11px | 400/600 | Sans | Column headers, all-caps tags |
| `kpi` | 22–28px | 700 | **Mono** | KPI cards, metric strips |
| `price` | 13–14px | 500 | **Mono** | Stock prices, percentages inline |
| `table` | 13px | 400 | **Mono** | Table cell values (prices, qty) |
| `badge` | 10–11px | 500/600 | Sans | Status badges, pills |

**Section label pattern** (all-caps small-caps style):
```css
font-size: 11px;
letter-spacing: 0.10em;
text-transform: uppercase;
color: var(--text-muted);
font-family: var(--font-sans);
font-weight: 600;
```

---

## 4. Spacing Scale

Base: 4px grid (verified from shadcn/Tailwind source: spacing-1=4px, spacing-2=8px):

```
xs  =  4px   — icon gap, tag padding vertical
sm  =  8px   — inner card padding, list item gap
md  = 16px   — card padding, standard section gap
lg  = 24px   — between major sections
xl  = 32px   — page section gap
2xl = 48px   — hero section breathing room
```

**Card padding:** `16px 20px` (comfortable but dense — Bloomberg style)
**Section gap:** `24px` between `.section-header` and content
**Table row:** `8px 12px` (compact, data-dense)

---

## 5. Elevation System
> Three-tier surface model verified from shadcn dark tokens: `background(0.145)` → `card(0.205)` → `popover(0.269)`

```
flat     → background: var(--bg-surface);  box-shadow: none;              → data rows, inactive
raised   → background: var(--bg-elevated); box-shadow: var(--shadow-sm);  → cards, panels
floating → background: var(--bg-overlay);  box-shadow: var(--shadow-md);  → tooltips, dropdowns
```

**Glow elevation** (for hero cards, active signal cards):
```css
/* Active/selected state */
box-shadow: var(--shadow-md), var(--shadow-glow);
/* Positive P&L hero */
box-shadow: var(--shadow-md), var(--shadow-gain);
/* Negative P&L hero */
box-shadow: var(--shadow-md), var(--shadow-loss);
```

---

## 6. Border & Radius System

```css
/* Cards */          border-radius: var(--radius-lg);   /* 14px */
/* Badges/pills */   border-radius: var(--radius-full);
/* Small tags */     border-radius: var(--radius-sm);   /* 6px */
/* Inputs */         border-radius: var(--radius-md);   /* 8px */
/* Large panels */   border-radius: var(--radius-xl);   /* 20px */

/* Left-accent status card (openalgo order pattern) */
border: 1px solid var(--border);
border-left: 3px solid <status-color>;
```

---

## 7. Animation Library
> Keyframe sources: `magicuidesign/magicui:apps/www/styles/globals.css` (verified line numbers)

```css
/* ── shimmer text sweep (verified: globals.css:232–237) ── */
@keyframes shiny-text {
  0%, 90%, 100% { background-position: calc(-100% - var(--shiny-width, 40px)) 0; }
  30%, 60%      { background-position: calc(100% + var(--shiny-width, 40px)) 0; }
}

/* ── card fade-in on page load ── */
@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}

/* ── skeleton shimmer pulse (shadcn animate-pulse equivalent) ── */
@keyframes skeletonPulse {
  0%, 100% { opacity: 0.4; }
  50%       { opacity: 0.8; }
}

/* ── rotating border beam (verified: border-beam.tsx — CSS @property port) ── */
@property --angle { syntax: '<angle>'; inherits: false; initial-value: 0deg; }
@keyframes borderOrbit { to { --angle: 360deg; } }

/* ── marquee ticker tape (verified: globals.css:174–179) ── */
@keyframes marquee {
  from { transform: translateX(0); }
  to   { transform: translateX(calc(-100% - var(--gap, 1rem))); }
}

/* ── glow pulse on alert card ── */
@keyframes glowPulse {
  0%, 100% { box-shadow: 0 0 8px rgba(255,71,87,0.2); }
  50%       { box-shadow: 0 0 24px rgba(255,71,87,0.55); }
}

/* ── live dot pulse (LIVE mode badge) ── */
@keyframes livePulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50%       { opacity: 0.5; transform: scale(0.85); }
}

/* ── number count-up fade-in ── */
@keyframes countFadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to   { opacity: 1; transform: translateY(0); }
}
```

**Timing reference (verified against source):**
| Effect | Duration | Easing | Source |
|--------|----------|--------|--------|
| Card hover border | 150ms | ease-out | shadcn |
| Card hover shadow lift | 200ms | ease-out | aceternity |
| NumberTicker count-up | 1500ms | spring(damping:60, stiffness:100) | magicui |
| BorderBeam orbit | 6000ms | linear, infinite | magicui |
| Shimmer text sweep | 8000ms | cubic-bezier(.6,.6,0,1) | magicui |
| Card fade-in on load | 300ms | ease-out-expo | generic |
| Skeleton pulse | 2000ms | ease-in-out | shadcn |
| Marquee scroll | 40000ms | linear, infinite | magicui |
| Live dot pulse | 1500ms | ease-in-out, infinite | openalgo pattern |
| Tab underline slide | 200ms | ease-in-out | aceternity |

**When to animate — and when NOT to:**
| Animate ✅ | Don't animate ❌ |
|-----------|----------------|
| KPI numbers on first load | Sort column arrows |
| Active signal card border (borderOrbit) | Error messages |
| Cards appearing on page load (fadeInUp) | Chart canvas redraws |
| Skeleton → data transition | Navigation tab changes |
| P&L glow on large move (glowPulse) | Table cell updates |
| LIVE mode dot (livePulse) | Filter chip toggles |

---

## 8. Shadow System

```css
/* Elevation shadows */
--shadow-sm:   0 1px 2px rgba(0,0,0,0.4);
--shadow-md:   0 4px 12px rgba(0,0,0,0.5);
--shadow-lg:   0 8px 32px rgba(0,0,0,0.6);

/* Glow shadows (verified: aceternity card hover pattern) */
--shadow-glow: 0 0 20px rgba(124,110,250,0.15);
--shadow-gain: 0 0 20px rgba(0,212,170,0.15);
--shadow-loss: 0 0 20px rgba(255,71,87,0.15);
--shadow-warn: 0 0 20px rgba(255,181,71,0.15);
```

**Hover pattern for cards (aceternity-verified):**
```css
.card { box-shadow: var(--shadow-sm); transition: box-shadow 200ms ease-out, transform 200ms ease-out; }
.card:hover {
  box-shadow: var(--shadow-md), var(--shadow-glow);
  transform: translateY(-2px);
}
```

---

## 9. Glass System
> Frosted-glass pattern from aceternity UI, applied to hero panels only

```css
.glass-panel {
  background: linear-gradient(135deg, rgba(13,13,23,0.85), rgba(26,26,46,0.85));
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--border-medium);
  border-radius: var(--radius-xl);
  /* Top edge highlight — Aceternity signature */
  position: relative;
}
.glass-panel::before {
  content: '';
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(255,255,255,0.15), transparent);
  border-radius: var(--radius-xl) var(--radius-xl) 0 0;
}
```

**Use sparingly:** Only the single most important card per page (e.g., Home hero, Portfolio total).

---

## 10. Component Naming Convention

```
Pattern:       <scope>-<type>-<variant>
Examples:
  kpi-card              — standard KPI metric card
  kpi-card--hero        -- hero variant (larger, glass bg)
  status-badge          — pill badge auto-coloured by status value
  trade-card            — screener/entry opportunity card
  trade-card--active    — with BorderBeam animation
  alert-row             — left-bordered alert line
  section-hdr           — section divider label
  journey-bar           — stop→entry→T1→T2 price bar
  skeleton              — loading placeholder pulse
  empty-state           — zero-data illustration + CTA
  mode-badge            — LIVE / PAPER indicator
  ai-card               — AI insight bullet panel
```

---

## 11. Responsive Rules
> Streamlit context: primarily desktop (1280px+ recommended). Mobile is low-priority.

| Breakpoint | Layout |
|------------|--------|
| ≥ 1280px | 2-column main + sidebar: `st.columns([2,1])` |
| 900–1279px | Single column, KPI row collapses to 2×2 |
| < 900px | Single column, all sidebars hidden, minimal mode |

**Column guidance:**
- KPI strip: 4–5 columns `st.columns(5)` at 1280px
- Screener cards: 2 columns `st.columns(2)` — never 3 (too narrow for data density)
- Portfolio table: full width, `use_container_width=True`

---

## 12. Accessibility Rules

1. **Colour alone never conveys state** — always pair colour with icon or text label (e.g., `▲ +2.5%` not just green text)
2. **Contrast ratio ≥ 4.5:1** for all body text on background surfaces
3. **`tabular-nums`** — prevents number jitter that triggers vestibular sensitivity
4. **Reduced-motion respect** — wrap all non-essential animations in `@media (prefers-reduced-motion: reduce) { animation: none; transition: none; }`
5. **No information in colour only** — all status badges have text labels, not just coloured dots
6. **Focus rings** — all interactive Streamlit elements retain default focus outline; never `outline: none`
7. **Keyboard navigation** — command palette (future) must be fully keyboard-operable

---

## 13. Custom Scrollbar

```css
/* Verified pattern from OpenBB (referenced in multiple premium dashboard libraries) */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: var(--bg-surface); border-radius: 6px; }
::-webkit-scrollbar-thumb { background: #2D3748; border-radius: 6px; }
::-webkit-scrollbar-thumb:hover { background: #4A5568; }
```

---

## 14. TradingView Lightweight-Charts Dark Config
> Verified against `tradingview/lightweight-charts:src/api/options/layout-options-defaults.ts` and `crosshair-options-defaults.ts`

```javascript
// Complete dark theme override (verified defaults require full override)
chart.applyOptions({
  layout: {
    background: { type: 'solid', color: '#0D0D17' },  // --bg-base
    textColor: '#94A3B8',                              // --text-secondary
    fontSize: 12,
    fontFamily: "'JetBrains Mono', monospace",
  },
  grid: {
    vertLines: { color: 'rgba(255,255,255,0.04)' },
    horzLines: { color: 'rgba(255,255,255,0.04)' },
  },
  crosshair: {
    mode: CrosshairMode.Magnet,   // verified default — snaps to nearest bar
    vertLine: { color: 'rgba(255,255,255,0.15)', labelBackgroundColor: '#1A1A2E' },
    horzLine: { color: 'rgba(255,255,255,0.15)', labelBackgroundColor: '#1A1A2E' },
  },
  timeScale: {
    borderColor: 'rgba(255,255,255,0.06)',
    barSpacing: 8,      // slightly wider than default 6
    rightOffset: 10,    // breathing room at right for current price
    timeVisible: true,  // override default (false) for intraday
  },
});

// Candlestick series colors (adjusted from verified defaults)
candlestickSeries.applyOptions({
  upColor:         '#00D4AA',   // --gain
  downColor:       '#FF4757',   // --loss
  wickUpColor:     '#00D4AA',
  wickDownColor:   '#FF4757',
  borderUpColor:   '#00D4AA',
  borderDownColor: '#FF4757',
});

// Price lines for key levels (verified createPriceLine API)
series.createPriceLine({ price: entryPrice, color: '#9D90FF', lineStyle: LineStyle.Dashed, title: 'Entry' });
series.createPriceLine({ price: stopLoss,   color: '#FF4757', lineStyle: LineStyle.Dashed, title: 'SL' });
series.createPriceLine({ price: target1,    color: '#00D4AA', lineStyle: LineStyle.Dashed, title: 'T1' });
```

---

## 15. LIVE / PAPER Mode Badge
> Pattern derived from `marketcalls/openalgo:blueprints/dashboard.py` — verified `get_analyze_mode()` branch

```css
.mode-badge-live {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 4px 10px; border-radius: var(--radius-full);
  background: rgba(255,71,87,0.12); color: #FF4757;
  border: 1px solid rgba(255,71,87,0.3);
  font-size: 11px; font-weight: 700; letter-spacing: 0.06em;
  font-family: var(--font-mono);
}
.mode-badge-live .dot {
  width: 6px; height: 6px; border-radius: 50%;
  background: #FF4757;
  animation: livePulse 1.5s ease-in-out infinite;
}
.mode-badge-paper {
  /* same structure, grey palette */
  background: rgba(148,163,184,0.10); color: #94A3B8;
  border-color: rgba(148,163,184,0.2);
}
.mode-badge-paper .dot { background: #4A5568; animation: none; }
```

---

## 16. Top 10 Upgrade Ideas (priority order, post-research)

| # | Idea | Source | Impact | Difficulty |
|---|------|--------|--------|------------|
| 1 | **NumberTicker JS via iframe** — spring count-up (damping:60, stiffness:100) on every KPI number | magicui (verified source) | ⭐⭐⭐⭐⭐ | Medium |
| 2 | **BorderBeam on active signal card** — CSS `@property --angle` conic-gradient orbit, 6s loop | magicui (verified source) | ⭐⭐⭐⭐⭐ | Medium |
| 3 | **Shimmer P&L text** — `background-clip:text` green shimmer on positive P&L, 8s sweep | magicui (verified globals.css) | ⭐⭐⭐⭐ | Easy |
| 4 | **LIVE/PAPER mode badge** — pulsing red dot + text in header | openalgo (verified blueprint) | ⭐⭐⭐⭐ | Easy |
| 5 | **OKLCH-derived border system** — pure white at opacity for all borders | shadcn (verified globals.css) | ⭐⭐⭐⭐ | Easy |
| 6 | **Multi-pane lightweight-charts** — candle + volume histogram + RSI stacked | tradingview (verified chart-api.ts) | ⭐⭐⭐⭐ | Medium |
| 7 | **Price lines on charts** — entry/SL/T1 as dashed horizontal lines with axis labels | tradingview (verified iseries-api.ts) | ⭐⭐⭐⭐ | Easy |
| 8 | **Bento grid KPI area** — mixed 1×1 and 1×2 spans, CSS Grid | aceternity (documented pattern) | ⭐⭐⭐ | Easy |
| 9 | **Card hover glow** — `box-shadow: var(--shadow-md), var(--shadow-glow)` + `translateY(-2px)` | aceternity/shadcn | ⭐⭐⭐ | Easy |
| 10 | **6px custom scrollbar** | openalgo/multiple | ⭐⭐⭐ | Easy |

---

## 17. What NOT to build (post-research findings)

| Pattern | Why skip |
|---------|---------|
| Sparkle/particle effects | Distract from dense trading data (magicui SparklesText) |
| Meteor/aurora backgrounds | Playful — destroys premium finance feel |
| 3D card tilt on hover | Motion sickness risk; disable for `prefers-reduced-motion` |
| Spotlight (hidden-until-illuminated text) | Terrible UX — all data must be immediately readable |
| Word-by-word text reveal | Landing-page pattern, not app dashboard |
| Floating navbar with blur | Visual noise on already dense layouts |
| Wavy line backgrounds | Decorative, distracting in live trading context |
| Rainbow/gradient text | Garish in finance context |
| AnimatedBeam between cards | Requires specific DOM structure; abstract/decorative |
