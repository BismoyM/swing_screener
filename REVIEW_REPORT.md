# Senior Review — commit `15f41fc`

Reviewed against parent `15f41fc^`. No production code was modified.

## Verdict

**Request changes.** The core data-layer repairs are mostly correct, but this
`fix` commit also contains unrelated UI rewrites, a committed generated cache
with an incompatible version, and destructive changelog rewriting. Those
changes violate the project's narrow parity-first scope and should not ship as
part of this commit.

The complete suite passes in this environment: **212 tests, 0 failures**. The
suite does not test the changed bug paths or render `dashboard.py`, so that is
not sufficient evidence for the behavioural changes below.

## Findings

### Must address

1. **SHOULD REVERT — `universe_cache.json`**

   This is a generated, 1,114-symbol data snapshot, not a code fix. It changes
   the production screener universe without a corresponding reviewable source
   change, provenance, or test. More importantly, it declares
   `cache_version: 2` while `universe.py` declares `CACHE_VERSION = 3`.
   `config.py` consumes the file directly and does not validate the version.
   The cache is therefore accepted even though it lacks the current
   `downloaded`, `excluded_liquidity`, and `previous_build_summary` schema
   fields. This can make health-report fields misleading and silently changes
   what the screener scans. Remove it from this bug-fix commit; regenerate it
   using the current builder only if a versioned cache is an intentional,
   separately reviewed data release.

2. **SHOULD REVERT — unrelated `dashboard.py` Entry and IPO rewrites**

   The claimed dashboard changes are the EOD cache TTL, the wording change,
   and `MAX_POSITIONS`. The commit also adds 150+ lines of Entry group collapse
   UI and replaces the IPO DataFrames with custom `unsafe_allow_html` grids.
   These are unconnected to the stated fixes and have no rendering tests.

   The IPO rewrite regresses safety and robustness:

   - External/scraped values (`name`, `status`, `dates`, recommendation, and
     `rec_reason`) are interpolated into HTML without escaping at
     `dashboard.py:1888`, `1931-1943`, and `1998-2010`. The prior DataFrame
     renderer escaped content.
   - `ipo._assess()` produces `APPLY ✓` and `AVOID ✗`, but `_action_badge()`
     accepts only exact `APPLY`/`AVOID`. Current recommendations therefore fall
     through to the neutral badge rather than their intended action colour.
   - Recent-listing prices are formatted as numbers unconditionally at
     `2006-2007`. `ipo.py` currently validates them, but the prior renderer
     tolerated missing or nonnumeric values; a partial upstream record now
     crashes the tab.
   - The IPO display drops email/report fields: GMP trend, estimated listing,
     recommendation reason (only a browser title attribute), type/SME risk,
     and all IPO disclaimers.

3. **SHOULD REVERT — `CHANGELOG.md` rewrite**

   The file removes the project's recorded versions 1.0–5.4 (202 deleted
   lines) and replaces them with one Unreleased entry. A changelog is normally
   append-only. This loses release history and also inaccurately says the
   dashboard only received three small changes, omitting the Entry/IPO rewrite
   in the same commit. Restore the prior history and append a correctly scoped
   entry.

4. **NEEDS REVIEW — scoring change in `decision_engine.py:326-328`**

   Applying `concentration_penalty` makes the previously dead variable affect
   output, so the implementation matches the comment. It is nevertheless a
   scoring-algorithm change, which this project explicitly treats as high-risk.
   There is no boundary test for one sector, 25%, 40%, 50%, or the zero floor;
   nor is there a documented expected score before/after. Keep only after the
   score policy is approved and tested. The corrected warning text is safe.

5. **NEEDS REVIEW — action-derived holdings `score`**

   `holdings_advisor.py:24-30,341` guarantees the key, but it does not compute
   a score from indicators. It maps a final action label to an arbitrary
   bucket. Calling this a Score in the dashboard can imply a 0–100 analytical
   score when it is merely a presentation ordering. Either label it “Action
   rank” or expose a genuine shared score. The `None` value for unavailable
   data is correct and renders as the string `"None"` in the current dashboard,
   not the intended em dash.

6. **NEEDS REVIEW — incomplete capital de-hardcoding in `weekly_review.py`**

   The numeric percentage denominators now correctly use `CAPITAL`, but the
   printed labels still say `₹3L` at lines 372, 435, and 466. Changing
   `config.CAPITAL` therefore produces correct arithmetic with false report
   text. `MAX_POSITIONS` is newly imported but unused. Use one shared formatted
   capital value when this is corrected.

### Important observations

- The weekly SQL repair is correct for the schema writer:
  `journal.close_trade()` stores `status='CLOSED'`, and all three modified
  predicates now query `CLOSED`. It will exclude any historical lowercase rows,
  so a case-normalising migration or `COLLATE NOCASE` is safer if older/manual
  data may exist.
- The VIX repair is correct relative to the rest of the project:
  `^INDIAVIX` is already used by `decision_engine.py` and `breadth.py`. The
  removed Bank Nifty fetch was unquestionably wrong.
- Selecting `pattern_snapshot` fixes the missing `sqlite3.Row` field in
  `journal.get_stats_by_setup()`. The historical exception is an `IndexError`
  for a missing Row key, not a `KeyError`; the functional repair is correct.
- Importing `CAPITAL` in `drawdown.py` and `journal.py` centralises their
  percentage calculations without introducing a circular import.
- The stale holding-sector removals match the eight symbols currently listed in
  `notify.HOLDINGS`. The underlying architecture remains fragile because
  `decision_engine` duplicates this portfolio-specific map instead of using a
  shared holdings/sector model.
- The 60-second EOD cache meets freshness expectations but increases live
  yfinance traffic by up to 15× during an active dashboard session. It is
  acceptable only with graceful provider-failure behaviour and should be
  measured; the manual refresh already offers a lower-load alternative.
- The `Tight Stop` rename is honest: this table compares entry and stop, not
  current price and stop. It does not establish report parity; the dynamic EOD
  table remains the only live stop-proximity view.

## Per-file rating

| Changed file | Rating | Review result |
|---|---|---|
| `BUG_REPORT.md` | SAFE | Documentation only. Useful findings; contains trailing whitespace and some now-fixed defects, but no runtime impact. |
| `CHANGELOG.md` | SHOULD REVERT | Destructively removes established release history and omits material dashboard changes. |
| `CODE_AUDIT.md` | SAFE | Documentation only; no execution path changed. Treat its findings as hypotheses, not proof. |
| `PERFORMANCE_REPORT.md` | SAFE | Documentation only. Recommendations require measurement before implementation. |
| `PROJECT_ANALYSIS.md` | SAFE | Documentation only; architecture snapshot is useful but will age. |
| `REPORT_PARITY.md` | NEEDS REVIEW | Documentation only, but its conclusions should not be accepted without the independent verification in `PARITY_VERIFICATION.md`. |
| `TEST_SUMMARY.md` | NEEDS REVIEW | Helpful coverage notes, but it rewrites the prior summary and overstates confidence where dashboard tests reimplement helpers instead of executing the app. |
| `UI_REVIEW.md` | NEEDS REVIEW | Useful design observations, but it replaces rather than preserves earlier concrete findings. |
| `dashboard.py` | SHOULD REVERT (unrelated portions) | TTL/label/MAX_POSITIONS are reasonable. Revert the Entry collapse controls and IPO custom-HTML rewrite from this commit; they introduce scope, robustness, and unescaped-content risks. |
| `decision_engine.py` | NEEDS REVIEW | Stale map removal and message are correct. Concentration penalty changes scoring and lacks tests/approval. |
| `drawdown.py` | SAFE | Correct single-source-of-truth import, no circular dependency found. |
| `eod_report.py` | SAFE | Correct India VIX symbol replacement. Add a mocked regression test. |
| `holdings_advisor.py` | NEEDS REVIEW | Schema repair works; action bucket presented as a score is semantically misleading. |
| `journal.py` | SAFE | Correct column selection and config reuse. Add persistence tests for the repaired path. |
| `universe_cache.json` | SHOULD REVERT | Generated behavioural data, schema-version mismatch, no provenance/test. |
| `weekly_review.py` | NEEDS REVIEW | SQL and HTML fixes are correct; stale `₹3L` strings remain and `MAX_POSITIONS` is unused. |

## Claimed-fix verification

| Claimed fix | Result |
|---|---|
| Weekly closed-trade case mismatch | **Correct**, subject to lowercase legacy-data compatibility. |
| EOD India VIX ticker | **Correct**. |
| Holdings score column | **Key exists**, but the meaning needs review. |
| Stale sector map | **Correct for current `HOLDINGS`**, but duplicated metadata remains. |
| Drawdown capital hardcode | **Correct**. |
| Journal setup stats missing column | **Correct**. |
| Journal capital hardcodes | **Correct**. |
| Concentration penalty | **Implemented correctly**, but policy/scoring change needs review. |
| Weekly capital hardcodes | **Partially correct**; display labels still hardcode ₹3L. |
| Weekly HTML quote | **Correct**. |
| EOD TTL | **Correct implementation**, operational trade-off needs review. |
| Near Stop wording | **Correct wording**, but does not solve the underlying static/dynamic divergence. |
| `/ 5` capacity text | **Correct**. |

## Architecture after the commit

The core fixes improve consistency in a few modules, but the repository is
**not materially closer to the intended “business logic → shared models →
renderers” architecture**. The dashboard continues to orchestrate providers,
format source values independently, and contain presentation-specific
calculation/interpretation logic.

### Duplicated logic and inconsistent patterns

- `dashboard.py` runs its own live loaders and invokes report producers at
  different cache intervals; Morning Brief independently recomputes the same
  market, holdings, opportunity, drawdown, and exit data.
- Open-position alert semantics differ: the Portfolio table's `Tight Stop` is
  entry-to-stop distance (`dashboard.py:1400`), while EOD uses live
  close-to-stop distance (`eod_report.py:102`). Both are shown as actionable
  portfolio information.
- Portfolio sector classification is duplicated in `SECTOR_MAP_LITE`,
  `config.SECTOR_MAP`, and holdings metadata. The commit updates only one copy.
- `holdings_advisor` imports `HOLDINGS` from `notify`, a delivery module. This
  reverses the specified dependency direction and couples analysis imports to
  credentials/delivery setup.
- UI-specific score buckets in `holdings_advisor` are a data model created only
  to satisfy the dashboard rather than a shared, documented business metric.
- The new IPO renderer duplicates formatting and action interpretation instead
  of consuming an HTML/view model shared with the email/report renderer.

### Dead code and debt

- `weekly_review.MAX_POSITIONS` is unused after this commit.
- `dashboard._verdict_badge()` and `.verdict-*` CSS remain unused.
- Broad `except Exception: return []/{}` paths in reports hide data failures;
  this makes false “no data/no action” states difficult to distinguish from a
  healthy zero result.
- Tests validate many modules in isolation, but no test checks the repaired SQL
  case path, VIX symbol, cache schema, score semantics, shared data contracts,
  or dashboard/email value equality.
- The committed cache and large audit-document rewrite make this mixed-purpose
  commit harder to bisect and review.

## Recommended disposition

Split the work before merge:

1. Keep the narrowly safe data fixes, with focused tests.
2. Revert the generated cache, changelog rewrite, and unrelated dashboard UI
   rewrite.
3. Review the concentration-score policy and holdings-score semantics as
   separate product/architecture changes.
4. Use `PARITY_VERIFICATION.md` as the parity backlog; build shared report data
   models before adding more dashboard formatting.
