# Platform v2 Design System
> Inspired by: shadcn/ui (components), Magic UI (animations), Aceternity UI (hero sections), TradingView Lightweight Charts (chart architecture)
> Stack: Python · Streamlit · Raw HTML/CSS via `st.markdown(unsafe_allow_html=True)`

---

## 1. Design Principles

1. **Information first** — every pixel earns its place. No decorative chrome that doesn't carry data.
2. **Depth over flatness** — 4-layer surface system creates spatial hierarchy; users instinctively know what is interactive.
3. **Motion as signal** — animations communicate state change (count-up = new data, border-orbit = live signal). Never animate for decoration.
4. **Mono for data, sans for prose** — `JetBrains Mono` for every number, price, percentage. `Inter` for labels, headings, descriptions.
5. **Consistent vocabulary** — one component per pattern, used everywhere. No per-screen CSS invention.

---

## 2. Color System

```css
:root {
  /* ── 4-Layer Background (from OpenBB depth model) ── */
  --bg-base:     #05050A;   /* main canvas — deepest */
  --bg-surface:  #0D0D17;   /* cards, panels */
  --bg-elevated: #13131F;   /* modals, popovers, command palette */
  --bg-sunken:   #030307;   /* table rows, input fields — NEW */
  --bg-overlay:  #1A1A2E;   /* dropdowns, tooltips — NEW */

  /* ── Brand Accent ── */
  --accent:        #7C6EFA;
  --accent-bright: #9D90FF;
  --accent-glow:   rgba(124,110,250,0.20);
  --accent-muted:  rgba(124,110,250,0.12);

  /* ── Trading Status ── */
  --gain:       #00D4AA;
  --gain-bg:    rgba(0,212,170,0.12);
  --gain-glow:  rgba(0,212,170,0.20);
  --loss:       #FF4757;
  --loss-bg:    rgba(255,71,87,0.12);
  --loss-glow:  rgba(255,71,87,0.20);
  --warn:       #FFB547;
  --warn-bg:    rgba(255,181,71,0.12);
  --neutral:    #4A90D9;
  --info:       #33BBFF;   /* from OpenBB --text-accent */
  --info-bg:    rgba(51,187,255,0.12);

  /* ── Text Hierarchy (4 levels) ── */
  --text-primary:   #E2E8F0;
  --text-secondary: #94A3B8;
  --text-muted:     #4A5568;
  --text-disabled:  #2D3748;
  --text-accent:    #9D90FF;

  /* ── Borders ── */
  --border:         rgba(255,255,255,0.08);
  --border-medium:  rgba(255,255,255,0.12);
  --border-strong:  rgba(255,255,255,0.20);
  --border-accent:  rgba(124,110,250,0.40);

  /* ── Elevation / Shadows ── */
  --shadow-sm:   0 1px 2px rgba(0,0,0,0.4);
  --shadow-md:   0 4px 12px rgba(0,0,0,0.5);
  --shadow-lg:   0 8px 32px rgba(0,0,0,0.6);
  --shadow-glow: 0 0 20px rgba(124,110,250,0.15);
  --shadow-gain: 0 0 20px rgba(0,212,170,0.15);
  --shadow-loss: 0 0 20px rgba(255,71,87,0.15);

  /* ── Typography ── */
  --font-sans: 'Inter', system-ui, sans-serif;
  --font-mono: 'JetBrains Mono', 'Fira Code', monospace;

  /* ── Radius Scale ── */
  --radius-sm:  6px;
  --radius-md:  10px;
  --radius-lg:  14px;
  --radius-xl:  20px;
  --radius-full: 9999px;

  /* ── Spacing Scale (4px base grid) ── */
  --space-xs:  4px;
  --space-sm:  8px;
  --space-md:  16px;
  --space-lg:  24px;
  --space-xl:  32px;
  --space-2xl: 48px;

  /* ── Transition Easings ── */
  --ease-out-expo: cubic-bezier(0.16, 1, 0.3, 1);
  --ease-spring:   cubic-bezier(0.34, 1.56, 0.64, 1);
  --ease-shine:    cubic-bezier(0.6, 0.6, 0, 1);
  --duration-fast:   100ms;
  --duration-normal: 200ms;
  --duration-slow:   350ms;
}
```

**Status color quick reference:**
| Status | Foreground | Background tint |
|--------|-----------|----------------|
| Gain / Bull / GO | `#00D4AA` | `rgba(0,212,170,.12)` |
| Loss / Bear / EXIT | `#FF4757` | `rgba(255,71,87,.12)` |
| Warn / Watch / CAUTION | `#FFB547` | `rgba(255,181,71,.12)` |
| Info / Neutral / HOLD | `#33BBFF` | `rgba(51,187,255,.12)` |
| Accent / Active | `#9D90FF` | `rgba(124,110,250,.12)` |

---

## 3. Typography Scale

| Token | Size | Weight | Family | Use case |
|-------|------|--------|--------|----------|
| `display` | 36px | 700 | Sans | Hero section values |
| `h1` | 24px | 600 | Sans | Page title |
| `h2` | 18px | 600 | Sans | Section heading |
| `h3` | 14px | 600 | Sans | Card title |
| `body` | 14px | 400 | Sans | Default prose |
| `body-sm` | 12px | 400/500 | Sans | Metadata, labels |
| `caption` | 11px | 400 | Sans | Column headers, all-caps tags |
| `kpi` | 28px | 700 | **Mono** | Portfolio value, major KPIs |
| `kpi-sm` | 18px | 600 | **Mono** | Secondary KPI cards |
| `price` | 14px | 500 | **Mono** | Stock prices inline |
| `table` | 13px | 400 | **Mono** | Table cell values |

**Rules:**
- All financial numbers → `font-family: var(--font-mono); font-variant-numeric: tabular-nums;`
- Section labels → `font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-muted);`
- Never use raw `<h1>–<h6>` tags in Streamlit — use `.text-h2` CSS class injection

---

## 4. Spacing Scale

Base: 4px grid. Named tokens:

```
xs  =  4px   — icon gap, tag padding vertical
sm  =  8px   — inner card padding, list gap
md  = 16px   — card padding, section gap
lg  = 24px   — between major sections
xl  = 32px   — page section gap
2xl = 48px   — hero section breathing room
```

**Card padding:** `16px 20px` (md horizontal, close to sm vertical feels tight and dense — Bloomberg style)
**Section gap:** `24px` between `.section-header` and content

---

## 5. Elevation System

Three levels:
```
flat     → background: var(--bg-surface); box-shadow: none;                  → data rows, inactive items
raised   → background: var(--bg-elevated); box-shadow: var(--shadow-sm);    → cards, panels
floating → background: var(--bg-overlay); box-shadow: var(--shadow-md);     → tooltips, dropdowns, command palette
```

Special: **glow elevation** — for hero cards and active signal cards:
```css
box-shadow: var(--shadow-md), var(--shadow-glow);  /* md + accent glow */
box-shadow: var(--shadow-md), var(--shadow-gain);  /* positive P&L */
box-shadow: var(--shadow-md), var(--shadow-loss);  /* negative P&L */
```

---

## 6. Animation Library

Add these `@keyframes` to the global CSS block in `dashboard.py`:

```css
/* ── shimmer text sweep (MagicUI AnimatedShinyText) ── */
@keyframes shine {
  from { background-position: -200px 0; }
  to   { background-position: calc(200px + 100%) 0; }
}

/* ── card fade-in on load ── */
@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}

/* ── skeleton pulse (loading state) ── */
@keyframes skeletonPulse {
  0%, 100% { opacity: 0.4; }
  50%       { opacity: 0.8; }
}

/* ── rotating border beam (MagicUI BorderBeam — CSS-only) ── */
@property --angle { syntax: '<angle>'; inherits: false; initial-value: 0deg; }
@keyframes borderOrbit { to { --angle: 360deg; } }

/* ── number count-up reveal ── */
@keyframes countFadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to   { opacity: 1; transform: translateY(0); }
}

/* ── glow pulse on alert ── */
@keyframes glowPulse {
  0%, 100% { box-shadow: 0 0 8px rgba(255,71,87,0.2); }
  50%       { box-shadow: 0 0 20px rgba(255,71,87,0.5); }
}

/* ── gradient sweep (animated gradient backgrounds) ── */
@keyframes gradientSweep {
  0%   { background-position: 0% 50%; }
  50%  { background-position: 100% 50%; }
  100% { background-position: 0% 50%; }
}
```

**When to animate — and when NOT to:**

| Animate ✅ | Don't animate ❌ |
|-----------|----------------|
| KPI numbers on first load (countFadeIn) | Sort column arrows |
| Active signal card border (borderOrbit) | Error messages |
| Cards appearing on page load (fadeInUp) | Chart canvas redraws |
| Skeleton → data transition | Navigation tab changes |
| P&L glow on large move (glowPulse) | Table cell updates mid-stream |

**Timing reference:**
| Effect | Duration | Easing |
|--------|----------|--------|
| Count-up KPI | 800ms | `var(--ease-out-expo)` |
| Card fade-in | 300ms | `var(--ease-out-expo)` |
| Border orbit | 4s loop | `linear` |
| Skeleton pulse | 1.5s loop | `ease-in-out` |
| Glow pulse | 2s loop | `ease-in-out` |
| Hover transition | 150ms | `ease` |

---

## 7. Border & Radius System

```css
/* Cards */          border-radius: var(--radius-lg);   /* 14px */
/* Badges/pills */   border-radius: var(--radius-full);  /* pill */
/* Small tags */     border-radius: var(--radius-sm);   /* 6px */
/* Inputs */         border-radius: var(--radius-md);   /* 10px */
/* Large panels */   border-radius: var(--radius-xl);   /* 20px */

/* Signal/status card — left accent border */
border: 1px solid var(--border);
border-left: 3px solid <status-color>;
```

---

## 8. Icon Set (Unicode / Emoji)

| Context | Icon |
|---------|------|
| Bull / BULL | 🐂 or `▲` |
| Bear / BEAR | 🐻 or `▼` |
| Gain / positive | `▲` `+` or 🟢 |
| Loss / negative | `▼` `-` or 🔴 |
| Warning / CAUTION | ⚠️ or 🟡 |
| EXIT signal | 🚨 |
| HOLD | 🔒 |
| ADD / accumulate | ➕ |
| WATCH | 👁 |
| Best performer | 🏆 |
| Weakest | 📉 |
| Target hit | 🎯 |
| Near stop | ⛔ |
| IPO | 🆕 |
| Calendar / date | 📅 |
| AI summary | 🤖 |
| Rotation | 🔄 |
| Cash | 💰 |
| Sector | 🏭 |
| Live / online | 🟢 (dot) |

---

## 9. Custom Scrollbar (from OpenBB)

```css
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: #0D0D17; border-radius: 6px; }
::-webkit-scrollbar-thumb { background: #2D3748; border-radius: 6px; }
::-webkit-scrollbar-thumb:hover { background: #4A5568; }
```

---

## 10. Top 10 Upgrade Ideas (priority order)

| # | Idea | Source | Impact |
|---|------|--------|--------|
| 1 | **Spring count-up on KPI numbers** — JS snippet via `st.components.v1.html()` | MagicUI NumberTicker | ⭐⭐⭐⭐⭐ |
| 2 | **BorderBeam on active signal cards** — CSS `@property --angle` conic-gradient orbit | MagicUI | ⭐⭐⭐⭐⭐ |
| 3 | **4-layer surface system** — add `--bg-sunken` to table rows + inputs | OpenBB | ⭐⭐⭐⭐ |
| 4 | **Shimmer loading skeleton** — replace spinners with pulse skeletons | MagicUI | ⭐⭐⭐⭐ |
| 5 | **Glass card variant** — `backdrop-filter: blur(12px)` hero cards | Aceternity UI | ⭐⭐⭐⭐ |
| 6 | **6px custom scrollbar** — thin, dark, barely-there | OpenBB | ⭐⭐⭐ |
| 7 | **Row-reveal action buttons** — `opacity:0 → 1` on hover for table actions | OpenBB | ⭐⭐⭐ |
| 8 | **Gain/loss glow shadow** — `box-shadow: 0 0 20px rgba(0,212,170,.2)` on P&L cards | Aceternity UI | ⭐⭐⭐ |
| 9 | **Animated gradient text** — background-clip:text sweep for hero values | MagicUI | ⭐⭐⭐ |
| 10 | **fadeInUp card entry** — cards animate in on page load (300ms, staggered) | shadcn/ui | ⭐⭐⭐ |

