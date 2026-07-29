# UI/UX Review — dashboard.py
**Reviewed:** 2026-07-29  
**Streamlit version:** 1.50.0  
**File:** `/Users/bismoy.maharana/Documents/Personal/swing_screener/dashboard.py` (1936 lines)

---

## CRITICAL

### 1. PyArrow type error — Holdings `Score` column (Market tab, line 922)
`h.get("score", "—")` returns either an integer (e.g. `72`) or the string `"—"` depending on whether a score exists. When both appear in the same DataFrame, `pd.DataFrame` creates an `object`-typed column. PyArrow rejects this with:
> `"Could not convert '—' with type str: tried to convert to int64"`

**Confirmed with `pa.Table.from_pandas()` locally.**

**Fix:** Coerce before building the row dict:
```python
"Score": str(h.get("score", "—")),
```
This keeps the column as uniform `str` so PyArrow is happy, and the "—" still renders.

---

## HIGH

### 2. `_verdict_badge()` helper is dead code (line 561)
Defined at line 561 with full SKIP/AVOID/ZONE/WATCH/BUY logic, but never called anywhere in the file. Every verdict display uses `_badge()` directly or raw HTML. Either delete it or wire it into the Exit Signals and Entry Confirmation sections.

### 3. `st.plotly_chart(fig, width="stretch")` — parameter not in signature (lines 957, 1580, 1717)
`st.plotly_chart` does not accept a `width` parameter. It is absorbed silently by `**kwargs` and does nothing. Charts do **not** expand to container width.

**Fix:** Replace all three with:
```python
st.plotly_chart(fig, use_container_width=True)
```

### 4. "Tomorrow's Action Plan" renders stale state when EOD not loaded (Portfolio tab, lines 1471–1492)
`_section("Tomorrow's Action Plan")` runs unconditionally. When `eod_positions = []` because EOD data has never been fetched, `any(...)` returns `False` and the section shows:
> "No urgent actions — hold current positions."

This is misleading — the message implies the system checked positions, when in fact no data was loaded.

**Fix:** Guard the section:
```python
if eod_positions:
    _section("Tomorrow's Action Plan")
    ...
elif trades:
    st.markdown('<p style="...">Load EOD data to see tomorrow\'s action plan.</p>', ...)
```

### 5. System tab: `if sr:` treats 0.0% success rate as missing (line 1870)
```python
sr = u.get("build_summary", {}).get("success_rate")
st.metric("Download OK", f"{sr:.1f}%" if sr else "—")
```
A `success_rate` of `0.0` (all data downloads failed) evaluates `if sr` as `False`, showing `"—"` instead of `0.0%`. This masks the worst possible data-failure scenario.

**Fix:**
```python
st.metric("Download OK", f"{sr:.1f}%" if sr is not None else "—")
```

### 6. Hardcoded `300_000` portfolio size in MTM % calculation (Portfolio tab, line 1383)
```python
f' ({("+" if total_mtm >= 0 else "")}{total_mtm/300_000*100:.2f}%)'
```
If the actual portfolio size differs, the displayed MTM % is wrong. This should read from `cap_alloc.get("total_capital")` or a `config.py` constant.

---

## MEDIUM

### 7. Hardcoded hex colors in Screener `score_color` bypass design tokens (lines 1049–1052)
```python
score_color = (
    "#22C55E" if score >= 85
    else "#F59E0B" if score >= 70
    else "#EF4444"
)
```
These are inline Python strings, not CSS variables, so they won't update if the palette changes. Since they're used in a `style=` attribute inside HTML, use the token strings directly:
```python
score_color = (
    "var(--green)" if score >= 85
    else "var(--amber)" if score >= 70
    else "var(--red)"
)
```

### 8. Title bar inline styles use raw hex instead of CSS variables (lines 603, 605)
```python
'font-weight:500;color:#F59E0B;...'     # should be var(--amber)
f'...font-size:12px;color:#52525B;...'  # should be var(--zinc-600)
```
Two of three places in the title bar use hardcoded hex. Any palette update will miss these.

### 9. `warn-card` border override uses hardcoded RGBA (Portfolio tab, line 1484)
```python
f'<div class="warn-card" style="border-color:rgba(34,197,94,0.3);">'
```
The `rgba(34,197,94,0.3)` is a hand-coded approximation of `--green`. Use:
```python
style="border-color:rgba(34,197,94,0.3);"  →  style="border-color:color-mix(in srgb,var(--green) 30%,transparent);"
```
Or define a `.warn-card-good` variant in the design system CSS block.

### 10. Global market data spinner has empty string message (line 613)
```python
with st.spinner(""):
```
The spinner gives no feedback to the user. Use a descriptive label:
```python
with st.spinner("Loading market data…"):
```

### 11. Most tab initial data loads have no spinner
Only two paths have spinners: the global market load (empty string) and the manual "Run Full Scan" button. The following auto-loads run silently and can stall for seconds with no feedback:
- Screener initial `_load_opportunities()` (line 1003)
- Entry confirmation `_load_entry()` (line 1116)
- EOD data `_load_eod()` (line 1369)
- Journal `_load_stats()` (line 1513)
- IPO `_load_ipo()` (line 1762)
- System `_load_health()` (line 1838)

Wrap each in `with st.spinner("Loading …"):`.

### 12. `_section("Long-Term Holdings")` renders before data load attempt (Market tab, line 913)
The section header is printed unconditionally, then `_load_holdings()` is called inside a `try/except`. If the call raises, the header appears with no content. Move the `_section()` call inside the `if holdings:` block and add `else: st.info(...)`.

### 13. Inconsistent date fallback strings in Journal (lines 1548 vs 1600)
- Equity curve: `t.get("exit_date", "?")` — uses `"?"`
- Trade log: `t.get("exit_date") or t.get("entry_date", "—")` — uses `"—"`

Pick one. The design system standard is `"—"`.

### 14. `_pct()` helper bypassed in Journal and Portfolio win-rate displays
- Line 1503 (Portfolio all-time): `f"{wr:.1f}%"` — no `_pct()`, no None guard
- Line 1524 (Journal stats): `f"{wr:.1f}%"` — no `_pct()`, no None guard
- Line 1617 (Setup breakdown): `f"{data.get('win_rate', 0):.0f}%"` — 0 decimal vs 1 elsewhere

Use `_pct(wr)` for consistency and automatic None handling.

### 15. `st.warning()` used for "consecutive losses" (Market tab, line 976)
```python
st.warning(f"⚠ {consec} consecutive losses — reduce size.")
```
This is a risk alert that belongs in the `warn-card` design pattern used everywhere else for risk messaging. `st.warning()` renders in a different visual style (Streamlit's default orange box with icon), breaking visual consistency.

---

## LOW / INFO

### 16. IPO Recent Listings — `"Current"` column has raw None (IPO tab, line 1823)
```python
"Current": r.get("live_price"),   # None or float
```
All other columns in the same dict are pre-formatted strings. `live_price = None` creates a mixed-type column. While PyArrow can coerce `None+float` to `float64`, the column renders as `NaN` rather than `"—"`, which looks broken in the table.

**Fix:**
```python
"Current": f"₹{r['live_price']:,.2f}" if r.get("live_price") else "—",
```

### 17. Market tab `Regime Score` not number-formatted (line 876)
```python
st.metric("Regime Score", market.get("regime_score", "—"))
```
If `regime_score` is a float (e.g. `6.333...`), it renders unformatted. Use `f"{market.get('regime_score', 0):.0f}"` with a None guard.

### 18. Entry tab `Sizing: {sizing_pct}%` has no precision or None guard (line 1135)
```python
f'Sizing: {sizing_pct}%'
```
`sizing_pct` can be any numeric type; there is no `:.0f` format, so a float like `66.666` renders verbatim. Use `f"Sizing: {sizing_pct:.0f}%"` or `_pct(sizing_pct / 100) ` with appropriate formatting.

### 19. `_section("Performance Stats")` in Journal always renders even on empty stats (line 1519)
When `stats = {}` (exception path), the section header renders with five metric cards all showing their `0` / `—` defaults. Consider guarding: `if stats: _section(...)`.

---

## Summary Table

| # | Severity | Tab | Line | Issue |
|---|----------|-----|------|-------|
| 1 | CRITICAL | Market | 922 | Mixed int/str `Score` column → pyarrow error |
| 2 | HIGH | All | 561 | `_verdict_badge()` defined but never called |
| 3 | HIGH | Market/Journal | 957,1580,1717 | `width="stretch"` ignored by `st.plotly_chart` |
| 4 | HIGH | Portfolio | 1472 | "Tomorrow's Action Plan" renders with no EOD guard |
| 5 | HIGH | System | 1870 | `if sr:` hides 0.0% success rate |
| 6 | HIGH | Portfolio | 1383 | `300_000` hardcoded portfolio size in MTM % |
| 7 | MEDIUM | Screener | 1049 | `score_color` hex strings bypass CSS tokens |
| 8 | MEDIUM | Global | 603,605 | Title bar hardcodes `#F59E0B`/`#52525B` |
| 9 | MEDIUM | Portfolio | 1484 | `warn-card` border uses raw `rgba` instead of token |
| 10 | MEDIUM | Global | 613 | Empty spinner string — no UX feedback |
| 11 | MEDIUM | All tabs | multiple | No spinners on initial auto data loads |
| 12 | MEDIUM | Market | 913 | `_section("Long-Term Holdings")` renders before data guard |
| 13 | MEDIUM | Journal | 1548,1600 | Date fallback `"?"` vs `"—"` inconsistency |
| 14 | MEDIUM | Journal/Portfolio | 1503,1524,1617 | `_pct()` bypassed; inconsistent decimal in win-rate |
| 15 | MEDIUM | Market | 976 | `st.warning()` used for risk alert — breaks warn-card pattern |
| 16 | LOW | IPO | 1823 | `"Current"` raw None renders as `NaN` in table |
| 17 | LOW | Market | 876 | Regime Score unformatted float |
| 18 | LOW | Entry | 1135 | `sizing_pct` no precision formatting |
| 19 | LOW | Journal | 1519 | `_section("Performance Stats")` renders on empty stats |
