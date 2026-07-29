# Independent Dashboard Parity Verification — commit `15f41fc`

Scope: Dashboard compared by code trace against the current report producers,
not against the earlier audit document. “Present” means the dashboard consumes
the same structured producer field and displays its value. It does **not** mean
the dashboard independently recomputes that field.

## Overall result

**Parity is incomplete.** Entry, EOD, Weekly, Health, and basic IPO data have
strong shared-data reuse. Morning Brief, the legacy Screener report, and the
legacy Portfolio report have substantial data absent from the dashboard. Some
dashboard-only interpretations also diverge from report semantics.

| Report | Result |
|---|---|
| Morning Brief | Partial — core decision data present, several brief-only fields absent. |
| Screener | Partial — opportunity cards present; legacy report's market, fundamental, event, and near-miss detail absent. |
| Entry Report | Partial — primary decision/groups present; several decision metrics and fields absent. |
| EOD Review | Partial — main fields present; individual mover prices and all-time PF/expectancy absent. |
| Weekly Review | Partial — many fields present; average holding, losses, biggest mistake, next-week plan, and net-after-tax absent. |
| Health Report | Partial — headline metrics present; cache/build/delivery detail omitted. |
| IPO Tracker | Partial — basic data present; important IPO context/disclaimers omitted, and the new dashboard action mapping is wrong for current values. |
| Portfolio | Partial — journal/EOD portfolios present; legacy portfolio momentum and sector data absent. |

## 1. Morning Brief

Source: `morning_brief.format_morning_html()` and `run_full_brief()`.

| Metric / content | Dashboard location | Status | Notes |
|---|---|---|---|
| Market regime, Nifty, VIX, regime score/reasons | Market | Present | Uses `get_market_decision()`. |
| Capital allocation: risk/trade, slots, deploy, cash, open risk, notes | Home | Present | Uses `get_capital_allocation()`. |
| Portfolio heat, diversification, cash/open risk, concentration, correlation | Home | Present | Uses `get_portfolio_health()`. |
| Holdings action summary | Home/Market | Partial | Dashboard has actions/reasons; email/brief holdings panel includes richer technical details. |
| Top opportunities | Home/Screener | Partial | Dashboard uses `n=5`/default loaders, not the brief's full exclusion-aware list. |
| Breadth score/grade/positive sectors/sector returns | Market | Present | Uses `get_breadth_data()`. |
| Exit signals | Home | Partial | Urgent/non-urgent verdicts shown, but not the full exit report's per-position metrics. |
| Today's plan / avoid rules | Home | Partial | Overall action, regime, deploy amount, top symbol, avoid rules shown; no full position-data/checklist rendering. |
| Risk warnings | Home | Present | Same `get_risk_warnings()` output. |
| AI summary and daily lesson | Home | Present | Same producers. |
| Journal summary, explicit trading rules/footer | None | Missing | Not represented as data or dashboard content. |
| Weekend weekly review | Journal | Partial | Weekly data is manual-load and omits fields listed below. |

## 2. Screener

Source: `report.generate_report()` / `print_candidate()` and
`opportunity_finder.get_top_opportunities()`.

| Metric / content | Dashboard location | Status | Notes |
|---|---|---|---|
| Symbol, score, setup type | Screener | Present | Shared opportunity dict. |
| Entry zone, stop, T1/T2, R:R | Screener | Partial | T2 is loaded but never displayed. |
| RSI, ADX, volume ratio, confidence | Screener | Present | Shared opportunity dict. |
| Shares, position value, expected holding days | Screener | Present when populated | Shared opportunity dict. |
| Narrative reasons | Screener | Present | Shared `why_narrative`. |
| Market snapshot: date/trend, FII/DII, mood | None | Missing | Legacy report only. |
| Technical breakdown: EMA21/50/200, 52-week range, ATR, MACD, BB%, RS, DI+/DI- | None | Missing | No shared screener view model exposes these to dashboard. |
| Fundamental breakdown: ROCE, D/E, PE/PB, ownership, growth, quarterly results | None | Missing | Email/report only. |
| Pattern, earnings, and TradingView/event details | None | Missing | Email/report only. |
| Sector heatmap, earnings calendar, watchlist movers | Market/Portfolio only partial | Missing from Screener | Dashboard does not show the report's screener-context data. |
| Summary table and near-misses | None | Missing | Near-miss universe is not loaded or rendered. |

## 3. Entry Confirmation Report

Source: `entry_report.get_entry_confirmation()` / formatters.

| Metric / content | Dashboard location | Status | Notes |
|---|---|---|---|
| Generated time, Nifty price/change, GO/CAUTIOUS/NO_GO, sizing, reasons | Entry | Present | Shared `entry_data`. |
| Scanned, qualified, entry-ready, wait, watch counts | Entry | Partial | Expired and skip counts are not displayed. |
| New position slots | None | Missing | Available in `entry_data.new_slots`. |
| Best score, report confidence, verdict sentence | None | Missing | Available in shared model but not rendered. |
| Open-position adverse/stop-zone alerts | Entry | Partial | Symbol, flag, and from-entry change shown; `current` and `since_close` omitted. |
| Entry-ready/expired/wait/watch cards | Entry | Partial | Current price, zone, stop, T1, R:R, confidence, deviation, T1 distance, time-in-zone, and narrative shown. T2, expected holding days, earnings days, and the near-T1 reason are omitted. |
| Skip/data-error group | None | Missing | `groups.skip` exists but is not rendered. |
| Sector leaders | Entry | Present | Same list and symbols. |
| Market/drawdown snapshot used in decision | None | Missing | Included in shared report data but not exposed. |

## 4. End-of-Day Review

Source: `eod_report.get_eod_data()` / formatters.

| Metric / content | Dashboard location | Status | Notes |
|---|---|---|---|
| Nifty close and day change | Portfolio | Present | Same `nifty` object. |
| India VIX | Portfolio | Present | Same `vix`; commit's ticker repair is shared. |
| Position entry, close, MTM rupees/percent, stop/T1 distance, flags | Portfolio | Present | Same EOD position fields. |
| Position stop, T1, shares, setup type | Portfolio | Partial | The live MTM table omits these EOD fields; the separate static Open Positions table shows some stale journal values. |
| Total MTM rupees | Portfolio | Present | Same `total_mtm`. |
| Total MTM percent | Portfolio | Dashboard-only | Uses `CAPITAL`; EOD report does not state this percentage. |
| Tomorrow's stop/T1 plan | Portfolio | Partial | Same alert booleans rendered, but dashboard omits distance, stop/T1 price and the email's 40% partial-exit instruction. |
| Watchlist gainers/losers | Portfolio | Partial | Dashboard displays symbol and day %, but omits close price and limits to five (source currently supplies three). |
| All-time trades, win rate, total P&L, PF, expectancy/Avg R | Portfolio | Partial | Dashboard omits PF and renders Avg R only; it uses `win_rate_pct` fallback while EOD formatter uses `win_rate`. |
| EOD report date | None | Missing | `eod.date` not displayed. |

**Semantic divergence:** The dashboard's separate Open Positions table calls a
static entry-to-stop percentage “Tight Stop”; EOD's `near_stop` is live
close-to-stop proximity. The label avoids a false claim but two different risk
concepts remain side by side.

## 5. Weekly Review

Source: `weekly_review.get_weekly_stats()` / formatters.

| Metric / content | Dashboard location | Status | Notes |
|---|---|---|---|
| Nifty close, week/month/FY returns | Journal | Present | Shared `nifty_benchmark`. |
| STCG gross profit, net STCG, estimated tax | Journal | Partial | Gross loss, FY trade count, tax rate, FY start, and net-after-tax omitted. |
| Carry-forward warning | Journal | Present | Shown when net STCG is negative. |
| Week trades, wins, P&L | Journal | Partial | Losses and weekly % of capital omitted. Section is hidden for a zero-trade week. |
| Monthly P&L | Journal | Present | Latest six months chart. |
| Best/worst trade | Journal | Partial | Symbol and P&L shown; date/other trade attributes omitted. |
| Journal lessons | Journal | Partial | Lesson and symbol shown; exit date omitted. |
| All-time performance / setup / streak metrics | Journal | Partial | Journal shows several `get_stats()` fields, but not a single faithful weekly-report rendering. |
| Average holding days | None | Missing | `avg_holding_days` exists. |
| Biggest mistake | None | Missing | `biggest_mistake` exists. |
| Consecutive-loss warning | None | Missing | `consecutive_losses` exists. |
| Rule-based next-week plan | None | Missing | `_build_next_week_plan()` is used by the formatter but not dashboard. |

## 6. Health Report

Source: `health_report.get_health_data()` / `format_health_report()`.

| Metric / content | Dashboard location | Status | Notes |
|---|---|---|---|
| Overall status and issues | System | Present | Same `signal` and `issues`. |
| Universe symbol count, cache age, build time, last-built | System | Partial | Symbol count/age/built shown; build time omitted. |
| Build candidates/downloaded/qualified/excluded/failed/success rate | System | Partial | Only success rate is shown. |
| Failed ticker list | None | Missing | Available through `build_summary.failure_symbols`. |
| Previous-build comparison | None | Missing | Available through `previous_build_summary`. |
| Delivery sent, email ok/fail, Telegram status | System | Present | Same values, although Telegram is condensed. |
| Email and Telegram success rates | None | Missing | Calculated by formatter only. |
| API failure detail | System | Present when supplied | The current `get_health_data()` return shape does not populate `api_failures`; dashboard block is therefore usually dead. |
| Cron and local log tail | System | Dashboard-only | Useful operational data, not part of health report producer. |

## 7. IPO Tracker

Source: `ipo.get_ipo_data()` / `report.print_ipo_section()`.

| Metric / content | Dashboard location | Status | Notes |
|---|---|---|---|
| Mainboard and SME company, status, dates, price band, GMP, recommendation | IPO | Present with defects | Basic fields are rendered. Current `APPLY ✓`/`AVOID ✗` recommendations are incorrectly styled neutral by the new exact-match badge helper. |
| GMP percentage | IPO | Present | Combined with GMP value. |
| GMP trend | None | Missing | Report uses the trend arrow. |
| Estimated listing | None | Missing | Shared model provides `est_listing`. |
| Recommendation reason | IPO | Partial | Put into unescaped HTML title attribute rather than visible content. |
| IPO type / SME risk context | None | Missing | Report labels SME and explains risk. |
| Recent IPO issue/listing/current price, listing gain, verdict | IPO | Present | Dashboard provides more recent-listing content than legacy report. |
| GMP/SME/subscription/DRHP disclaimers | None | Missing | These are material decision-context disclosures. |
| Data error | IPO | Present | Displayed as “Data note”. |

## 8. Portfolio

Two portfolio representations exist: journal/EOD swing positions and the
legacy `report.print_portfolio_section()` long-term holdings report.

| Metric / content | Dashboard location | Status | Notes |
|---|---|---|---|
| Open swing-trade entry/stop/T1/shares/risk/setup/date | Portfolio | Present | Uses journal trades. |
| Live swing MTM and alerts | Portfolio | Present | Uses EOD producer. |
| Long-term holding action and reason | Home/Market | Partial | Uses holdings advisor, not legacy portfolio data. |
| Long-term price, 1-day/1-month change, relative strength, RSI, momentum | None | Missing | Legacy portfolio-report fields absent. |
| Long-term sector allocation and concentration warnings | Home | Partial | Health/concentration summary exists; no allocation breakdown or legacy warnings list. |

## Root cause and required direction

The dashboard does reuse several business producers, but there is no shared
report/view model contract. Each renderer chooses a different subset of raw
dict keys and sometimes adds its own interpretation. To obtain full parity:

1. Define report-specific shared data models containing every field consumed by
   email and dashboard.
2. Make both renderers consume those models; do not parse email/terminal text.
3. Add contract tests that compare the set of fields rendered by each surface,
   including zero/None values and the current action strings.
4. Resolve the static-vs-live stop semantics explicitly rather than relying on
   a label change.
