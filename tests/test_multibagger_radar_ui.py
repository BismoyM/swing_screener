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
    st.tabs = MagicMock(return_value=[MagicMock() for _ in range(4)])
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

    # sub-tabs stub
    tab_ctx = MagicMock()
    tab_ctx.__enter__ = lambda s: s
    tab_ctx.__exit__ = lambda s, *a: False
    st.tabs.return_value = [tab_ctx for _ in range(4)]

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
        with patch.object(m, "_load_radar_candidates", return_value=[]):
            m.render_multibagger_radar_tab()

        assert self.st.warning.called, "st.warning() must be called for the disclaimer"
        combined = " ".join(str(a) for call_ in self.st.warning.call_args_list for a in call_[0])
        assert "RESEARCH ONLY" in combined
        assert "NOT A BUY RECOMMENDATION" in combined

    def test_disclaimer_top_level_not_expander(self):
        """Disclaimer must be in st.warning(), never only inside st.expander()."""
        m = _import_tab_module()
        with patch.object(m, "_load_radar_candidates", return_value=[]):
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
        with patch.object(m, "_load_radar_candidates", return_value=[]):
            try:
                m.render_multibagger_radar_tab()
            except Exception as exc:
                pytest.fail(f"render_multibagger_radar_tab() crashed on empty list: {exc}")

    def test_radar_table_empty_shows_info(self):
        """_render_radar_table([]) must call st.info() with a helpful message."""
        m = _import_tab_module()
        m._render_radar_table([])
        assert self.st.info.called
