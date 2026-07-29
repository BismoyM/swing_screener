# REPORT_PARITY.md — Email/Terminal Reports vs Dashboard

_Compares each scheduled email/terminal report against its Streamlit dashboard tab. Both surfaces call the same underlying functions, so most data is available on both — differences are mostly presentation and a few genuinely missing panels._

Status legend: ✅ Exists · ⚠ Partial (present but reduced/different) · ❌ Missing

---

## 1. Morning Brief — `morning_brief.format_morning_html()` vs Dashboard **Home** tab (`_load_home`)

| Section | Email/Report | Dashboard | Status |
|---------|-------------|-----------|--------|
| Header (date/regime banner) | ✅ | ✅ | ✅ Match |
| Today's Plan (overall_action, avoid_rules) | ✅ | ✅ (716-748) | ✅ Match |
| Regime / Nifty / VIX line | ✅ | ✅ (plan fields) | ✅ Match |
| Portfolio Health (heat, diversification, cash%) | ✅ | ✅ | ✅ Match |
| Open Positions (MTM/build_position_data) | ✅ | ⚠ Home shows exit signals, full MTM lives in Portfolio tab | ⚠ Partial |
| Holdings Review (holdings_advisor) | ✅ | ✅ | ✅ Match |
| Top Opportunities | ✅ | ⚠ Home summarizes; full list in Screener tab | ⚠ Partial |
| Capital Deployment (cash/slots) | ✅ | ✅ | ✅ Match |
| Risk Warnings | ✅ | ✅ (751-766) | ✅ Match |
| Pre-market Checklist | ✅ | ❌ (checklist HTML not rendered on Home) | ❌ Missing |
| AI Coach / AI Summary | ✅ | ✅ (build_ai_summary) | ✅ Match |
| Today's Lesson | ✅ | ✅ (802-812) | ✅ Match |
| Exit Signals (EXIT NOW alerts) | ⚠ via positions | ✅ dedicated section (769-800) | ⚠ Dashboard richer |
| Weekly review teaser | ✅ (run_full_brief) | ✅ in Journal tab | ✅ Match |

---

## 2. NSE Screener — `notify.build_email_html()` / `report.generate_report()` vs Dashboard **Screener** tab (`_load_opportunities`)

| Section | Email/Report | Dashboard | Status |
|---------|-------------|-----------|--------|
| Market header (Nifty/regime/FII-DII) | ✅ | ⚠ (regime lives in Market tab, not Screener) | ⚠ Partial |
| Economic calendar | ✅ | ❌ | ❌ Missing |
| Market environment | ✅ | ⚠ (Market tab) | ⚠ Partial |
| Market scan summary (counts) | ✅ | ⚠ (implicit in cards) | ⚠ Partial |
| Sector breakdown / heatmap | ✅ | ⚠ (Market tab breadth sector_returns) | ⚠ Partial |
| Sector rotation | ✅ | ❌ (sector_rotation not surfaced) | ❌ Missing |
| Swing opportunities (candidate cards, score, stop, T1/T2) | ✅ | ✅ (opportunity cards) | ✅ Match |
| Star rating / confidence label | ✅ | ⚠ (score shown; star labels differ) | ⚠ Partial |
| Watchlist movers | ✅ (report.py) | ❌ | ❌ Missing |
| Earnings calendar | ✅ (report.py) | ❌ | ❌ Missing |
| Near-misses | ✅ (report.py) | ❌ | ❌ Missing |
| Portfolio section | ✅ | ✅ (Portfolio tab) | ✅ Match |
| IPO watch | ✅ | ✅ (IPO tab) | ✅ Match |
| AI summary | ✅ | ✅ (Home) | ✅ Match |

> Note: the **email screener** (`notify.main`) runs `main.py --fast`; the **dashboard Screener** uses `opportunity_finder.get_top_opportunities` (different scoring path). Candidate lists can diverge.

---

## 3. Entry Report — `entry_report.format_entry_html()` vs Dashboard **Entry** tab (`_load_entry`)

| Section | Email/Report | Dashboard | Status |
|---------|-------------|-----------|--------|
| Status header / generated_at | ✅ | ✅ | ✅ Match |
| Overall signal (GO/CAUTIOUS/NO_GO) | ✅ | ✅ | ✅ Match |
| Trade decision + sizing_pct | ✅ | ✅ | ✅ Match |
| Market conditions (nifty_now) | ✅ | ✅ (1171-1176) | ✅ Match |
| Universe summary (stats) | ✅ | ✅ | ✅ Match |
| ENTRY_READY group | ✅ | ✅ | ✅ Match |
| WAIT group | ✅ | ✅ | ✅ Match |
| WATCH group | ✅ | ✅ | ✅ Match |
| EXPIRED group | ✅ | ⚠ (may be collapsed) | ⚠ Partial |
| SKIP group | ✅ | ⚠ (often hidden) | ⚠ Partial |
| Open position alerts | ✅ | ✅ (open_alerts) | ✅ Match |
| Sector leaders | ✅ | ❌ | ❌ Missing |
| Verdict sentence | ✅ | ⚠ | ⚠ Partial |
| Daily stats footer | ✅ | ✅ | ✅ Match |

---

## 4. EOD Report — `eod_report.format_eod_html()` vs Dashboard **Portfolio** tab (`_load_eod`)

| Section | Email/Report | Dashboard | Status |
|---------|-------------|-----------|--------|
| Date / market close header | ✅ | ✅ | ✅ Match |
| Nifty close | ✅ | ✅ | ✅ Match |
| VIX | ✅ | ⚠ (Market tab) | ⚠ Partial |
| Open positions MTM table | ✅ | ✅ | ✅ Match |
| total_mtm | ✅ | ✅ | ✅ Match |
| near_stop / near_target alerts | ✅ | ✅ | ✅ Match |
| Top gainers | ✅ | ✅ | ✅ Match |
| Top losers | ✅ | ✅ | ✅ Match |
| All-time stats | ✅ | ⚠ (Journal tab) | ⚠ Partial |
| Next-day action plan | ✅ | ✅ | ✅ Match |
| Close-trade action | ❌ (email is read-only) | ✅ (dashboard can close) | ✅ Dashboard richer |

---

## 5. Weekly Review — `weekly_review.format_weekly_html()` vs Dashboard **Journal** tab (`_load_weekly` + `_load_stats`)

| Section | Email/Report | Dashboard | Status |
|---------|-------------|-----------|--------|
| This week performance (pnl/wins/losses) | ✅ | ✅ | ✅ Match |
| Nifty benchmark (week/month/ytd/fy) | ✅ | ⚠ | ⚠ Partial |
| All-time performance | ✅ | ✅ (stats) | ✅ Match |
| Equity curve chart | ❌ (email text) | ✅ (1667) | ✅ Dashboard richer |
| Setup performance breakdown | ✅ | ✅ | ✅ Match |
| Biggest mistake | ✅ | ⚠ | ⚠ Partial |
| Journal lessons | ✅ | ✅ (1842-1848) | ✅ Match |
| STCG tax estimate | ✅ | ❌ | ❌ Missing |
| Recent IPOs | ✅ | ✅ (IPO tab) | ✅ Match |
| avg_holding_days | ✅ | ⚠ | ⚠ Partial |
| Monthly P&L | ✅ | ⚠ | ⚠ Partial |
| Next week plan | ✅ | ❌ | ❌ Missing |
| Trade log table | ⚠ | ✅ (get_all_trades) | ✅ Dashboard richer |

---

## 6. Health Report — `health_report.format_health_report()` vs Dashboard **System** tab (`_load_health`)

| Section | Email/Report | Dashboard | Status |
|---------|-------------|-----------|--------|
| Overall signal (HEALTHY/WARNING/CRITICAL) | ✅ | ✅ | ✅ Match |
| Issues list | ✅ | ✅ | ✅ Match |
| Universe health (count, success_rate, age) | ✅ | ✅ | ✅ Match |
| Delivery health (email/telegram rates) | ✅ | ✅ | ✅ Match |
| Cron schedule status | ❌ | ✅ (_load_crontab) | ✅ Dashboard richer |
| Log tail | ❌ | ✅ (_load_log_tail) | ✅ Dashboard richer |
| Cache info | ❌ | ✅ | ✅ Dashboard richer |

---

## 7. IPO — `ipo.get_ipo_data()` vs Dashboard **IPO** tab (`_load_ipo`)

| Section | Email/Report | Dashboard | Status |
|---------|-------------|-----------|--------|
| Mainboard open IPOs (name, dates, price band, GMP, verdict) | ✅ | ✅ | ✅ Match |
| SME open IPOs | ✅ | ⚠ (may merge into one list) | ⚠ Partial |
| Recent listings (ipo_price, listing_price, listing_gain, live_price) | ✅ | ✅ | ✅ Match |
| GMP % | ✅ | ✅ | ✅ Match |
| Verdict | ✅ | ✅ | ✅ Match |
| Error state | ✅ (error key) | ⚠ (should surface `error`) | ⚠ Partial |

---

## Summary of parity gaps

**Present in email/report but MISSING on dashboard:**
- Pre-market checklist (Morning)
- Economic calendar, sector rotation, watchlist movers, earnings calendar, near-misses (Screener)
- Sector leaders (Entry)
- STCG tax estimate, next-week plan (Weekly)

**Present on dashboard but not in email (dashboard-only value-add):**
- Interactive trade closing (Portfolio/EOD)
- Equity-curve chart (Journal)
- Cron status, log tail, cache info (System)
- Dedicated exit-signals section (Home)

**Data-source divergence risk:** Screener email (`main.py --fast`) and Screener dashboard (`opportunity_finder`) use different scoring engines — candidate parity is not guaranteed even when both render "swing opportunities".
