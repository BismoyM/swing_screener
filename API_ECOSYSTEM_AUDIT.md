# API Ecosystem Audit

_Audit date:_ 2026-08-14

## 1. Git baseline

- Branch before audit: `feature/multibagger-radar`
- Audit branch created: `feature/api-rationalization`
- Current branch: `feature/api-rationalization`
- HEAD at branch cut: `e38d9a2` — `feat: NSE official data — FII/DII, block deals, corporate actions`
- Working tree at branch cut: **dirty before audit**
  - Modified: `dashboard.py`, `sector_rotation_history.json`
  - Untracked: `MULTIBAGGER_RADAR_AUDIT.md`, `MULTIBAGGER_RADAR_BRANCH_BASELINE.md`, `research/`, `services/`, `tab_multibagger_radar.py`, `tests/test_multibagger_radar.py`, `tests/test_multibagger_radar_ui.py`
- Audit note: branch creation was safe, but it inherited pre-existing local changes.

## 2. Existing API inventory

| Provider | Module(s) | Endpoint / surface | Auth | Data returned | Main consumers | Failure / fallback | Tests in `tests/` | Status |
|---|---|---|---|---|---|---|---|---|
| Angel One SmartAPI + instrument master | `market_data.py`, `angel_instruments.py`, `broker.py` | SmartAPI SDK (`generateSession`, `ltpData`, candle history); public instrument JSON `margincalculator.angelbroking.com/.../OpenAPIScripMaster.json` | API key + client + password + TOTP | Real-time LTP, OHLCV, instrument token map | `market_data_service.py`, `entry_report.py`, `opportunity_finder.py`, `decision_engine.py`, `breadth.py`, `exit_signals.py`, `sector_*`, `vivek_*`, `dashboard.py` | On login/data failure, falls back to Yahoo/yfinance; token invalidation built in | No direct integration tests; only indirect read-only guards and UI tests forbidding broker actions | **KEEP** |
| Yahoo Finance REST | `market_data.py`, `price_fetcher.py`, `entry_report.py`, `holdings_advisor.py`, `paper_engine.py`, `ipo.py` | `query1/query2.finance.yahoo.com/v8/finance/chart/...` | None | LTP, OHLCV, Nifty, India VIX | Same market/decision stack plus IPO recent listing enrichment | Falls back to yfinance or `None` | No direct tests | **KEEP+IMPROVE** |
| `yfinance` library | `fetch.py`, `pretrade_check.py`, `batch_pretrade.py`, `sector_rotation.py`, `holdings_advisor.py`, `services/multibagger_service.py`, many others | Python library | None | OHLCV, info, financials, earnings calendar, fast_info | Core screener, multibagger radar, reports, PEAD, pretrade, holdings | Many graceful `try/except`; several modules fall back to Marketstack / Twelve Data / Alpha Vantage / Finnhub / manual checks | Heavily mocked indirectly (`tests/test_dashboard.py`, `tests/test_core.py`, other UI tests) | **KEEP+IMPROVE** |
| NSE official web APIs | `nse_data.py` | `api/fiidiiTradeReact`, `api/block-deal`, `api/corporates-corporateActions?index=equities` | None (cookie priming only) | FII/DII flows, block deals, upcoming corporate actions | `morning_brief.py`, `pretrade_check.py` | Returns unavailable flags / `[]` on failure | No direct tests | **KEEP** |
| Legacy duplicate NSE flow fetch | `fetch.py` | `api/fiidiiTradeReact` | None | FII/DII flow summary | `main.py` via `fetch.get_fii_dii()` | Safe fallback dict | No direct tests | **DUPLICATE** (with `nse_data.py`) |
| BSE public APIs | `intraday_alert.py`, `corp_actions.py` | `api/ListofScripData/w`, `api/DefaultData/w?Type=EQ&Category=CA&flag=CA` | None | BSE scrip universe; corporate action fallback | Intraday alert universe builder; `corp_actions.py` fallback path | Logs and continues; corp actions fall back only when NSE fails | No direct tests | **FALLBACK** |
| GNews | `news_client.py` | `gnews.io/api/v4/search` | API key | Stock news articles (`title`, `description`, `url`, `publishedAt`) | `pretrade_check.py` | Falls through to NewsAPI, then Google RSS | No tests | **KEEP+IMPROVE** |
| NewsAPI | `news_client.py` | `newsapi.org/v2/everything` | API key | Stock news articles | `pretrade_check.py` | Falls through to Google RSS | No tests | **FALLBACK** (key empty) |
| Google News RSS | `news_client.py`, `news_sentiment.py` | `news.google.com/rss/search` | None | Headlines / RSS items | `pretrade_check.py`, standalone sentiment helper | Empty list / neutral sentiment | No tests | **KEEP**, but **DUPLICATE** logic across 2 modules |
| MarketAux | `external_apis.py` | `api.marketaux.com/v1/news/all` | API key | Ticker-tagged news + sentiment scores | No current callers found | Returns `[]` | No tests | **UNUSED** |
| Finnhub | `external_apis.py` | `finnhub.io/api/v1/calendar/earnings` | API key | Earnings calendar | `pretrade_check.py` earnings fallback | Returns `None`; yfinance tried first | No tests | **FALLBACK**; current India symbol handling appears ineffective |
| Alpha Vantage | `external_apis.py` | `alphavantage.co/query?function=TIME_SERIES_DAILY` | API key | Daily OHLCV DataFrame | `pretrade_check.py` late fallback | Returns `None` | No tests | **FALLBACK** |
| Twelve Data | `external_apis.py` | `api.twelvedata.com/time_series` | API key | Daily OHLCV DataFrame | `pretrade_check.py` late fallback | Returns `None` | No tests | **FALLBACK**; current key/plan does not unlock NSE time series |
| Marketstack | `marketstack_client.py` | `api.marketstack.com/v1/eod` | API key | EOD OHLCV, last close | `pretrade_check.py` | Returns `None` | No tests | **FALLBACK** |
| Calendarific | `calendar_client.py` | `calendarific.com/api/v2/holidays` | API key | India holiday list filtered into NSE-style dates | No production caller; helper only | Returns `[]`; logs warning | No tests | **UNUSED** |
| FX free endpoints | `external_apis.py` | `open.er-api.com/v6/latest/USD`, jsDelivr currency mirror | None | USD/INR rate + signal | `morning_brief.py` CLI/HTML via `get_macro_context()` | Mirror fallback, else unavailable | No tests | **KEEP** |
| `mfapi.in` | `external_apis.py`, `mf_tracker.py` | `api.mfapi.in/mf/{scheme}`, `/latest` | None | MF NAV history / latest NAV | Morning macro context, MF tab in `dashboard.py`, `mf_tracker.py` | `external_apis.py` returns `None`; `mf_tracker.py` has HTTPS→HTTP fallback + stale NAV use | No tests | **KEEP**, but **DUPLICATE** client logic |
| Screener.in scraping | `screener_in.py` | `screener.in/company/{symbol}` (HTML) | None | Quarterlys, ROCE, promoter/FII/DII, market cap, P/B | `main.py`, `pead_screener.py`, `notify.py` | Partial dicts / “Unknown” reasons | No direct tests | **KEEP+IMPROVE** |
| IPOWatch.in | `ipo.py` | `ipowatch.in/ipo-grey-market-premium-latest-ipo-gmp/` | None | GMP, live/upcoming IPOs, recent listings | `main.py`, `dashboard.py`, `notify.py`, `weekly_review.py` | Friendly error dict returned | Mocked in `tests/test_dashboard.py` | **KEEP+IMPROVE** |
| Telegram Bot API | `notify.py` | `api.telegram.org/bot.../sendMessage` | Bot token + chat ID | Delivery status only | `automate.py`, `paper_scheduler.py`, `notify.py` | Disabled / failed; token redacted in errors | No tests | **KEEP** |
| Zerodha / Fyers / Upstox broker auth | `broker.py` | Kite login URL, Upstox auth dialog/token, Fyers portal | Broker creds | Login / access tokens | Manual broker CLI flows | Raises config/auth errors | No tests | **UNUSED** for current audit components |

### High-value observations from the inventory

1. **`market_data.py` is the intended abstraction, but many modules still bypass it** with direct Yahoo REST or direct `yfinance` calls.
2. **`nse_data.py` and `fetch.py` both implement FII/DII** from the same NSE endpoint.
3. **`corp_actions.py` duplicates `nse_data.py` corporate action coverage** with a separate cache/fallback design.
4. **`news_client.py` and `news_sentiment.py` both hit Google News RSS** separately.
5. **`external_apis.py` contains useful stubs that are not actually activated** (`MarketAux`, `Calendarific`) or are weak on current credentials/plan (`Finnhub`, `Twelve Data`).

## 3. Security findings

### Credentials state (`credentials.py`)

`credentials.py` contains live-looking hardcoded values locally. Values are **not reproduced here**.

- **Set / non-empty**: `BOT_TOKEN`, `CHAT_ID`, `SMTP_USER`, `SMTP_PASS`, `EMAIL_FROM`, `EMAIL_TO`, `ANGEL_API_KEY`, `ANGEL_CLIENT_ID`, `ANGEL_PASSWORD`, `ANGEL_TOTP_KEY`, `GNEWS_API_KEY`, `FINNHUB_KEY`, `TWELVEDATA_KEY`
- **Empty**: `ZERODHA_API_KEY`, `ZERODHA_API_SECRET`, `ZERODHA_TOTP_KEY`, `FYERS_CLIENT_ID`, `FYERS_SECRET_KEY`, `FYERS_TOTP_KEY`, `UPSTOX_API_KEY`, `UPSTOX_API_SECRET`, `UPSTOX_TOTP_KEY`, `NEWSAPI_KEY`, `MARKETSTACK_KEY`, `CALENDARIFIC_KEY`, `MARKETAUX_KEY`, `ALPHAVANTAGE_KEY`

### Git / ignore status

- `credentials.py` **is listed in `.gitignore`**.
- `credentials.py` **is not tracked by git**.
- Verification: `git check-ignore -v credentials.py` points to `.gitignore`.

### Secret leakage scan

- Exact-match scan across tracked + non-ignored untracked files found **0 hits** for long secret values outside `credentials.py`.
- Short/common-value secrets (notably the 4-digit Angel PIN) were **not treated as reliable exact-match indicators** because they create false positives.
- Good sign: `notify.py` explicitly redacts the Telegram token in exception text.

### Security conclusion

- **Good:** secrets are currently untracked and ignored.
- **Bad:** secrets are hardcoded in a plaintext local module instead of environment variables / secret store.
- **Risk:** any accidental `git add -f`, screen share, backup sync, or local compromise exposes broker + messaging credentials.

## 4. Public-APIs candidates (verified only)

Only APIs with **verified India coverage** or **verified job-discovery output** are included here.

| API | Public-apis section | Live probe | Verified coverage | Auth | Free tier / limit | Audit note |
|---|---|---|---|---|---|---|
| Indian Mutual Fund (`mfapi.in`) | Finance | `200` on `api.mfapi.in/mf/120716/latest` | **India verified** (UTI Nifty 50 fund sample returned) | None | Public/no-key; no documented hard cap found during audit | Useful for macro and MF overlays, not stock fundamentals |
| SmartAPI | Finance | `200` on developer portal | **India/NSE verified** | API key + client + password + TOTP | No free-tier details verified during audit | Already partly integrated; strongest official India market-data path in repo |
| GNews | News | `200` on India stock query (`country=in`) | **India news verified** | API key | Repo documents **100 req/day** | Already active in `news_client.py` |
| API Setu | Open Data | `200` on portal | **India platform verified** | Public-apis README says no auth; individual APIs may vary | No useful market-data free-tier detail verified | Strong India open-data catalog, but not a direct NSE feed |
| Arbeitnow | Jobs | `200` on job-board API | **Job discovery verified** (remote jobs JSON returned) | None | No hard rate/free cap verified during audit | Best audited fit for the separate JOB AGENT |

### Public-apis probes that did **not** clear verification bar

- `Finnhub`: endpoint live, but India symbol checks were weak/inconsistent (`NSE:RELIANCE` profile `{}`, `.NS` call returned 403).
- `Marketstack`: endpoint live, but India/NSE data not verified without a real key.
- `Alpha Vantage`: demo endpoint reachable, but India/BSE/NSE coverage not verified in practice.
- `NewsData`: endpoint reachable (`401 missing key`), but India stock-news quality not verified.
- `AI Dev Jobs`: blocked with `403` from current network.
- `Artificial Intelligence Jobs`: `404` on attempted API path.
- `freehire`: attempted `/api/jobs` path returned `404`.
- `GraphQL Jobs`: DNS resolution failed from current network.
- `Noozra`: `403` from current network.

## 5. Gap analysis by component

### A. NSE AI Terminal

**Already covered**
- OHLCV / LTP: Angel One → Yahoo REST → yfinance
- Nifty / VIX: Yahoo/yfinance
- FII/DII, block deals, corporate actions: NSE official endpoints
- News: GNews / RSS fallback

**Gaps a new or better API could fill**
- Reliable **earnings calendar** for Indian equities (current yfinance + Finnhub fallback is weak)
- Native India **EOD/intraday coverage** when Yahoo/yfinance symbols break
- **Delivery / bhavcopy / OI / futures sentiment** data not present today
- Stable **corporate event depth/history** beyond the simple upcoming-action feed

### B. Multibagger Radar

**Already covered**
- Basic fundamentals from `yfinance.info`
- Multi-year statement fragments from `yfinance.financials`
- Some promoter/FII/DII/ROCE from `screener_in.py`

**Gaps**
- Structured **cash-flow / FCF / multi-year trend completeness**
- Reliable **promoter holding history, pledges, insider activity**
- **Order book / contract wins / capex / export / transcript / filing** signals
- Better **fundamental history API** for Indian equities than current yfinance + HTML scraping mix

### C. Intel Tab (`dashboard.py`)

**Already covered**
- Sector rotation, breadth, Nifty/VIX
- FII/DII, block deals, corporate actions
- USD/INR + MF proxy flows
- Generic news

**Gaps**
- **Ticker-tagged market news** with stronger relevance than generic search
- **Macro / event calendar** depth beyond a simple FX + MF snapshot
- Better institutional / sectoral data (bulk deals history, sector indices, thematic baskets)
- More reliable India-specific **event/news enrichment** than RSS fallback

### D. Job Agent

**Already covered**
- Nothing production-grade in current repo

**Gaps**
- A real **remote / tech jobs feed**
- Search/filter metadata (company, remote flag, location, seniority)
- Scheduled harvesting + dedupe

## 6. Duplicate detection

1. **NSE FII/DII duplicated**
   - `fetch.py:get_fii_dii()`
   - `nse_data.py:get_fii_dii()`
2. **Corporate actions duplicated**
   - `nse_data.py:get_corporate_actions()`
   - `corp_actions.py:fetch_nse_corp_actions()` (+ BSE fallback)
3. **Yahoo Finance REST duplicated in many places**
   - `market_data.py`, `price_fetcher.py`, `entry_report.py`, `holdings_advisor.py`, `paper_engine.py`, `ipo.py`
4. **Google News RSS duplicated**
   - `news_client.py`
   - `news_sentiment.py`
5. **`mfapi.in` client logic duplicated**
   - `external_apis.py`
   - `mf_tracker.py`
6. **Direct `yfinance` bypasses the intended provider abstraction**
   - across pretrade, batch pretrade, reports, sector rotation, PEAD, multibagger services, etc.

## 7. Recommended architecture (provider abstraction)

### Recommended provider layers

1. **`market_data.py` remains the only price/ohlcv facade**
   - `Primary`: Angel One
   - `Secondary`: Yahoo REST
   - `Tertiary`: yfinance
   - Eliminate direct Yahoo REST wrappers elsewhere.

2. **Create one `news_provider` facade**
   - `Primary`: MarketAux (if activated)
   - `Secondary`: GNews
   - `Fallback`: Google News RSS
   - Merge `news_sentiment.py` into the same layer.

3. **Create one `events_provider` facade**
   - NSE corporate actions / block deals / FII-DII
   - future earnings-provider slot
   - retire `fetch.py` duplication and likely fold `corp_actions.py` into this layer.

4. **Create one `fundamentals_provider` facade**
   - `Primary`: current `screener_in.py` scrape for India-specific ownership/ROCE
   - `Secondary`: yfinance for broad info/financials
   - explicit “data quality” field per metric

5. **Keep inactive providers behind feature flags**
   - `MARKETAUX_KEY`, `CALENDARIFIC_KEY`, `MARKETSTACK_KEY`, etc.
   - do not scatter provider-specific calls across UI/decision modules.

## 8. Final scored table (candidate APIs)

Scoring weights used: gap solved 30, freshness 20, India/NSE 15, reliability 10, free/affordable 10, stability 5, low complexity 10.

| API | Verified during audit | Best fit | Score /100 | Verdict |
|---|---|---|---:|---|
| Arbeitnow | Yes | D. Job Agent | **74** | Strong add for job discovery |
| SmartAPI | Yes | A. NSE AI Terminal | **72** | Best India market-data path, but already present; consolidate rather than add competitors |
| GNews | Yes | C. Intel / pretrade news | **68** | Keep using; could expand coverage into Intel tab |
| MarketAux | Endpoint only, India content not fully verified | C. Intel / pretrade news | **66** | High potential, but needs key activation + live India validation |
| Indian Mutual Fund (`mfapi.in`) | Yes | C. Intel macro / MF proxy | **56** | Useful niche macro overlay, not a core screener data source |
| API Setu | Portal only | D. Job Agent / India open data | **35** | Exploratory only; not a market-data solution |
| NewsData | Endpoint only | C. Intel news | **34** | Possible alternative, but unverified India relevance here |
| Marketstack | Endpoint only | A. OHLCV fallback | **33** | Redundant unless Yahoo/yfinance failure becomes material |
| Alpha Vantage | Demo only | A. OHLCV fallback | **31** | Weak India verification; daily limit low |
| Finnhub | Live but weak India behavior | A. Earnings calendar | **28** | Current India symbol behavior does not justify relying on it |
| AI Dev Jobs | Blocked (`403`) | D. Job Agent | **24** | Could not verify from current network |
| Twelve Data | Live, but NSE time series blocked on current plan | A. OHLCV fallback | **22** | Metadata says NSE exists; pricing plan blocks the useful endpoint |
| freehire | Tried path returned `404` | D. Job Agent | **21** | Not verified |
| GraphQL Jobs | DNS failed | D. Job Agent | **18** | Not usable from current environment |
| Artificial Intelligence Jobs | Tried path returned `404` | D. Job Agent | **17** | Not verified |
| Noozra | Blocked (`403`) | C. News | **15** | Not usable from current environment |

## 9. Top 3 APIs to integrate next

1. **Arbeitnow**
   - Solves: **JOB AGENT** has no working feed today.
   - Exact gap closed: remote/tech job discovery with live JSON and no auth.

2. **MarketAux**
   - Solves: **INTEL TAB / pretrade** still rely on generic keyword news.
   - Exact gap closed: ticker-tagged stock news + entity sentiment.
   - Condition: activate key and validate India/NSE article quality first.

3. **SmartAPI (expand/consolidate current use, not a brand-new add)**
   - Solves: **SWING SCREENER** still bypasses the preferred provider in many places.
   - Exact gap closed: reduce Yahoo/yfinance fragility by routing more live price/ohlcv access through the existing India-native provider.

## 10. APIs to NOT add (now)

- **Finnhub** — India equity symbol behavior was inconsistent in live probes; current fallback likely ineffective for NSE earnings.
- **Twelve Data** — current key/plan exposes NSE metadata but blocks NSE time-series endpoint actually needed.
- **Marketstack** — another paid OHLCV fallback with unverified India usefulness; adds duplication before abstraction cleanup.
- **Alpha Vantage** — low daily quota and no practical India verification in this audit.
- **NewsAPI** — duplicate role vs GNews; current key is empty.
- **Calendarific** — holiday helper exists but is not wired into production flow; not an urgent gap.
- **AI Dev Jobs / Artificial Intelligence Jobs / freehire / GraphQL Jobs / Noozra** — could not be verified as usable from the current environment.

---

## Bottom line

The repo already has **more providers than it cleanly governs**. The biggest need is **provider rationalization**, not indiscriminately adding more APIs. The best near-term moves are:

1. consolidate around `market_data.py` and `nse_data.py`,
2. activate one better news provider (`MarketAux`) if India quality checks pass,
3. add **one** verified jobs feed (`Arbeitnow`) for the JOB AGENT.
