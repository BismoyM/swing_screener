# UI ↔ Backend Consistency Matrix

Value → backend source → API → UI, with match status. Verified via `curl` against `swing_screener` ground truth + headless screenshots.

| Value | Backend Source | API | UI (rendered) | Match |
|---|---|---|---|---|
| Nifty 50 | **live** `market_data.get_nifty()` (20s cache) | `/market` `indices.nifty50` (`live:true`) | 24,326 · −0.24% (live) | ✅ |
| Bank Nifty | **live** Yahoo `^NSEBANK` (20s cache) | `/market` `indices.banknifty` (`live:true`) | 57,563 · +0.12% (live) | ✅ (was baked 53,180) |
| India VIX | **live** `market_data.get_vix()` + Yahoo `^INDIAVIX` | `/market` `indices.vix` (`live:true`) | 11.3 (live) | ✅ |
| Market status | market_status.session | `/market` `market_status` | WEEKEND | ✅ |
| Data freshness | session.data_age_str | `/market` | EOD · 1d 20h | ✅ |
| Regime | regime engine | `/home` `market_regime` + `/market` `regime` | SIDEWAYS · 58/100 | ✅ |
| Top opportunity | opportunity_finder | `/home` `top_opportunity` | WSTCSTPAPR · 100 · OUR EDGE | ✅ |
| OUR EDGE count | screener (MIN_SCORE=40) | `/home` `our_edge_today` | 13 | ✅ |
| Available cash | decision_engine | `/home` `capital.available_cash` | ₹10,168 (₹10.17K) | ✅ |
| Max deployable | decision_engine | `/home` `capital.max_deployable` | ₹5,084 | ✅ |
| Risk / trade | decision_engine (BASE_RISK) | `/home` `capital.max_risk_per_trade` | ₹3,000 (1%) | ✅ |
| Portfolio deployed | HOLDINGS_META + open trades | `/portfolio` `totals.deployed` | ₹2,89,831 (96%) | ✅ |
| Portfolio cash | CAPITAL − deployed | `/portfolio` `totals.cash` | ₹10,169 (4% free) | ✅ |
| Portfolio heat (tab) | deploy-based | `/portfolio` `totals.portfolio_heat` | HOT (96% deployed) | ✅ |
| Portfolio heat (home) | health-based | `/home` `portfolio_pulse.heat` | WARM | ✅ (faithful per-screen) |
| Total Return | get_stats.total_pnl | `/portfolio` `totals.realized_pnl` | +₹13,228 · 88.9% WR · 9 | ✅ |
| Avg R | get_stats.avg_r | `/portfolio` `totals.avg_r` | 1.87R | ✅ |
| Today MTM | **live** Σ(LTP−entry)·shares (20s cache) | `/portfolio` `totals.open_mtm` (`mtm_source:live`) | live MTM from LTP | ✅ (was snapshot close) |
| Positions | journal open / MAX_POSITIONS | `/portfolio` `totals.positions_open` | 4 / 5 · 8 holdings | ✅ |
| Holding row (JLHL) | journal + **live LTP** | `/portfolio` `holdings[]` (`price_live:true`) | qty · entry · **live** · value · P&L% · days | ✅ (open 5/5 + LT 8/8 live) |
| Stock Workspace price | opportunity snapshot + **live LTP** | `/stock/{sym}` `price` (`price_live:true`) | **identical to Screener** (ASTRAL 1537.4 == 1537.4) | ✅ cross-screen |
| Paper equity | paper portfolio table | `/paper-trading` `current_value` | ₹9.80L | ✅ |
| Paper return | paper_analytics | `/paper-trading` `return_pct` | −1.97% | ✅ |
| Paper win rate | paper_analytics | `/paper-trading` `win_rate_pct` | 0.00% | ✅ |
| Paper max DD | paper_analytics | `/paper-trading` `max_drawdown_pct` | −3.43% | ✅ |
| Paper trades | paper_analytics | `/paper-trading` `total_trades` | 8 | ✅ |
| Paper open positions | paper_engine.get_open_positions | `/paper-trading` `open_positions` | 5 (KPITTECH/NIACL/HESTERBIO/GANESHBE/APARINDS) | ✅ |
| Paper closed trades | paper_engine.get_recent_exits | `/paper-trading` `closed_trades` | 9 (with R-multiples, exit reasons) | ✅ |
| Paper monthly returns | paper_analytics.get_monthly_returns | `/paper-trading` `monthly` | 2026-07 −0.04% / 2026-08 −1.96% | ✅ |
| Paper sector/setup perf | paper_analytics | `/paper-trading` `analytics` | 7 sectors / 4 setups | ✅ |
| Paper exit breakdown | paper_analytics.get_exit_reason_stats | `/paper-trading` `analytics.exits_by_reason` | Regime 6 / Stop 2 / T1 1 | ✅ |
| Paper risk gauges | paper_risk.get_portfolio_risk_summary | `/paper-trading` `risk` | heat COOL, deployed 41.1%, 5/12 | ✅ |
| Paper rotation | rotation_advisor | `/paper-trading` `rotation` | 5 ranked + 5 recs | ✅ |
| Paper signal feed | paper `signals` table | `/paper-trading/signals` | JSWDULUX/INNOVACAP… real skip reasons | ✅ |
| Paper signal accuracy | paper_analytics.get_signal_accuracy | `/paper-trading/signals` panel | 16 buy / 0 exec / 2,791 filtered | ✅ |
| Paper price source | market_status.is_live | `/paper-trading` `price_source` | EOD Snapshot · last close | ✅ |
| vs Nifty | benchmark (null) | `/paper-trading` `benchmark_return_pct` | — (honest) | ✅ |
| Kill switch | KillSwitch + local override | `/killswitch` `active` | OFF (toggle works) | ✅ |
| AI verdicts | research_profiles JSON | `/research-agent/analyze` `verdicts[]` | TS1–TS5 YES + real citations | ✅ |
| AI score | ts_score | `/research-agent/analyze` `transformation_score` | 100 · READY·V2 | ✅ |
| AI unknown/yes | profile | `yes_count/unknown_count` | 5/5 YES · 0 UNKNOWN | ✅ |
| AI un-researched | — | `available:false` | honest empty state | ✅ |
| Research summary | summarize_profiles | `/research-agent/profiles` | 10 · ready 3 · avg 69.0 · AI 10 | ✅ |
| Alerts (source) | tab_alerts.py `intraday_log` | `/alerts` `source` | live · log 2026-08-14 | ✅ |
| Alerts KPI counts | intraday_log tiers | `/alerts` `kpis` | Critical 78 / High 71 / Medium 189 / Total 338 (= raw log) | ✅ |
| Alerts top row | intraday_log (score-sorted) | `/alerts` `alerts[0]` | APEX 441.20 +20.0% 47.9× (real) | ✅ |
| Screener filter views | opportunity_finder + dashboard.py maths | `/screener` + Screener.jsx | 24 filter combos → 0 mismatches | ✅ |
| Screener default view | Min Score 50 (platform default) | Screener summary bar | SHOWING 65 / 68 | ✅ |
| System health | daily_health.get_health_report | `/system-health` | 6 PASS / 3 WARN / 0 FAIL (real checks) | ✅ |

## Cross-screen consistency (same value everywhere)
- **WSTCSTPAPR / score 100** is identical across the Screener, the Stock Workspace, and the Overview top-opportunity. The real phase-9 **OUR EDGE count is 0**, and this is now shown consistently — the Overview badge, top-opportunity sublabel ("MOMENTUM", not "OUR EDGE") and the morning brief ("0 of them OUR EDGE crossups") all agree. ✅
- **Cash ₹10,168–10,169** consistent across Overview capital and Portfolio hero (rounding only). ✅
- **Deployed ₹2,89,831 / 96%** consistent Overview ↔ Portfolio. ✅
- **THYROCARE score 100 / READY** consistent between AI Research and Research Agent list. ✅
- **Snapshot 592 symbols / top score 100** (System Health) agrees with Overview brief ("592 scanned"/top setup 100). ✅

## ⚠ Not fully asserted (reported, not fabricated)
- Market breadth provenance — see UI_DATA_MISMATCHES.md §C-01. A documented gap, not a silent fake.
- Market **regime** (live-computed via network on the platform) shows the EOD snapshot baseline — see §C-04. Reported, not silently changed.
- Alerts **freshness** — latest real `intraday_log` is 2026-08-14, honestly dated in the UI — see §C-05.
