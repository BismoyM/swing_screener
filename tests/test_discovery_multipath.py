"""Multi-path Discovery Funnel — network-free unit + integration tests.

Covers the Discovery V2 redesign (Problem 2): the single cheap-score triage was
replaced by a UNION of archetype paths (VALUE / GROWTH / STRUCTURAL / THEMATIC /
TURNAROUND) with provenance. These tests use synthetic snapshot rows (no Angel,
no yfinance, no screener_bulk file) so they run in CI offline.

Key guarantees asserted here:
  * a premium (high-PE) structural mid-cap SURVIVES discovery (the whole point),
  * a pure growth name and a pure value name each survive via their own path,
  * a cyclical name with no growth signal is dropped (Gate 4),
  * size / valuation gates still remove out-of-band names,
  * the union is deduplicated and carries explainable `discovered_by` provenance,
  * multi-path names get a priority lift over single-path names.
"""
import discovery_funnel as df


# ── synthetic snapshot rows (snapshot schema fields only) ──────────────────────
_ROWS = {
    # premium structural mid-cap: high PE must NOT exclude it
    "STRUCT_HIPE": dict(market_cap_cr=20000, pe=150, roce=15,
                        qtr_sales_var=40, qtr_profit_var=60,
                        np_qtr=50, sales_qtr=300, name="Struct HiPE",
                        symbol="STRUCT_HIPE"),
    # pure growth, non-thematic, PE just above the VALUE band
    "GROWTH_ONLY": dict(market_cap_cr=5000, pe=45, roce=14,
                        qtr_sales_var=25, qtr_profit_var=40,
                        np_qtr=30, sales_qtr=200, name="Growth Only",
                        symbol="GROWTH_ONLY"),
    # cheap re-rating candidate, only mild growth (VALUE path only)
    "VALUE_ONLY":  dict(market_cap_cr=3000, pe=18, roce=16,
                        qtr_sales_var=16, qtr_profit_var=8,
                        np_qtr=20, sales_qtr=150, name="Value Only",
                        symbol="VALUE_ONLY"),
    # cyclical sector, signal fires only via ROCE (no growth) -> Gate 4 drop
    "CYCL_NOGROW": dict(market_cap_cr=5000, pe=12, roce=25,
                        qtr_sales_var=5, qtr_profit_var=5,
                        np_qtr=40, sales_qtr=120, name="Cyclical NoGrowth",
                        symbol="CYCL_NOGROW"),
    # above the size band -> Gate 2 drop
    "BIG_CAP":     dict(market_cap_cr=100000, pe=30, roce=25,
                        qtr_sales_var=30, qtr_profit_var=40,
                        np_qtr=900, sales_qtr=5000, name="Big Cap",
                        symbol="BIG_CAP"),
    # PE beyond MAX_PE -> Gate 5 drop
    "EXPENSIVE":   dict(market_cap_cr=20000, pe=250, roce=25,
                        qtr_sales_var=30, qtr_profit_var=40,
                        np_qtr=50, sales_qtr=300, name="Expensive",
                        symbol="EXPENSIVE"),
}

_SECTORS = {
    "STRUCT_HIPE": "Defence",     # structural theme
    "GROWTH_ONLY": "Unknown",
    "VALUE_ONLY":  "Unknown",
    "CYCL_NOGROW": "Metals",      # cyclical sector
    "BIG_CAP":     "Defence",
    "EXPENSIVE":   "Defence",
}


def _patched(monkeypatch):
    """Wire the module to the synthetic snapshot + sector map (offline)."""
    import screener_bulk
    monkeypatch.setattr(screener_bulk, "load_snapshot", lambda: dict(_ROWS))
    monkeypatch.setattr(df, "_sector_for", lambda s: _SECTORS.get(s, "Unknown"))


# ── path_scores_for: pure archetype qualification ──────────────────────────────
def test_path_scores_structural_highpe_qualifies_growth_structural_thematic():
    scores = df.path_scores_for(_ROWS["STRUCT_HIPE"], "Defence")
    assert df.PATH_GROWTH in scores        # strong earnings accel, PE-tolerant
    assert df.PATH_STRUCTURAL in scores     # growth + structural theme
    assert df.PATH_THEMATIC in scores       # thematic sector + revenue
    assert df.PATH_VALUE not in scores      # PE 150 is far above the value band


def test_path_scores_growth_only_is_single_path():
    scores = df.path_scores_for(_ROWS["GROWTH_ONLY"], "Unknown")
    assert df.PATH_GROWTH in scores
    assert df.PATH_STRUCTURAL not in scores  # not thematic, ROCE < 20
    assert df.PATH_THEMATIC not in scores
    assert df.PATH_VALUE not in scores       # PE 45 above value band


def test_path_scores_value_only_is_value_path():
    scores = df.path_scores_for(_ROWS["VALUE_ONLY"], "Unknown")
    assert df.PATH_VALUE in scores
    assert df.PATH_GROWTH not in scores      # qtr growth below the 20% guard


def test_path_scores_financial_only_not_structural_without_theme_or_quality():
    # mild financial growth, no theme, ROCE < 20 -> must NOT be STRUCTURAL
    row = dict(market_cap_cr=4000, pe=30, roce=12,
               qtr_sales_var=12, qtr_profit_var=12, np_qtr=10, sales_qtr=100)
    scores = df.path_scores_for(row, "Unknown")
    assert df.PATH_STRUCTURAL not in scores


# ── run_discovery_multipath: union / dedup / provenance / gating ───────────────
def test_multipath_union_composition(monkeypatch):
    _patched(monkeypatch)
    union, tele = df.run_discovery_multipath(
        universe=list(_ROWS), per_path_top_n=80, persist=False)
    syms = {c.symbol for c in union}
    # survivors
    assert syms == {"STRUCT_HIPE", "GROWTH_ONLY", "VALUE_ONLY"}
    # gate exclusions accounted for in telemetry
    assert tele.gate_losses["size"] >= 1
    assert tele.gate_losses["valuation"] >= 1
    assert tele.gate_losses["cyclical"] >= 1
    assert tele.union_size == 3


def test_multipath_structural_highpe_survives(monkeypatch):
    _patched(monkeypatch)
    union, _ = df.run_discovery_multipath(
        universe=list(_ROWS), per_path_top_n=80, persist=False)
    by = {c.symbol: c for c in union}
    assert "STRUCT_HIPE" in by                      # premium name NOT filtered out
    assert len(by["STRUCT_HIPE"].discovered_by) >= 2  # surfaced by multiple paths
    assert df.PATH_STRUCTURAL in by["STRUCT_HIPE"].discovered_by


def test_multipath_growth_and_value_single_path(monkeypatch):
    _patched(monkeypatch)
    union, _ = df.run_discovery_multipath(
        universe=list(_ROWS), per_path_top_n=80, persist=False)
    by = {c.symbol: c for c in union}
    assert by["GROWTH_ONLY"].discovered_by == [df.PATH_GROWTH]
    assert by["VALUE_ONLY"].discovered_by == [df.PATH_VALUE]


def test_multipath_dedup_no_duplicate_symbols(monkeypatch):
    _patched(monkeypatch)
    union, _ = df.run_discovery_multipath(
        universe=list(_ROWS), per_path_top_n=80, persist=False)
    syms = [c.symbol for c in union]
    assert len(syms) == len(set(syms))              # union is deduplicated


def test_multipath_priority_lift_and_sort(monkeypatch):
    _patched(monkeypatch)
    union, _ = df.run_discovery_multipath(
        universe=list(_ROWS), per_path_top_n=80, persist=False)
    by = {c.symbol: c for c in union}
    multi = by["STRUCT_HIPE"]
    best = max(multi.path_scores[p] for p in multi.discovered_by)
    # multi-path name gets an explicit lift above its best single-path score
    assert multi.priority_score > best
    # downstream sorts key off discovery_score, kept consistent with priority
    assert multi.discovery_score == multi.priority_score
    # union is sorted by priority desc; the 4-path name ranks first
    assert union[0].symbol == "STRUCT_HIPE"


def test_multipath_cyclical_no_growth_dropped(monkeypatch):
    _patched(monkeypatch)
    union, tele = df.run_discovery_multipath(
        universe=list(_ROWS), per_path_top_n=80, persist=False)
    assert "CYCL_NOGROW" not in {c.symbol for c in union}
    assert tele.gate_losses["cyclical"] >= 1
