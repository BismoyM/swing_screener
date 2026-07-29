# Review Action Items

Derived from `REVIEW_REPORT.md` and `PARITY_VERIFICATION.md`. This is a
prioritisation document only; it makes no production-code changes.

## MUST FIX

| File | Reason | Risk | Effort | Recommendation |
|---|---|---|---|---|
| `CHANGELOG.md` | Commit 15f41fc replaces the complete version history with one Unreleased entry. | Loss of release/migration history; inaccurate audit trail. | S | Restore the parent changelog, then append a concise entry for the verified fixes. |
| `dashboard.py` | New IPO renderer sends scraped values through `unsafe_allow_html=True` without escaping. | Malformed or untrusted upstream text can break the page or be rendered as markup. | S | Revert the custom IPO HTML hunk to the DataFrame renderer, or create a shared, escaped view model before reintroducing it. |
| `dashboard.py` | `_action_badge()` accepts exact `APPLY`/`AVOID`, while `ipo.py` returns `APPLY ✓`/`AVOID ✗`. | Current IPO actions display as neutral; user can misread the recommendation. | S | Revert the IPO rewrite now; if retained later, normalise recommendation values in a shared model and test actual strings. |
| `dashboard.py`, `ipo.py` | Dashboard IPO rewrite hides material report fields: GMP trend, estimated listing, visible reasoning, SME context, and disclaimers. | Confirmed dashboard/email parity regression in a decision-support screen. | M | Revert the rewrite; reimplement only from a complete shared IPO presentation model. |
| `universe_cache.json` | New generated cache declares v2 while current writer produces v3, and it changes the live watchlist scope in a bug-fix commit. | Silent production universe change and stale/missing health metadata. | S | Remove the cache from this commit. Regenerate and separately review a v3 snapshot only if committing cache data is a deliberate policy. |
| `universe.py`, `config.py` | Cache readers do not validate `cache_version`; both accept the committed v2 snapshot. | Future schema changes can silently serve incompatible cache data. | S | Add version validation in a separately scoped fix: rebuild/fallback when the version is not current. |
| `dashboard.py`, `eod_report.py` | Portfolio presents static entry-to-stop distance and live close-to-stop proximity in adjacent contexts. | Divergent alert semantics can cause an incorrect trading decision. | M | Define two explicitly named shared metrics, or show only the live EOD alert where action is implied. Add contract tests. |

## SHOULD FIX

| File | Reason | Risk | Effort | Recommendation |
|---|---|---|---|---|
| `decision_engine.py` | Concentration penalty now changes diversification score without an approved policy or boundary tests. | Unexpected risk-score changes; violates the project constraint against unneeded scoring changes. | S | Document expected scores at 0/25/40/50/100% concentration and add tests before keeping the change. |
| `holdings_advisor.py`, `dashboard.py` | `score` is an arbitrary action-to-number mapping, not a computed analytical score; unavailable data renders as `None`. | Misleading decision signal and degraded dashboard display. | S | Rename to “Action rank” or design a genuine shared score with documented inputs; render `None` as `—`. |
| `weekly_review.py` | Arithmetic now uses `CAPITAL`, but human-readable output still says `₹3L`; `MAX_POSITIONS` import is unused. | Incorrect report text after a capital change; minor code drift. | S | Use a shared formatted capital label everywhere and remove/import `MAX_POSITIONS` only where used. |
| `weekly_review.py`, `journal.py` | Case-sensitive `CLOSED` queries exclude any historical/manual lowercase `closed` records. | Historical weekly data can disappear. | S | Confirm DB history; normalise existing statuses via migration or query case-insensitively. |
| `dashboard.py` | EOD TTL changed from 900 to 60 seconds without provider-load/error measurement. | Higher yfinance requests and intermittent dashboard failures/rate limiting. | S | Keep only if freshness is required; instrument cache/provider failures and test behaviour under unavailable data. |
| `dashboard.py` | Entry collapse controls add stateful UI logic unrelated to the stated fixes and have no rendering test. | UI regressions and a harder-to-bisect mixed commit. | S | Split into a separate UX change or revert for now. |
| `dashboard.py`, `morning_brief.py`, `decision_engine.py`, `plan_engine.py` | Morning Brief and dashboard independently orchestrate market, holdings, breadth, opportunities, exits, plan, and allocation. | Values can drift by timing/cache policy; architecture violates single shared report data source. | L | Introduce a report-data builder that both email and dashboard consume. |
| `dashboard.py`, `report.py`, `opportunity_finder.py` | Screener dashboard omits legacy-report market context, fundamentals, event data, sector heatmap, summary table, and near-misses. | Incomplete report parity; users see a materially weaker dashboard view. | L | Define the complete Screener report model and render its fields on both surfaces. |
| `dashboard.py`, `entry_report.py` | Entry dashboard omits slots, best score, confidence, verdict sentence, skip group, decision inputs, T2/holding/earnings fields, and some alert data. | Incomplete Entry Report parity. | M | Add missing fields to an Entry view model and contract-test each output field. |
| `dashboard.py`, `eod_report.py` | EOD dashboard omits setup/position attributes, mover close prices, PF/expectancy, date, and detailed next-day instructions. | Incomplete EOD Review parity. | M | Render all EOD producer fields or explicitly scope a separate compact view; parity requirement favours rendering all. |
| `dashboard.py`, `weekly_review.py` | Weekly dashboard omits holding days, biggest mistake, losses/percent, net-after-tax, next-week plan, and several tax/lesson fields. | Incomplete Weekly Review parity. | M | Return a complete weekly model and render all fields in Journal. |
| `dashboard.py`, `health_report.py` | Health dashboard omits build timing/counts/failures, previous-build comparison, and delivery rates. | Operational health is less diagnosable in dashboard than email report. | M | Render the entire health data contract, including zero and unavailable states. |
| `dashboard.py`, `report.py`, `ipo.py` | IPO dashboard omits trend, estimate, visible reason, type/risk context, and disclaimers. | IPO report parity and risk context are incomplete. | M | Reuse a shared IPO model and preserve all email/report fields. |
| `dashboard.py`, `report.py`, `portfolio.py` | Long-term portfolio dashboard omits price, 1D/1M return, RS, RSI, momentum, allocation breakdown, and legacy warnings. | Portfolio Management parity remains incomplete. | M | Consolidate long-term holdings into a shared portfolio model, then render it in dashboard and report. |
| `holdings_advisor.py`, `notify.py` | Analysis module imports `HOLDINGS` from delivery module. | Dependency-direction violation and potential import/credential coupling. | M | Move holdings configuration/model to a neutral config/data module and import it from both layers. |
| `decision_engine.py`, `config.py`, `notify.py` | Sector/holdings metadata is duplicated in `SECTOR_MAP_LITE`, `SECTOR_MAP`, and holdings data. | Future stale mappings and incorrect concentration reports. | M | Establish one holdings-sector source of truth; derive all maps from it. |
| `dashboard.py`, tests | Dashboard tests do not execute Streamlit rendering or verify producer-to-renderer data contracts. | Parity and UI regressions pass despite 212 green tests. | L | Add renderer contract tests and targeted producer regression tests; avoid reimplementing production helpers inside tests. |
| `weekly_review.py`, `eod_report.py`, `journal.py`, `holdings_advisor.py`, `drawdown.py` | Verified fixes have no focused regression tests. | A future edit can reintroduce the repaired defects unnoticed. | M | Add tests for uppercase close status, VIX symbol/result, setup-stat query, config capital usage, and score display semantics. |
| Multiple report modules | Broad `except Exception` converts data failures into empty/zero output. | False “no action/no data” states hide production failures. | M | Return structured error state alongside data and render it consistently on email and dashboard. |

## NICE TO HAVE

| File | Reason | Risk | Effort | Recommendation |
|---|---|---|---|---|
| `dashboard.py` | Raw UI helper/CSS debt (`_verdict_badge`, `.verdict-*`) remains unused. | Maintenance noise; low functional risk. | S | Remove dead helpers/styles or adopt them consistently in a dedicated UI cleanup. |
| `dashboard.py` | Several report blocks use `unsafe_allow_html` for internal strings beyond the new IPO change. | Existing robustness/accessibility debt. | M | Gradually escape dynamic values and prefer native Streamlit components/shared render helpers. |
| `dashboard.py` | Mobile layout uses many four/five-column grids and dense tables. | Poor mobile usability. | M | Add responsive layouts and test a narrow viewport after parity work. |
| `health_report.py`, `dashboard.py` | API-failure panel is generally unreachable because `get_health_data()` does not provide `api_failures`. | Dead/unclear operational UI. | S | Either populate the field in the health model or remove the dashboard-only block. |
| `TEST_SUMMARY.md`, `UI_REVIEW.md` | Commit rewrites prior review documents rather than preserving their history. | Documentation drift, not runtime risk. | S | Keep reviews dated and append-only, or archive prior versions. |
| `BUG_REPORT.md` | Added report contains trailing whitespace and fixed findings mixed with open ones. | Documentation quality only. | S | Mark fixed items explicitly and run Markdown/whitespace cleanup. |

## FALSE POSITIVE

| File | Reason | Risk | Effort | Recommendation |
|---|---|---|---|---|
| `eod_report.py` | The VIX change from `^NSEBANK`/`INDIAVIX.NS` to `^INDIAVIX` is a genuine correction and matches existing project usage. | None from the change itself. | S | Keep; add a mocked regression test. |
| `journal.py` | Adding `pattern_snapshot` to the query is a genuine repair. Earlier wording called the missing SQLite Row field a `KeyError`; it is typically an `IndexError`, but that does not invalidate the fix. | None from the change itself. | S | Keep; add a database-backed regression test. |
| `drawdown.py`, `journal.py` | Importing `CAPITAL` from `config.py` correctly removes local hardcodes and introduces no circular import in the inspected dependency path. | None from the change itself. | S | Keep. |
| `decision_engine.py` | Removing E2E, HEG, and KSHINTL matches the current eight-symbol `notify.HOLDINGS` list. | None for the current portfolio. | S | Keep; later eliminate the duplicate map as a SHOULD FIX item. |
| `weekly_review.py` | The three uppercase `CLOSED` predicates and the Net After Tax quote repair are functionally correct for journal rows written by `close_trade()`. | Legacy lowercase status compatibility remains a separate SHOULD FIX. | S | Keep the fixes; handle historical data compatibility separately. |
| `dashboard.py` | `MAX_POSITIONS` display substitution and “Tight Stop” wording are correct, narrow fixes. | None from the changes themselves. | S | Keep. |
