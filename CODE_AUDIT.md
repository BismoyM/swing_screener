# CODE_AUDIT.md — NSE Swing Screener

_Per-module static audit from a full read of the codebase. Line numbers are approximate anchors. No source was modified. Severity: HIGH (correctness/crash-prone), MEDIUM (maintainability/latent bug), LOW (style/cosmetic)._

## Cross-cutting findings (apply to many modules)

| Category | Detail |
|----------|--------|
| Duplicated logic | RSI/EMA/ADX/ATR/volume recomputed in `screener.py`, `pretrade_check.py`, `batch_pretrade.py`, `opportunity_finder.py`, `holdings_advisor.py`, `stock_check.py`, `exit_signals.py`, `portfolio.py` — none reuse `technical.py`. |
| Hardcoded config | `300_000`, `3_000`, `5`, `120_000`, `1.5` scattered across ≥8 modules instead of `config`. |
| Falsey-zero bug | `if price` / `if vix` / `if ema21` / `if t1` treat legitimate `0.0` as missing across fetch/breadth/exit_signals/batch_pretrade/risk. |
| Broad except | `except Exception: pass` masking yfinance/scrape failures in fetch/ipo/screener_in/holdings_advisor/sector_rotation/news_sentiment. |
| Python 3.10 syntax | `X`-or-`None` union appears **only in docstrings** (breadth:44, decision_engine:148-149,289, weekly_review:240-243, entry_report:356) — not executable, safe on 3.9 but should be `Optional[X]` for clarity. No `match/case` anywhere. |
| No caching | fetch/breadth/opportunity_finder/holdings_advisor/sector_rotation/ipo re-hit yfinance each call. |

---

### MODULE: config.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 8 | LOW | Naming | `ATR_STOP_MULTIPLIER` but downstream code expects `ATR_MULTIPLIER` | Standardize one name; re-export alias |
| 2 | 70 | MEDIUM | Divergence | `MIN_SCORE=40` here, but `opportunity_finder.MIN_SCORE=60` and `ENTRY_REPORT_MIN_SCORE=70` — three different "min scores" | Namespace them clearly |

---

### MODULE: journal.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 329-337 | HIGH | Runtime crash | `get_stats_by_setup` reads `row['pattern_snapshot']` but SELECT never returns it and `add_trade` never writes it -> KeyError | Add column to SELECT + populate or drop read |
| 2 | 136-137 | MEDIUM | Div-by-zero | `pnl_pct = (exit/entry-1)*100` unguarded when `entry_price==0` | Guard `entry_price>0` |
| 3 | 199, 387 | HIGH | Hardcoded | `_CAPITAL = 300_000.0` literal | `from config import CAPITAL` |
| 4 | 371-373 | LOW | Off-by-one | `median = sorted[len//2]` is upper-median for even counts | Use `statistics.median` |
| 5 | 64-68 | MEDIUM | Dead migration | `pattern_snapshot` migrated but never written | Wire into `add_trade` |
| 6 | — | LOW | Dead code | `get_stats_by_setup`, `get_edge_analytics`, `delete_trade` have no internal callers (CLI/dashboard only) | Confirm external use |

---

### MODULE: fetch.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 7 | LOW | Unused import | `import pandas as pd` never used | Remove |
| 2 | 135 | MEDIUM | Data error | `round(info.get('trailingPE',0) or 0,1)` masks missing PE as 0.0 | Return None on missing |
| 3 | 187-201 | MEDIUM | Missing error handling | `get_fii_dii` ignores HTTP status before API call | Check status/raise |
| 4 | 231-233 | MEDIUM | Logic | `if fii_net==0 and dii_net==0` conflates real zero with parse failure | Track parse success separately |
| 5 | 41,25,151,154,187,285 | LOW | Hardcoded | thread counts (5/3/8), min-bars (50), sleeps, timeouts | Config constants |
| 6 | 25-26 | LOW | Doc drift | comment says "<200 bars dropped" but code accepts `>=50` | Fix comment |

---

### MODULE: regime.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 95 | MEDIUM | Div-by-zero | `(price-e200)/e200*100` unguarded when `e200==0` | Guard denominator |
| 2 | 18-26,64-89 | LOW | Hardcoded | regime thresholds (58/42/0.60/0.35/5.0/252) | Config block |
| 3 | — | LOW | Type hints | `detect_regime` lacks annotations | Add |

---

### MODULE: technical.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 16, 35 | MEDIUM | Mutable default | `periods: list=[9,21,50,200]` mutable default args | Use tuple/None |
| 2 | 308-315 | HIGH | Runtime crash | `crossover_detected` empty df -> `diff.iloc[-1]` IndexError | Guard `len(df)` |
| 3 | 195 | MEDIUM | NaN/inf | `BB_Width = .../mid` when `mid==0` | Guard |
| 4 | 243 | MEDIUM | Div-by-zero | `(Close-High52W)/High52W*100` when High52W==0 | Guard |
| 5 | — | LOW | Perf | recomputes rolling indicators each call; no memoization | Cache per-symbol |

---

### MODULE: drawdown.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 21 | HIGH | Hardcoded | `CAPITAL = 300_000` literal | Import config |
| 2 | 99,126 | MEDIUM | Hardcoded | `0.01` risk, `3000` fallback | Import config |
| 3 | 64 | LOW | Div-by-zero | `drawdown/CAPITAL*100` crashes if CAPITAL==0 | Guard |
| 4 | 43-47 | LOW | Perf | reads entire closed-trades table each call | Cache/limit |

---

### MODULE: ipo.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 352-355 | MEDIUM | Data corruption | `sync_ipo_watchlist` writes JSON non-atomically | Write temp+rename |
| 2 | 257-319 | MEDIUM | Silent failure | no schema validation; markup change -> empty result | Validate/log |
| 3 | 174-238 | LOW | Perf | per-IPO 3-attempt ticker probing in threads | Cache |
| 4 | 252,161,227,297 | LOW | Hardcoded | timeouts/retries/slices | Config |

---

### MODULE: learning.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 293-294 | LOW | Off-by-one | `idx = day_of_year % len` rotates from index 1 on day 1 | Use `(day-1)%len` if 0-start desired |
| 2 | — | LOW | Type hints | public funcs lack annotations | Add |

---

### MODULE: universe.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 34 | LOW | Unused import | `pandas as pd` unused | Remove |
| 2 | 260,302-304,323-324 | MEDIUM | Timezone | naive `datetime.now()` compared via `fromisoformat` — DST/zone drift | Use tz-aware IST |
| 3 | 132-160 | MEDIUM | Fragile | `_download_batch` shape handling for single vs multi ticker | Normalize |
| 4 | 49-53 | LOW | Hardcoded | CACHE_TTL/liquidity thresholds | Already module consts; fine |

---

### MODULE: breadth.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 63 | MEDIUM | Falsey-zero | `if vix and vix>20` drops legit `vix=0.0` | `if vix is not None` |
| 2 | 207-236 | MEDIUM | KeyError | `print_breadth_panel` direct indexing assumes all keys | Use `.get` |
| 3 | 128-131 | LOW | Dead code | single-ticker branch unreachable (8 sectors) | Remove |
| 4 | 92-123 | LOW | Perf | yfinance every call, no cache | Cache/TTL |

---

### MODULE: patterns/*
| # | File:Line | Severity | Category | Description | Fix |
|---|-----------|----------|----------|-------------|-----|
| 1 | cup_handle.py, darvas.py | MEDIUM | Dead/stub | always return not-detected; occupy registry | Remove from registry or implement |
| 2 | _legacy_patterns.py | MEDIUM | Duplication | duplicates old pattern logic; still exported via `__init__` | Consolidate |
| 3 | vcp.py | LOW | Dead var | `latest_low` unused; `df_weekly` arg unused | Remove |
| 4 | ema_pullback.py:55,85-87 | MEDIUM | Redundant | duplicate `if not (touched or below_ema)` check | Remove one |
| 5 | ema_pullback.py | MEDIUM | Div-by-zero | `(recent_low-ema21)/ema21` when ema21==0 | Guard |
| 6 | stage.py | LOW | Off-by-one | `sma40_series.iloc[-10]` "10 weeks ago" fragile on len==10 | Guard length |
| 7 | vcp.py, ema_pullback.py | LOW | NaN | `np.mean(vols[-20:-5])` NaN on short/NaN arrays | Guard |
| 8 | base.py | LOW | Type hints | `BasePattern.detect()` args untyped | Add |

---

### MODULE: screener.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | — | MEDIUM | Duplication | full second screener parallel to `main.py` | Merge |
| 2 | — | MEDIUM | Missing error handling | `ticker.history()` exceptions not caught | try/except |
| 3 | 420,252,1.5,45,72,0.70 | LOW | Hardcoded | thresholds should be config | Import config.CRITERIA |
| 4 | top | LOW | Side effect | global `warnings.filterwarnings('ignore')` | Scope it |

---

### MODULE: screener_in.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | fetch_company | MEDIUM | Broad except | hides all scraping/parse failures | Narrow + log |
| 2 | — | MEDIUM | Falsey-zero | `promoter_pct or meta.get(...)` treats 0 as missing | `is None` check |
| 3 | — | LOW | Hardcoded | `0.3` sleep, timeout 12, max_workers 4 | Config |
| 4 | _parse_roce | LOW | Silent None | returns None silently when section missing | Log |

---

### MODULE: opportunity_finder.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 32-33 | HIGH | Hardcoded | `MIN_SCORE=60`, `ATR_MULTIPLIER=1.5` redefined locally | Import config |
| 2 | 372 | HIGH | Hardcoded | `int(120_000 / ...)` deployment cap literal (40% of 300k) | Derive from config |
| 3 | ~ | HIGH | Hardcoded | `int(3000 / risk_per_unit)` risk literal | config.RISK amount |
| 4 | _score_stock | MEDIUM | NaN/inf | `100-100/(1+gain/loss)` inf when loss==0; `atr.iloc[-1]` NaN | Guard |
| 5 | get_top_opportunities | MEDIUM | Fragile | `raw[ticker] if ticker in raw` fails with MultiIndex | Normalize |
| 6 | _why_narrative | LOW | Unused param | `score` unused | Remove |

---

### MODULE: exit_signals.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | check_exit_signal | HIGH | KeyError | direct `trade['entry_price'/'stop_loss'/'shares'/'entry_date']` | `.get` + validate |
| 2 | — | MEDIUM | Falsey-zero | `if ema21`, `if t1` treat 0.0 as missing | `is not None` |
| 3 | fromisoformat | MEDIUM | Data error | `date.fromisoformat(entry_date)` fails on non-ISO/datetime string; `days_held=0` hides it | Parse robustly |
| 4 | print_exit_report | MEDIUM | KeyError | assumes `trade['target_1']` etc | `.get` |
| 5 | — | LOW | Note | symbol correctly nested at `r['trade']['symbol']` (no wrong access in this file) | — |

---

### MODULE: holdings_advisor.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | import | HIGH | Layering | imports `HOLDINGS` from `notify` (upward import) | Move to config/holdings.py |
| 2 | _compute_indicators | MEDIUM | NaN/inf | RSI div-by-zero when loss==0; ATR NaN | Guard |
| 3 | resistance calc | MEDIUM | Logic | "52w" from only 60 bars; `min(20d,52w)` can collapse | Fix window |
| 4 | skip_fundamentals=False | MEDIUM | Perf | `yf.Ticker().info` very slow per holding | Keep skip default |

---

### MODULE: health_report.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | _delivery_health | MEDIUM | Fragile | regex log parsing assumes exact shape | Structured logs |
| 2 | — | MEDIUM | Type error | `sr = bs.get('success_rate',100.0)` may be str -> `sr<95.0` fails | Coerce numeric |
| 3 | _DIR | LOW | Dead code | unused variable | Remove |

---

### MODULE: risk.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | calculate_trade | HIGH | Div-by-zero | `position_val/capital*100` if capital==0 | Guard |
| 2 | portfolio_risk_check | HIGH | Div-by-zero | `total_deployed/capital`, `total_risk/capital` | Guard |
| 3 | entry_zone | MEDIUM | Falsey-zero | `ema21=0` treated as absent | `is not None` |
| 4 | — | LOW | Hardcoded | 1.5/0.005/0.25/1%/40-40-20/5 max positions | Import config |

---

### MODULE: portfolio.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 6 | LOW | Unused import | `pandas as pd` unused | Remove |
| 2 | rsi calc | MEDIUM | Logic | loss==0 -> RSI 50.0 masks strong uptrend | Handle inf |
| 3 | — | MEDIUM | Duplication | RSI/EMA duplicated | Reuse technical |

---

### MODULE: pretrade_check.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 37 | HIGH | Hardcoded | `CAPITAL=300_000`, `MAX_POS`, `BASE_RISK` literals | Import config |
| 2 | 255 | HIGH | KeyError | `same[0]['id']`, `t['symbol']` unguarded | `.get`/validate |
| 3 | run_pretrade_check | HIGH | KeyError | `drawdown['size_multiplier'/'alert_level'/'effective_risk']` | `.get` |
| 4 | stop_pct | MEDIUM | Div-by-zero | `risk_per_share/entry_price` if entry==0 | Guard |
| 5 | _fetch_stock_data | MEDIUM | Div-by-zero | `today/20d_mean` and RSI loss==0 | Guard |
| 6 | 298 | LOW | Dead var | `atr`, `ema50` computed but unused | Remove |
| 7 | import sys | LOW | Unused import | `sys` not used | Remove |
| 8 | entry/stop/shares | MEDIUM | Falsey-zero | `if entry_price and stop_price and shares` treats 0 as missing | `is not None` |

---

### MODULE: batch_pretrade.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | import | LOW | Unused import | `yfinance as yf`, `sys`, `_check_earnings` unused | Remove |
| 2 | _check_one | MEDIUM | KeyError | `t['symbol']` on open trades | `.get` |
| 3 | — | MEDIUM | Falsey-zero | `r['price'] if r['price'] else '—'` treats 0 as missing | `is not None` |
| 4 | effective_risk | LOW | Dead var | computed but unused | Remove |
| 5 | run_batch | LOW | Dead data | `failed_fetch` collected, never reported | Report/remove |
| 6 | max_workers=30 | LOW | Hardcoded | thread count | Config |

---

### MODULE: stock_check.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | pct_above_ema21 | MEDIUM | Div-by-zero | `(price/ema21-1)*100` if ema21==0 | Guard |
| 2 | _verdict | MEDIUM | KeyError | assumes `ind['price'/'ema21']` | `.get` |
| 3 | — | LOW | Hardcoded | 80d, score/EMA/RSI/vol/ADX thresholds | Config |
| 4 | — | MEDIUM | Duplication | overlaps opportunity_finder scoring | Reuse |

---

### MODULE: sector_rotation.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | get_sector_strength | MEDIUM | KeyError | `downloads[ticker]['Close']` on data-shape/network issue | try/except |
| 2 | single-ticker branch | LOW | Dead code | unreachable (8 sectors) | Remove |
| 3 | — | LOW | Hardcoded | tickers + thresholds | Config |

---

### MODULE: news_sentiment.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | get_news_sentiment | MEDIUM | Broad except | returns neutral for all failures | Narrow/log |
| 2 | — | LOW | Note | not referenced by dashboard/reports — possibly unused feature | Confirm usage |

---

### MODULE: backtest.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | import | LOW | Unused import | `numpy as np`, `sys` unused | Remove |
| 2 | run_backtest | MEDIUM | Logic | `avg_pf = sum/len(results)` distorts with inf PFs / 0 finite | Filter finite |
| 3 | atr_col fallback | LOW | Logic | `[0]*len` fallback distorts stop calc | Guard |
| 4 | — | LOW | Hardcoded | 200/5.0/20/1.5 | Config |

---

### MODULE: decision_engine.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 17 | LOW | Unused import | `import pandas as pd` unused | Remove |
| 2 | 23-25 | MEDIUM | Hardcoded | fallback `300_000/5/3_000` (in except block — acceptable but duplicates config) | OK as fallback |
| 3 | 217 | HIGH | API footgun | `holdings_deployed=0` default silently overstates cash if omitted | Require it / default from holdings helper |
| 4 | 233-235 | MEDIUM | KeyError | `drawdown_stats['effective_risk']` direct index | `.get` |
| 5 | 280 | LOW | Unused param | `drawdown_stats` unused in `get_portfolio_health` logic | Remove or use |
| 6 | 373+ | MEDIUM | KeyError | `build_ai_summary` direct `market[...]` indexing | `.get` |
| 7 | 76,80,92,22,17 | LOW | Hardcoded | regime/VIX thresholds | Config |

---

### MODULE: plan_engine.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 19-21 | MEDIUM | Hardcoded | fallback `300_000/5/3_000` | OK as fallback (in except) |
| 2 | 98-102 | MEDIUM | KeyError | `r['trade']['symbol']` in review_needed | guard nested |
| 3 | format_opportunities_html | MEDIUM | Fragile | expects `chart_patterns` items with `.detected/.NAME/.pattern_quality` | Guard |
| 4 | many | LOW | Hardcoded | 1.5/68/1.3/90/80/70/75/50 thresholds | Config |
| 5 | get_risk_warnings | LOW | Contract | returns list of `(severity,message)` tuples — callers must not `.get()` | Document/type |

---

### MODULE: entry_report.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 32 | LOW | Dead import | `ENTRY_REPORT_TOP_PRIORITY` imported, unused | Remove |
| 2 | 88-111 | MEDIUM | Timezone | `_time_in_zone_label` hard 15:30 IST cutoff vs yfinance tz | Normalize IST |
| 3 | 163-208 | MEDIUM | Timezone | `_verdict_sentence` naive `datetime.now()` | Use tz-aware |
| 4 | 483-497 | HIGH | KeyError | open_alerts loop direct `t['symbol'/'entry_price'/'stop_loss']` | `.get`/validate |
| 5 | formatters | MEDIUM | KeyError | many direct `o['symbol'/'zone_low']` accesses | `.get` |
| 6 | 727 | LOW | Naming | `ENTRY_REPORT_MIN_SCORE=70` vs config.MIN_SCORE=40 | Namespace |

---

### MODULE: eod_report.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 97-136 | HIGH | KeyError | positions loop direct `t['symbol'/'entry_price'/'stop_loss'/'shares']` | `.get`/validate |
| 2 | 109 | MEDIUM | Div-by-zero | `mtm_pct=(close/entry-1)*100` if entry==0 | Guard |
| 3 | 35-45 | MEDIUM | Dead/wrong | `_fetch_nifty_eod` tries `^NSEBANK` as "VIX" first | Remove wrong attempt |
| 4 | 110 | LOW | Dead var | `risk_per_unit=entry-stop` computed, unused | Remove |

---

### MODULE: weekly_review.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 370,395,433,584,616 | HIGH | Hardcoded | literal `300_000` in % math (NOT fallback) | Import config.CAPITAL |
| 2 | 303 | HIGH | Hardcoded | `slots = max(0, 5 - open_)` literal 5 | config.MAX_POSITIONS |
| 3 | 201-206 | MEDIUM | Data error | STCG uses string date compare `str(exit_date) >= fy.isoformat()` | Parse dates |
| 4 | 240-243 | LOW | Docstring 3.10 | `float`-or-`None` in docstring | Use Optional |

---

### MODULE: morning_brief.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 268-295 | MEDIUM | Layering | `format_morning_html` leaks business logic (computes holdings_deployed, plan, position_data) vs ADR-011 | Move to engine |
| 2 | 37-66 | MEDIUM | KeyError | `stats[...]`, `drawdown_stats[...]`, trade keys assumed present | `.get` |
| 3 | 304-307 | LOW | Note | lesson uses correct `title/body/application` keys — OK | — |

---

### MODULE: report.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 235-420 | MEDIUM | KeyError | `print_candidate` direct `stock['symbol']`, `trade[...]` | `.get` |
| 2 | 617 | MEDIUM | Logic | `zip(candidates, trades)` silently truncates on mismatch | Assert equal len |
| 3 | ~319 | LOW | Dead var | `hdrs` in `print_candidate` unused | Remove |

---

### MODULE: notify.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 35-62 | HIGH | Layering | `HOLDINGS`/`HOLDINGS_META` live in presentation but consumed by analysis/decision | Move to data module |
| 2 | 1171-1245 | HIGH | Fragile | `parse_output()` depends on exact stdout format | Return structured data from main |
| 3 | 1128-1167 | MEDIUM | No retry | SMTP/Telegram single catch-all, no backoff | Add retry |
| 4 | 1374-1616 | MEDIUM | KeyError | email/telegram builders assume candidate keys | `.get` |
| 5 | 165-168,1070-1079,1160 | MEDIUM | Timezone | mixes `datetime.now()` and `utcfromtimestamp()` | Normalize IST |
| 6 | 1159 | LOW | Hardcoded | SMTP host/port literal | Config |

---

### MODULE: automate.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 206-215 | LOW | Doc drift | usage string omits `health` mode (which is handled) | Update usage |
| 2 | — | LOW | — | clean dispatcher, minimal issues | — |

---

### MODULE: main.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 251-341 | MEDIUM | Broad except | `get_earnings_calendar` swallows all exceptions | Narrow/log |
| 2 | 344-367 | MEDIUM | Div-by-zero | `get_watchlist_movers` divides by rolling mean, no zero-check | Guard |
| 3 | 502-588 | MEDIUM | KeyError-prone | `analyse_stock` returns None; downstream must handle | Validate |
| 4 | — | LOW | Duplication | scoring parallels `screener.py` | Merge |

---

### MODULE: dashboard/app.py (LEGACY)
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | whole file | MEDIUM | Dead code | legacy 4-tab prototype superseded by `dashboard.py` | Archive/remove |
| 2 | 86-88 | MEDIUM | Logic | `analyse_stock(..., {})` empty fund dict -> fundamentals always absent | Pass real fundamentals or document |
| 3 | 189-191 | MEDIUM | Perf | `candidates.index(s)` inside loop is O(n^2) | enumerate |
| 4 | 202-204 | LOW | Dead var | `color` set, unused | Remove |

---

### MODULE: dashboard.py
| # | Line | Severity | Category | Description | Fix |
|---|------|----------|----------|-------------|-----|
| 1 | 28-29 | LOW | Hardcoded | `CAPITAL=300_000`, `MAX_POSITIONS=5` (in except fallback) | OK; keep in sync |
| 2 | 1434 | MEDIUM | Hardcoded | `/ 5` in portfolio summary (should be MAX_POSITIONS) | Use constant |
| 3 | 589-599 | LOW | Dead code | `_verdict_badge()` never called | Remove or use |
| 4 | 395-398 | LOW | Dead CSS | `.verdict-go/caution/nogo` classes unused | Remove |
| 5 | 770-772 | LOW | Note | `_exit_sym` correctly falls back to `trade.symbol` — OK | — |
| 6 | 803-804 | LOW | Note | lesson uses `body`/`title` first then dead fallbacks — OK but redundant | Trim fallbacks |
| 7 | 693-879,1373-1593 | MEDIUM | Long function | tab bodies >100 lines, deep nesting | Extract render fns |

**Positive notes (anti-patterns already handled in dashboard.py):** plan keys use `overall_action`/`avoid_rules`/`regime` (716-719); risk warnings handled with `isinstance` str/tuple checks (751-766); `_load_market` passes `holdings_deployed=hd` (417-421); charts use `use_container_width=True` (no `width="stretch"`); no widget-key conflicts; no `match/case` or executable `X | None`.
