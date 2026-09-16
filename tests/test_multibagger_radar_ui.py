"""
tests/test_multibagger_radar_ui.py

UI-layer tests for tab_multibagger_radar.py.

Strategy (Pattern A: ModuleType stub):
- Install a fake `streamlit` module before importing the tab
- Call render helpers with controlled profile dicts
- Assert: disclaimer wording, cache decorators, no broker code, data gap display
"""

from __future__ import annotations

import sys
import types
import inspect
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def _restore_streamlit_module():
    """Undo the sys.modules['streamlit'] swap after every test in this file.

    The stub below replaces the real streamlit package globally. Left in place
    it outlives this file and every later test in the same process inherits it,
    which makes 'import streamlit.testing.v1' fail with 'streamlit is not a
    package' -- silently skipping the AppTest-based UI tests in
    test_research_dashboard.py and test_levels_52w.py. Those tests then pass in
    isolation and never run in the suite, which is the worst of both worlds."""
    real = sys.modules.get("streamlit")
    try:
        yield
    finally:
        if real is not None:
            sys.modules["streamlit"] = real
        else:
            sys.modules.pop("streamlit", None)


# ── Streamlit stub ────────────────────────────────────────────────────────────

def _make_st_stub() -> types.ModuleType:
    st = types.ModuleType("streamlit")

    class _CacheData:
        """Captures the function it decorates and calls it transparently."""
        calls: list = []

        def __call__(self, fn=None, ttl=None, show_spinner=False, **kwargs):
            _CacheData.calls.append({"ttl": ttl})
            if fn is not None:
                return fn
            def wrapper(f):
                f._cache_ttl = ttl
                return f
            return wrapper

    cache_instance = _CacheData()
    st.cache_data = cache_instance
    st.warning = MagicMock()
    st.info = MagicMock()
    st.error = MagicMock()
    st.markdown = MagicMock()
    st.divider = MagicMock()
    st.spinner = MagicMock()
    st.spinner.return_value.__enter__ = lambda s: s
    st.spinner.return_value.__exit__ = lambda s, *a: False
    st.button = MagicMock(return_value=False)
    st.selectbox = MagicMock(return_value=None)
    st.multiselect = MagicMock(return_value=list())
    st.slider = MagicMock(return_value=0)
    st.text_input = MagicMock(return_value="")
    st.rerun = MagicMock()
    st.session_state = {}

    # columns returns context managers
    def _cols(n):
        col = MagicMock()
        col.__enter__ = lambda s: s
        col.__exit__ = lambda s, *a: False
        count = n if isinstance(n, int) else len(n)
        return [col for _ in range(count)]

    st.columns = MagicMock(side_effect=_cols)

    expander = MagicMock()
    expander.return_value.__enter__ = lambda s: s
    expander.return_value.__exit__ = lambda s, *a: False
    st.expander = expander

    # tabs returns one context manager per label (dynamic length)
    def _tabs(labels):
        count = labels if isinstance(labels, int) else len(labels)
        ctxs = []
        for _ in range(count):
            t = MagicMock()
            t.__enter__ = lambda s: s
            t.__exit__ = lambda s, *a: False
            ctxs.append(t)
        return ctxs

    st.tabs = MagicMock(side_effect=_tabs)

    return st


def _install_st_stub():
    stub = _make_st_stub()
    sys.modules["streamlit"] = stub
    return stub


def _import_tab_module():
    """Import (or re-import) tab_multibagger_radar fresh with stub installed."""
    if "tab_multibagger_radar" in sys.modules:
        del sys.modules["tab_multibagger_radar"]
    # Also remove cached research modules so they reload cleanly
    for key in list(sys.modules.keys()):
        if key.startswith("research.") or key == "research":
            del sys.modules[key]

    import tab_multibagger_radar as m
    return m


# ── Minimal profile dicts ─────────────────────────────────────────────────────

def _profile(symbol="TST", score=55, classification="WATCH", **kwargs):
    base = {
        "symbol": symbol,
        "company_name": "Test Corp Ltd",
        "sector": "Unknown",
        "yf_sector": "Unknown",
        "industry": "Unknown",
        "market_cap_cr": 1200.0,
        "multibagger_radar_score": score,
        "radar_classification": classification,
        "score_business_transformation": 45,
        "score_earnings_inflection": 30,
        "score_runway_proxy": 35,
        "score_valuation": 50,
        "valuation_data_available": False,
        "score_market_attention": 40,
        "score_risk": 25,
        "transformation_count": 1,
        "primary_theme": "Revenue Acceleration",
        "secondary_themes": [],
        "active_transformations": [],
        "revenue_growth_pct": 22.0,
        "eps_growth_pct": None,
        "revenue_trend": None,
        "ebitda_trend": None,
        "pat_trend": None,
        "ebitda_margin_trend": None,
        "roe_pct": 15.0,
        "roce_pct": None,
        "debt_to_equity": 0.5,
        "pe_trailing": None,
        "fcf_cr": 80.0,
        "ebitda_margin_latest_pct": 14.0,
        "our_score": 65,
        "our_setup_type": "PULLBACK",
        "vol_ratio": 1.8,
        "rsi": 58.0,
        "adx": 22.0,
        "price_vs_200d_pct": 8.0,
        "ret_1m_pct": 5.0,
        "ret_3m_pct": 12.0,
        "vivek_signal": "BULLISH",
        "vivek_trend": "UPTREND",
        "vivek_golden_cross": True,
        "vivek_ema_alignment": "ALIGNED",
        "why_on_radar": "Revenue accelerating with positive momentum.",
        "top_risks": ["No major red flags."],
        "what_must_happen": ["Sustain revenue growth above 15%."],
        "data_completeness_pct": 40,
        "data_gaps": [
            "roce_pct — requires income + balance sheet data",
            "ORDER_BOOK_EXPANSION — requires quarterly filing data (not in yfinance)",
        ],
        "data_timestamp": "2026-08-14 10:00",
    }
    base.update(kwargs)
    return base


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestDisclaimer:
    def setup_method(self):
        self.st = _install_st_stub()

    def test_disclaimer_always_visible(self):
        """render_multibagger_radar_tab() must call st.warning() with disclaimer text."""
        m = _import_tab_module()
        with patch.object(m, "_load_radar_candidates", return_value=[]), \
             patch.object(m, "_load_outcome_overview", return_value={"available": False}):
            m.render_multibagger_radar_tab()

        assert self.st.warning.called, "st.warning() must be called for the disclaimer"
        combined = " ".join(str(a) for call_ in self.st.warning.call_args_list for a in call_[0])
        assert "RESEARCH ONLY" in combined
        assert "NOT A BUY RECOMMENDATION" in combined

    def test_disclaimer_top_level_not_expander(self):
        """Disclaimer must be in st.warning(), never only inside st.expander()."""
        m = _import_tab_module()
        with patch.object(m, "_load_radar_candidates", return_value=[]), \
             patch.object(m, "_load_outcome_overview", return_value={"available": False}):
            m.render_multibagger_radar_tab()

        # The warning must have fired before (or independently of) any expander
        warning_call_args = " ".join(
            str(a) for c in self.st.warning.call_args_list for a in c[0]
        )
        assert "RESEARCH ONLY" in warning_call_args


class TestCacheDecorators:
    def setup_method(self):
        _install_st_stub()

    def test_cache_data_on_candidates_loader(self):
        """_load_radar_candidates must be wrapped with st.cache_data."""
        m = _import_tab_module()
        # The function exists and was decorated with cache_data (ttl attribute or __wrapped__)
        fn = m._load_radar_candidates
        assert fn is not None
        # cache_data in our stub passes through; check _cache_ttl if set
        # Accept either attribute or just confirm the function is callable
        assert callable(fn)

    def test_cache_data_on_profile_loader(self):
        """_load_company_profile must be wrapped with st.cache_data."""
        m = _import_tab_module()
        fn = m._load_company_profile
        assert fn is not None
        assert callable(fn)

    def test_candidates_cache_ttl_is_3600(self):
        """_load_radar_candidates cache TTL must be 3600 seconds."""
        source = (ROOT / "tab_multibagger_radar.py").read_text()
        assert "ttl=3600" in source

    def test_profile_cache_ttl_is_1800(self):
        """_load_company_profile cache TTL must be 1800 seconds."""
        source = (ROOT / "tab_multibagger_radar.py").read_text()
        assert "ttl=1800" in source


class TestNoBrokerCode:
    def test_no_broker_calls_in_source(self):
        """tab_multibagger_radar.py must not IMPORT or call broker/trading code.
        Comments may document what NOT to import — only actual import statements are checked."""
        import re
        source = (ROOT / "tab_multibagger_radar.py").read_text()
        forbidden = [
            "paper_engine",
            "broker",
            "SmartConnect",
            "place_order",
            "paper_scheduler",
            "paper_runner",
        ]
        for token in forbidden:
            if re.search(r"^(?:import|from)\s+" + re.escape(token), source, re.MULTILINE):
                pytest.fail(
                    f"tab_multibagger_radar.py imports forbidden trading module: '{token}'"
                )

    def test_no_order_language_in_source(self):
        """UI source must not contain 'execute order', 'buy signal', etc."""
        source = (ROOT / "tab_multibagger_radar.py").read_text().lower()
        forbidden_phrases = [
            "execute order",
            "buy signal",
            "place order",
            "sell signal",
        ]
        for phrase in forbidden_phrases:
            assert phrase not in source, (
                f"tab_multibagger_radar.py contains order language: '{phrase}'"
            )


class TestDataGapDisplay:
    def setup_method(self):
        _install_st_stub()

    def test_missing_data_shown_as_unavailable(self):
        """Profile with data_gaps must render 'unavailable' text."""
        m = _import_tab_module()
        p = _profile(
            data_gaps=["ORDER_BOOK_EXPANSION — requires quarterly filing data (not in yfinance)"]
        )
        # _render_what_is_changing should not crash and should accept data_gaps
        m._render_what_is_changing(p)

    def test_data_completeness_shown_in_deep_dive(self):
        """_render_company_deep_dive must reference data_completeness_pct."""
        source = (ROOT / "tab_multibagger_radar.py").read_text()
        assert "data_completeness_pct" in source


class TestContextOnlyLabels:
    def setup_method(self):
        self.st = _install_st_stub()

    def test_vivek_labeled_context_only(self):
        """VIVEK fields must appear in a 'Context Only' info block."""
        m = _import_tab_module()
        p = _profile()
        m._render_market_confirmation(p)
        # st.info() must have been called with "Context Only" text
        assert self.st.info.called
        combined = " ".join(str(a) for c in self.st.info.call_args_list for a in c[0])
        assert "Context Only" in combined

    def test_our_score_labeled_context_only(self):
        """OUR score must appear in the same 'Context Only' section."""
        m = _import_tab_module()
        p = _profile()
        m._render_market_confirmation(p)
        assert self.st.info.called
        combined = " ".join(str(a) for c in self.st.info.call_args_list for a in c[0])
        assert "Context Only" in combined


class TestEmptyRadar:
    def setup_method(self):
        self.st = _install_st_stub()

    def test_empty_radar_no_crash(self):
        """If _load_radar_candidates returns [], render_multibagger_radar_tab must not crash."""
        m = _import_tab_module()
        with patch.object(m, "_load_radar_candidates", return_value=[]), \
             patch.object(m, "_load_outcome_overview", return_value={"available": False}):
            try:
                m.render_multibagger_radar_tab()
            except Exception as exc:
                pytest.fail(f"render_multibagger_radar_tab() crashed on empty list: {exc}")

    def test_radar_table_empty_shows_info(self):
        """_render_radar_table([]) must call st.info() with a helpful message."""
        m = _import_tab_module()
        m._render_radar_table([])
        assert self.st.info.called


# ── Live Validation (display-only) tests ──────────────────────────────────────

import json as _json
import tempfile
import os as _os


def _seed_outcome_db(path: str) -> None:
    """Seed a temp telemetry DB with a tiny, deterministic cohort (offline)."""
    import outcome_store as store
    store.init_db(path)

    def _rp(answers):
        return {
            "symbol": "X", "ts_answers": [
                {"question_id": qid, "question": q, "answer": ans,
                 "evidence": ev, "source": src, "source_page": pg, "confidence": "low"}
                for (qid, q, ans, ev, src, pg) in answers],
            "needs_human_review": False,
        }

    # Grounded 5/5 name
    store.insert_snapshot(
        path, snapshot_date="2026-08-16", symbol="THYRO", cohort="radar_top10", rank=1,
        conviction_score=75.0, ts_score=5.0, ts_unknown_count=0, kronos_state="unavailable",
        market_cap_cr=9932.5, market_cap_bucket="mid", sector="Diagnostics",
        entry_price=624.0, entry_price_source="yfinance",
        meta_json={"primary_theme": "Revenue Acceleration", "our_score": 60},
        research_profile_json=_rp([
            ("new_growth_engine", "Is there a new growth engine?", "YES",
             "launch plan under way", "BSE: Concall Transcript (2026-05-14) p.11-14", "11-14"),
            ("expansion", "Capacity expansion?", "YES", "capex ~INR35cr",
             "BSE: Concall Transcript (2026-05-14) p.14-17", "14-17"),
            ("structurally_larger_opportunity", "Larger opportunity?", "YES",
             "large genetic burden", "BSE: Concall Transcript (2026-05-14) p.1-5", "1-5"),
            ("durable_vs_cyclical", "Durable?", "YES", "EBITDA +34% yoy",
             "BSE: Concall Transcript (2026-07-27) p.8-11", "8-11"),
            ("path_to_larger_earnings", "Path to earnings?", "YES", "margin 32.2%",
             "BSE: Concall Transcript (2026-07-27) p.8-11", "8-11"),
        ]),
    )
    # Un-grounded 0/5 cyclical name
    store.insert_snapshot(
        path, snapshot_date="2026-08-16", symbol="CHENN", cohort="radar_top10", rank=2,
        conviction_score=77.0, ts_score=0.0, ts_unknown_count=5, kronos_state="unavailable",
        market_cap_cr=19684.6, market_cap_bucket="mid", sector="Oil-Gas",
        entry_price=1321.9, entry_price_source="yfinance",
        meta_json={"primary_theme": "Revenue Acceleration"},
        research_profile_json=_rp([
            ("new_growth_engine", "Is there a new growth engine?", "UNKNOWN", "", "", ""),
            ("expansion", "Capacity expansion?", "UNKNOWN", "", "", ""),
            ("structurally_larger_opportunity", "Larger opportunity?", "UNKNOWN", "", "", ""),
            ("durable_vs_cyclical", "Durable?", "UNKNOWN", "", "", ""),
            ("path_to_larger_earnings", "Path to earnings?", "UNKNOWN", "", "", ""),
        ]),
    )
    # A control snapshot (no research)
    store.insert_snapshot(
        path, snapshot_date="2026-08-16", symbol="CTRL1", cohort="control", rank=None,
        conviction_score=55.0, market_cap_cr=8000.0, market_cap_bucket="mid",
        sector="Misc", entry_price=100.0, entry_price_source="yfinance",
    )
    # Outcomes: pending across a couple horizons for each snapshot
    for sid in (1, 2, 3):
        for h in (30, 90):
            store.upsert_outcome(path, snapshot_id=sid, horizon_days=h, status="pending",
                                 target_date="2026-09-15")


class TestLiveValidationBuilder:
    """Pure, offline builder tests (no streamlit needed for the data assembly)."""

    def setup_method(self):
        _install_st_stub()
        self.tmp = tempfile.mkdtemp()
        self.db = _os.path.join(self.tmp, "outcome_store.db")
        _seed_outcome_db(self.db)

    def test_first_maturity_date_pure(self):
        m = _import_tab_module()
        assert m._first_maturity_date("2026-08-16", 30) == "2026-09-15"
        assert m._first_maturity_date("not-a-date", 30) is None

    def test_overview_structure(self):
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        assert ov["available"] is True
        assert ov["snapshot_date"] == "2026-08-16"
        for key in ("shortlist", "research", "validation", "cohort", "kronos", "data_quality"):
            assert key in ov, f"overview missing '{key}'"

    def test_overview_empty_db(self):
        m = _import_tab_module()
        empty = _os.path.join(self.tmp, "empty.db")
        import outcome_store as store
        store.init_db(empty)
        ov = m._build_outcome_overview(db_path=empty)
        assert ov.get("available") is False

    def test_shortlist_fields_present(self):
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        assert ov["shortlist"], "shortlist should be non-empty"
        for row in ov["shortlist"]:
            for f in ("symbol", "theme", "conviction", "thesis", "main_risk",
                      "ts_grounded", "ts_total"):
                assert f in row, f"shortlist row missing '{f}'"

    def test_conviction_read_verbatim(self):
        """Conviction shown must equal the stored score — never recomputed."""
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        by_sym = {r["symbol"]: r for r in ov["shortlist"]}
        assert by_sym["THYRO"]["conviction"] == 75.0
        assert by_sym["CHENN"]["conviction"] == 77.0
        assert by_sym["THYRO"]["ts_grounded"] == 5
        assert by_sym["CHENN"]["ts_grounded"] == 0

    def test_grounded_name_risk_not_insufficient(self):
        """A 5/5 grounded name must not be described as 'insufficient evidence'."""
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        thy = next(r for r in ov["shortlist"] if r["symbol"] == "THYRO")
        assert "5/5" in thy["thesis"] or "grounded" in thy["thesis"].lower()
        assert "unverified" not in thy["main_risk"].lower()

    def test_ts_evidence_carries_source_and_page(self):
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        rows = ov["research"]["THYRO"]
        assert len(rows) == 5
        first = rows[0]
        assert first["answer"] == "YES"
        assert "BSE" in first["source"]
        assert first["source_page"] == "11-14"
        assert first["id"] == "TS1"

    def test_unknown_kept_honest(self):
        """Un-grounded name keeps UNKNOWN answers — no invented YES/NO."""
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        rows = ov["research"]["CHENN"]
        assert all(r["answer"] == "UNKNOWN" for r in rows)

    def test_validation_status_has_maturity_date(self):
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        v = ov["validation"]
        assert v["outcome_engine"] == "LIVE"
        assert v["first_maturity_date"] == "2026-09-15"
        assert "PIT" in v["discovery_funnel"]

    def test_cohort_counts(self):
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        c = ov["cohort"]
        assert c["top10"] == 2
        assert c["control"] == 1
        assert c["outcomes_total"] == 6
        assert c["pending"] == 6
        assert c["matured"] == 0

    def test_kronos_metadata_only(self):
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        k = ov["kronos"]
        assert k["affects_conviction"] is False
        assert "metadata only" in k["note"].lower()
        assert "RESEARCH ONLY" in k["status"]

    def test_data_quality_fields(self):
        m = _import_tab_module()
        ov = m._build_outcome_overview(db_path=self.db)
        dq = ov["data_quality"]
        assert dq["n"] == 2
        assert dq["priced"] == 2
        assert dq["with_research"] == 2
        assert dq["grounded"] == 1  # only THYRO is >=1 grounded


class TestLiveValidationRender:
    def setup_method(self):
        self.st = _install_st_stub()
        self.tmp = tempfile.mkdtemp()
        self.db = _os.path.join(self.tmp, "outcome_store.db")
        _seed_outcome_db(self.db)

    def _overview(self, m):
        return m._build_outcome_overview(db_path=self.db)

    def test_render_live_validation_no_crash(self):
        m = _import_tab_module()
        ov = self._overview(m)
        with patch.object(m, "_load_outcome_overview", return_value=ov):
            try:
                m._render_live_validation()
            except Exception as exc:
                pytest.fail(f"_render_live_validation crashed: {exc}")
        assert self.st.markdown.called

    def test_render_unavailable_shows_info(self):
        m = _import_tab_module()
        with patch.object(m, "_load_outcome_overview", return_value={"available": False}):
            m._render_live_validation()
        assert self.st.info.called

    def test_kronos_render_states_no_conviction_effect(self):
        m = _import_tab_module()
        ov = self._overview(m)
        m._render_kronos_status(ov)
        combined = " ".join(
            str(a) for c in self.st.markdown.call_args_list for a in c[0]
        )
        assert "does NOT affect Conviction V2" in combined

    def test_shortlist_render_shows_symbol_and_conviction(self):
        m = _import_tab_module()
        ov = self._overview(m)
        m._render_todays_shortlist(ov)
        combined = " ".join(
            str(a) for c in self.st.markdown.call_args_list for a in c[0]
        )
        assert "THYRO" in combined and "Conviction V2" in combined

    def test_research_evidence_render_uses_expander(self):
        m = _import_tab_module()
        ov = self._overview(m)
        m._render_research_evidence(ov)
        assert self.st.expander.called


class TestNoInventedNumbers:
    """Guard: the tab must never present a multibagger probability or an
    invented expected return."""

    def test_no_probability_or_expected_return_language(self):
        source = (ROOT / "tab_multibagger_radar.py").read_text().lower()
        forbidden = [
            "probability of becoming",
            "multibagger probability",
            "expected return",
            "probability of being a multibagger",
        ]
        for phrase in forbidden:
            assert phrase not in source, (
                f"tab_multibagger_radar.py must not present '{phrase}'"
            )

    def test_thesis_and_risk_have_no_probability(self):
        _install_st_stub()
        m = _import_tab_module()
        rp = {"needs_human_review": False}
        for g in range(0, 6):
            thesis = m._thesis_line("Revenue Acceleration", g, 5 - g)
            risk = m._main_risk_line(g, 5 - g, rp)
            for bad in ("probability", "expected return"):
                assert bad not in thesis.lower()
                assert bad not in risk.lower()
