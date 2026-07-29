# UI_REVIEW.md — dashboard.py Product/Design Review

_Reviewed `dashboard.py` (2116 lines, Streamlit 1.50.0) as a product designer + front-end reviewer. Line numbers are anchors. No code was modified._

Design system: dark theme, custom CSS. Tokens — `--amber #F59E0B` (accent), `--base #0C0C0C` (page), `--surf #141414` (card), `--bord #262626` (border), JetBrains Mono (data), DM Sans (prose). Helpers: `_section()`, `_spacer(h=24)`, `_badge(text, kind)`, `_verdict_badge()`, `_inr()`, `_pct()`, `_age()`.

Navigation: 8 top-level tabs — **Home · Market · Screener · Entry · Portfolio · Journal · IPO · System** (`684-688`); sidebar collapsed (`32-37`).

---

## 1. Spacing consistency
- `_spacer()` is used between most major blocks and is broadly consistent (dozens of call sites: 712, 749, 766, 805, 838, 858, 905, 937, 990, 1018, 1186, 1215, 1295, ...).
- **Issue:** the **IPO** and **System** tabs use noticeably less separation than Home/Portfolio, so those pages feel denser. **Fix:** add `_spacer()` between IPO tracker / recent-listings and between System sub-panels.
- **Issue:** a few sections call `_spacer()` before *and* after `_section()`, others only before — minor rhythm inconsistency. **Fix:** standardize on "`_spacer()` then `_section()`".

## 2. Section hierarchy
- `_section()` amber headers are used consistently across all 8 tabs (`620-621` + many). Good, single-level hierarchy is clear.
- **Issue:** there is only one heading level — long tabs (Home 693-879, Portfolio 1373-1593, Journal 1599-1859) would benefit from a lighter sub-heading style for nested groups. Currently everything is either a full `_section()` or inline bold, which flattens hierarchy.

## 3. Badge usage
- Kinds used: `ok/warn/bad/watch/zone/skip/neutral` — valid and mostly consistent with the CSS classes (`333-351`, `586-599`).
- **Issue:** `_badge(..., "buy")` is referenced but the CSS only styles a subset; verify `.badge-buy` exists or it renders unstyled. **Fix:** ensure every kind passed has a matching `.badge-*` rule.
- **Issue:** `_verdict_badge()` is defined (`589-599`) but **never called** — dead. Either adopt it for verdict rendering (Entry/Portfolio) for consistency, or remove.

## 4. Color palette adherence
- Token usage is strong across CSS and inline styles (`40-71`, `301-320`, `633-635`).
- **Issue:** raw hex values remain inline in a few Plotly/inline-style spots (`344-350`, `395-398`, `1655`, `1668`, `1812`) instead of referencing tokens. **Fix:** centralize chart colors in `_plotly_layout()` and reuse the token palette.
- Dead CSS classes `.verdict-go/.verdict-caution/.verdict-nogo` (`395-398`) are unused — remove.

## 5. Typography
- JetBrains Mono for numeric/data and DM Sans for prose is applied consistently via CSS + inline styles (`40-71`, `129-151`, `301-307`, `311-320`). Good.
- **Issue:** several dense metric rows use small font sizes (11px) that are hard to read and compound on mobile (see §13).

## 6. Table formatting
- `st.dataframe(..., use_container_width=True, hide_index=True)` is used consistently (951, 986, 1423, 1492, 1667, 1690, 1712, 2080). Good baseline.
- **Strength:** columns are string-formatted before DataFrame creation, avoiding pyarrow mixed-type crashes (also enforced by `test_dashboard.py`).
- **Issue:** number alignment/format differs between tables (some show raw floats, some pre-formatted `_inr`/`_pct` strings). **Fix:** run all monetary/percent columns through `_inr`/`_pct` for a uniform look.

## 7. Empty-state handling
- Most tabs show `st.info()` / `st.warning()` on empty data (955-958, 1363-1367, 1668-1695, 1858-1860, 1962-1963, 2092-2097). Good.
- **Issue:** verify **Screener** (no opportunities), **Entry** EXPIRED/SKIP groups, and **IPO** (no open IPOs) all render an explicit empty message rather than a blank gap. Some branches only render when the list is truthy, leaving silent whitespace.

## 8. Error-state handling
- Loaders are wrapped in `try/except` per tab (641-646, 697-702, 738-766, 938-988, 1035-1042, 1148-1152, 1378-1382, 1446-1450, 1600-1604, 1868-1872, 2025-2029). Strong coverage — a failing loader shows a message instead of a stack trace.
- **Issue:** `ipo.get_ipo_data()` returns an `error` key that the IPO tab should surface explicitly (REPORT_PARITY §7) rather than relying on the generic try/except.

## 9. Loading states
- `st.spinner` used for market/home/screener-run (641-646, 697-702, 1028-1033). Good for the expensive fan-out loaders.
- **Issue:** Entry, Portfolio(EOD), Weekly, Holdings loaders also make network calls but render without a spinner — first paint can appear frozen. **Fix:** wrap each `_load_*` call in `st.spinner("Loading ...")`.

## 10. Chart consistency
- A shared `_plotly_layout()` (`601-610`) is reused, but some charts add inline overrides (978-986, 1644-1667, 1809-1817). **Fix:** push all styling into `_plotly_layout()` so every chart shares axes/grid/font.
- **Strength:** all charts use `use_container_width=True` (no deprecated `width="stretch"`).

## 11. Navigation / sidebar
- Single-level `st.tabs` with the sidebar collapsed. Clean for desktop.
- **Issue:** 8 tabs in one row can overflow/scroll horizontally on narrow viewports; there is no in-page anchor nav for the very long tabs. Consider grouping (e.g. "Daily" vs "Review" vs "System") or using the sidebar for primary nav.

## 12. Missing pages/panels vs email reports
From REPORT_PARITY.md, the dashboard omits content that the emails include:
- Pre-market **checklist** (Home)
- **Economic calendar**, **sector rotation**, **watchlist movers**, **earnings calendar**, **near-misses** (Screener)
- **Sector leaders** (Entry)
- **STCG tax estimate**, **next-week plan** (Weekly)

Adding these closes the parity gap so the dashboard is a true superset of the emails.

## 13. Accessibility
- **Contrast:** amber `#F59E0B` on `#0C0C0C` is strong; but 11px zinc-500 secondary text on `#141414` cards is low-contrast — verify against WCAG AA. **Fix:** raise small-text lightness or size.
- **Semantics:** heavy use of `unsafe_allow_html` `<div>`s means no semantic headings/roles for screen readers. Consider `st.subheader`/`st.markdown('###')` for headings where possible.
- **Color-only signaling:** verdict/heat states rely on color (red/amber/green). **Fix:** pair color with a text label or icon (some already do, e.g. exit signals).

## 14. Mobile / responsive
- Many rows use 4-5 `st.columns` for metrics (662-678, 893-901, 996-1001, 1209-1215, 1243-1262, 1756-1767, 2047-2070). On phones these compress into unreadable slivers.
- **Fix:** reduce to 2-3 columns on narrow widths, or stack metric cards; test at 375px width.
- Dense grid tables with 11px mono text will require horizontal scrolling on mobile.

---

## Prioritized UI fixes
1. **[High] Add spinners** to Entry/Portfolio/Weekly/Holdings loaders; **surface IPO `error`** state.
2. **[High] Explicit empty states** for Screener/Entry-groups/IPO to remove silent whitespace.
3. **[Med] Close email→dashboard parity gaps** (checklist, sector rotation/leaders, STCG, next-week plan).
4. **[Med] Consolidate chart + color styling** into `_plotly_layout()`/tokens; remove inline hex.
5. **[Med] Responsive columns** (2-3 max on mobile) and larger secondary text for accessibility.
6. **[Low] Remove dead UI** — `_verdict_badge()`, `.verdict-*` CSS; or adopt `_verdict_badge()` everywhere for verdict consistency.
7. **[Low] Standardize spacing rhythm** (`_spacer()` then `_section()`), especially IPO/System tabs.
8. **[Low] Route all money/percent columns** through `_inr`/`_pct` for uniform tables.

---

## What's already good
- Robust per-tab `try/except` error handling.
- Arrow-safe DataFrame construction (string columns pre-formatted; test-enforced).
- Consistent `use_container_width=True` charts (no deprecated Streamlit kwargs).
- Coherent token-based dark theme with a clear amber accent.
- Correct handling of the known data-key foot-guns (plan keys, lesson keys, exit-symbol nesting, risk-warning tuples, `holdings_deployed`).
