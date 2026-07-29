# Streamlit Best-Practice Review — dashboard.py
> Reviewed against Streamlit 1.50.0  
> File: `dashboard.py` (1936 lines, 8-tab NSE Swing Screener dashboard)

---

## CRITICAL

### 1. Nested `st.expander()` — not supported in Streamlit
**Lines 1255-1268 (Entry tab)**

`_opp_card()` (defined at line 1185) itself creates a `with st.expander(...)` block (line 1207).  
It is called *inside* two outer expanders:

```python
with st.expander(f"Expired — price past T1 …"):   # outer
    for o in expired:
        _opp_card(o, "EXPIRED")                    # inner expander inside

with st.expander(f"Watch — Not Yet In Zone …"):    # outer
    for o in watch_grp:
        _opp_card(o, "WATCH")                      # inner expander inside
```

Streamlit does not support nested expanders. This raises a `StreamlitAPIException` at runtime  
whenever the "Expired" or "Watch" groups are non-empty.

**Fix:** Replace the outer expander with a collapsible section using `st.markdown` + CSS toggle  
OR flatten the hierarchy — show each opportunity as a plain card (not an expander) when already  
inside a collapsed group.

---

## HIGH

### 2. `st.plotly_chart(fig, width="stretch")` — deprecated / no-op parameter
**Lines 957, 1580, 1717**

`width` is not a valid keyword argument for `st.plotly_chart()`. Streamlit 1.37+ deprecated  
positional `width`/`height` kwargs for chart functions. The correct API is:

```python
# Wrong (silently ignored — chart is not full-width)
st.plotly_chart(fig, width="stretch")

# Correct
st.plotly_chart(fig, use_container_width=True)
```

All three plotly charts (sector breadth bar, equity curve, monthly P&L bar) are currently  
rendered at their default pixel width, not stretched to the container.

### 3. `st.dataframe(..., width="stretch")` — wrong parameter type
**Lines 925, 1349, 1414, 1602, 1620, 1793, 1826, 1892 (8 occurrences)**

`width` expects an integer (pixels) or `None`. Passing the string `"stretch"` is silently  
ignored; the dataframe renders at its default width. The correct Streamlit 1.28+ API is:

```python
# Wrong
st.dataframe(df, width="stretch", hide_index=True)

# Correct
st.dataframe(df, use_container_width=True, hide_index=True)
```

Additionally, no `column_config` is specified anywhere. Columns containing pre-formatted  
strings like `"₹1,23,456"` or `"+2.3%"` will be inferred as `object` by pyarrow, which is  
correct but disables numeric sorting. Consider storing raw numerics in the DataFrame and  
using `st.column_config.NumberColumn` / `st.column_config.TextColumn` for display.

### 4. All 8 tab blocks execute on every page render (no fragment isolation)
**Lines 670-1937**

Streamlit executes the **entire script** on every interaction — tab click, slider move,  
button press, filter change. All eight `with tab_X:` blocks run unconditionally. This means:

- The screener filter slider (line 1015) reruns `_load_home()`, the entire KPI bar,  
  `_load_market()`, all tab display code — every time the slider moves.
- Expensive display-layer work (looping over 15 opportunities, building HTML signal rows,  
  constructing DataFrames from dicts) runs for all 8 tabs even if the user is only  
  viewing one.

The cached loaders mitigate network/IO cost, but the Python execution of tab render  
code is not cached and still runs on every rerun.

**Fix:** Wrap each tab's content in a `@st.fragment` function (available since Streamlit 1.37):

```python
@st.fragment
def render_screener_tab():
    ...

with tab_screener:
    render_screener_tab()
```

With fragments, interacting with screener filters reruns only the screener fragment, not  
the KPI bar or other tabs. This is the single highest-impact optimization available.

---

## MEDIUM

### 5. Uncached subprocess and file I/O in System tab
**Lines 1898-1916 (crontab subprocess), 1923-1925 (log file read)**

```python
result = subprocess.run(["crontab", "-l"], ...)   # uncached
with open(log_path) as f:                          # uncached
    lines = f.readlines()
```

Both run on every render of the System tab. The subprocess fork is especially slow (~50ms).

**Fix:** Wrap in a `@st.cache_data(ttl=60)` loader:

```python
@st.cache_data(ttl=60, show_spinner=False)
def _load_system():
    cron_lines = ...
    log_tail = ...
    return cron_lines, log_tail
```

### 6. `_load_home()` and `_load_portfolio()` share data with inconsistent TTLs
**Lines 427-430 (`_load_portfolio`, TTL=60s) vs. lines 469-517 (`_load_home`, TTL=300s)**

Both call `get_open_trades()` independently. `_load_home` caches the result for 300s;  
`_load_portfolio` for 60s. On the same render, the KPI bar's "Open Trades" count  
(from `_load_portfolio`, 60s) can differ from the trade count used inside the Home tab's  
exit-signals and capital allocation (from `_load_home`, 300s), causing visible inconsistency.

The same overlap exists for `get_stats()` — called directly inside `_load_home` (line 486)  
and also via `_load_stats()` (line 433, TTL=60s).

**Fix:** Have `_load_home` delegate to the other cached loaders rather than calling raw  
module functions:

```python
@st.cache_data(ttl=300)
def _load_home():
    open_trades = _load_portfolio()   # reuse 60s cache
    stats, _    = _load_stats()       # reuse 60s cache
    ...
```

### 7. `_load_weekly()` is always called in the Journal tab regardless of button intent
**Lines 1641-1645**

The UI shows a "Load Weekly Stats" button suggesting the data is loaded on demand. But  
`_load_weekly()` is called unconditionally at line 1646 on every render. On first load (or  
after cache expiry at 3600s), this triggers the full weekly stats computation without the  
user having clicked the button.

**Fix:** Gate the call on session_state:

```python
if st.button("Load Weekly Stats"):
    _load_weekly.clear()
    st.session_state["weekly_loaded"] = True
    st.rerun()

if st.session_state.get("weekly_loaded"):
    wk = _load_weekly() or {}
    ...
```

### 8. No `st.spinner` for `_load_home()` (can be slow on cache miss)
**Line 675**

`_load_home()` is the heaviest loader — it imports 10 modules and calls  
`build_ai_summary`, `run_exit_signals`, `get_portfolio_health`, `get_todays_plan`, etc.  
It has `show_spinner=False` and is called with no surrounding `with st.spinner(...)`.  
On a cold cache this could take several seconds with no user feedback.

```python
# Current
try:
    home = _load_home()

# Better
with st.spinner("Loading today's brief…"):
    try:
        home = _load_home()
```

### 9. `st.spinner("")` — empty spinner provides no user feedback
**Line 613**

```python
with st.spinner(""):   # empty string = no visible message
    market, dd, cap_alloc = _load_market()
```

The spinner animation appears but no text explains what is loading. Use:
```python
with st.spinner("Loading market data…"):
```

---

## LOW

### 10. `st.metric` delta with non-numeric string values — no color coding
**Line 874**

```python
st.metric("India VIX", f"{vix:.1f}",
          "HIGH" if (vix or 0) > 20 else ("LOW" if (vix or 0) < 12 else None))
```

Streamlit colors `delta` green/red only when the value is numeric (or a numeric string  
like `"+1.2%"`). The strings `"HIGH"` and `"LOW"` render as grey text with no color.

**Fix:** Use a numeric delta and `delta_color` override:

```python
st.metric("India VIX", f"{vix:.1f}",
          delta=f"{vix - 15:.1f} from neutral",
          delta_color="inverse")   # red when vix is rising
```

Or simply drop the delta and show it as colored markdown below the metric.

### 11. Missing delta values on trending metrics
**Home tab, Portfolio tab, Journal tab**

Several `st.metric()` calls have trend information available but no `delta`:

- `st.metric("Win Rate", f"{wr:.1f}%")` — `weekly_stats` has `week_wins`/`week_trades`  
  which could produce a weekly delta.
- `st.metric("Current DD", _pct(ddpct))` — previous drawdown value exists in `dd`.  
- `st.metric("Cash Available", ...)` — could show change from prior capital allocation.

The delta slot is currently unused in the majority of metric calls despite the data being  
present in the loaded dicts.

### 12. `_load_entry()` calls `get_open_trades()` directly (not via cache)
**Lines 458-462**

```python
@st.cache_data(ttl=300)
def _load_entry():
    from journal import get_open_trades
    trades = get_open_trades()          # direct call, not _load_portfolio()
    return get_entry_confirmation(open_trades=trades)
```

The raw `get_open_trades()` call inside a cached wrapper is safe, but means trade data  
inside the entry confirmation is isolated from the 60s portfolio cache — if a trade is  
added and `_load_portfolio` refreshes, `_load_entry` will still use stale data for up  
to 300s.

---

## INFO

### 13. Fragment opportunities (rerun scope reduction)

| Section | Current behavior | Suggested fragment |
|---|---|---|
| Screener filters (slider, selectbox, text_input) | Reruns entire app | `@st.fragment` around screener content |
| "Refresh EOD Data" button (Portfolio tab) | Full rerun | Fragment wrapping EOD section only |
| "Load Weekly Stats" button (Journal tab) | Full rerun | Fragment wrapping weekly section |
| Entry tab refresh | Full rerun | Fragment around entry content |

### 14. Tab rendering impact summary

Every user interaction causes all 8 tabs' Python display logic to run. Measured rough cost:
- Looping 15 opportunity expanders with nested columns: ~15 × 8 `st.metric()` calls = 120 widget creations per render
- 8 `st.dataframe()` calls (even on unseen tabs)
- 3 plotly figure objects constructed (even when charts are invisible)

With `@st.fragment` on tab content, only the active tab's fragment reruns on local interactions.  
For a solo-user local dashboard this is acceptable; for shared/cloud hosting it would become  
noticeable.

### 15. Screener expanders — 15 open simultaneously is heavy DOM

**Lines 1029-1099**

Up to 15 opportunity `st.expander()` blocks are created unconditionally. Each expanded state  
is preserved by Streamlit across reruns. With 8 metrics × 2 rows per expander = 160 metric  
widgets potentially in the DOM. Consider paginating with `st.session_state` page index  
(show 5 at a time) or replacing with a `st.dataframe` + detail panel.

---

## Summary table

| # | Severity | Area | Issue |
|---|---|---|---|
| 1 | CRITICAL | expander | Nested `st.expander` inside `_opp_card` called from outer expanders |
| 2 | HIGH | plotly | `width="stretch"` is a no-op; charts not full-width |
| 3 | HIGH | dataframe | `width="stretch"` is a no-op; 8 dataframes not full-width |
| 4 | HIGH | fragments | All 8 tabs re-execute on every interaction |
| 5 | MEDIUM | system tab | subprocess + file read uncached on every render |
| 6 | MEDIUM | cache | Overlapping `get_open_trades()` / `get_stats()` with inconsistent TTLs |
| 7 | MEDIUM | session_state | `_load_weekly()` runs unconditionally despite "load on demand" button |
| 8 | MEDIUM | spinner | No spinner on `_load_home()`, the heaviest loader |
| 9 | MEDIUM | spinner | Empty `st.spinner("")` gives no feedback |
| 10 | LOW | metric | String deltas "HIGH"/"LOW" don't trigger color coding |
| 11 | LOW | metric | Trend deltas missing on win rate, drawdown, cash metrics |
| 12 | LOW | cache | `_load_entry` calls raw `get_open_trades()` bypassing 60s portfolio cache |
| 13 | INFO | fragments | 4 sections are natural fragment candidates |
| 14 | INFO | tab render | All 8 tabs' display logic runs on every interaction |
| 15 | INFO | screener | Up to 15 expanders simultaneously inflates DOM |
