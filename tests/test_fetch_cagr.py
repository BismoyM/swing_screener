"""tests/test_fetch_cagr.py

Tests for the genuine multi-year CAGR computation that unblocked arm B of the
multibagger overlay experiment.

The governing rule for this code is that a CAGR must be REAL or ABSENT. It may
never be approximated from a shorter span, and it may never be silently
substituted by the single-period TTM year-on-year figure. Every guard below
exists to keep a fabricated number out of the fundamental arm, because a fake
CAGR would not merely be wrong -- it would be laundered into the experiment as
though it were evidence.
"""
import pytest

import fetch


pd = pytest.importorskip("pandas")


def _annual(values, end_year=2026, freq_days=365):
    """Build a yfinance-shaped annual series: newest first, Timestamp index."""
    idx = [pd.Timestamp("%d-03-31" % (end_year - i)) for i in range(len(values))]
    return pd.Series(list(values), index=idx)


class TestAnnualCagr:
    def test_computes_a_known_cagr(self):
        # 100 -> 200 over 3 years = 2 ** (1/3) - 1 = 25.99%
        s = _annual([200.0, 160.0, 130.0, 100.0])
        assert fetch._annual_cagr(s, years=3) == 26.0

    def test_matches_hand_calculation_for_a_real_shape(self):
        # ANTHEM revenue, Rs cr: 1056.9 -> 2124.3 over 3 years
        s = _annual([2124.3, 1844.6, 1419.4, 1056.9])
        assert fetch._annual_cagr(s, years=3) == 26.2

    def test_flat_series_is_zero_not_none(self):
        s = _annual([100.0, 100.0, 100.0, 100.0])
        assert fetch._annual_cagr(s, years=3) == 0.0

    def test_decline_is_negative(self):
        s = _annual([50.0, 70.0, 85.0, 100.0])
        assert fetch._annual_cagr(s, years=3) < 0

    def test_uses_only_the_most_recent_window(self):
        """Extra history must not change a 3-year CAGR."""
        short = _annual([200.0, 160.0, 130.0, 100.0])
        longer = _annual([200.0, 160.0, 130.0, 100.0, 5.0, 1.0])
        assert fetch._annual_cagr(short, 3) == fetch._annual_cagr(longer, 3)


class TestCagrIsRealOrAbsent:
    """Each of these must return None. Returning a number would inject a
    fabricated fundamental into arm B."""

    def test_negative_start_is_none(self):
        """A company loss-making in the base year has no real compound rate:
        (end / start) ** (1/3) is not a real number for start < 0."""
        s = _annual([200.0, 100.0, 20.0, -50.0])
        assert fetch._annual_cagr(s, years=3) is None

    def test_zero_start_is_none(self):
        s = _annual([200.0, 100.0, 20.0, 0.0])
        assert fetch._annual_cagr(s, years=3) is None

    def test_negative_end_is_none(self):
        s = _annual([-20.0, 100.0, 120.0, 150.0])
        assert fetch._annual_cagr(s, years=3) is None

    def test_too_few_periods_is_none(self):
        """Three points span only two years; a 2-year figure must never be
        relabelled as a 3-year CAGR."""
        s = _annual([200.0, 150.0, 100.0])
        assert fetch._annual_cagr(s, years=3) is None

    def test_wrong_span_is_none(self):
        """Four points that are not three years apart (stub/irregular
        reporting) must be rejected rather than compounded."""
        idx = [pd.Timestamp("2026-03-31"), pd.Timestamp("2025-09-30"),
               pd.Timestamp("2025-03-31"), pd.Timestamp("2024-09-30")]
        s = pd.Series([200.0, 170.0, 140.0, 100.0], index=idx)
        assert fetch._annual_cagr(s, years=3) is None

    def test_nan_rows_are_dropped_not_treated_as_zero(self):
        """yfinance pads missing years with NaN. Those must be dropped; if too
        few real points remain the answer is None, never a zero-filled CAGR."""
        s = _annual([200.0, 160.0, 130.0, float("nan")])
        assert fetch._annual_cagr(s, years=3) is None

    def test_nan_dropped_still_computes_when_enough_real_points(self):
        s = _annual([200.0, 160.0, 130.0, 100.0, float("nan")])
        assert fetch._annual_cagr(s, years=3) == 26.0

    def test_empty_series_is_none(self):
        assert fetch._annual_cagr(pd.Series(dtype=float), years=3) is None

    def test_non_series_input_is_none_not_an_exception(self):
        assert fetch._annual_cagr(None, years=3) is None


class TestComputeGrowthCagr:
    def _stmt(self, revenue, profit, revenue_label="Total Revenue",
              profit_label="Net Income"):
        cols = [pd.Timestamp("%d-03-31" % (2026 - i)) for i in range(len(revenue))]
        return pd.DataFrame([revenue, profit], index=[revenue_label, profit_label],
                            columns=cols)

    class _Ticker:
        def __init__(self, financials):
            self.financials = financials

    def test_reads_both_metrics(self):
        df = self._stmt([200.0, 160.0, 130.0, 100.0],
                        [40.0, 30.0, 25.0, 20.0])
        out = fetch._compute_growth_cagr(self._Ticker(df))
        assert out["revenue_cagr_3y"] == 26.0
        assert out["profit_cagr_3y"] == 26.0

    def test_accepts_alternate_yfinance_labels(self):
        df = self._stmt([200.0, 160.0, 130.0, 100.0],
                        [40.0, 30.0, 25.0, 20.0],
                        revenue_label="Operating Revenue",
                        profit_label="Net Income Common Stockholders")
        out = fetch._compute_growth_cagr(self._Ticker(df))
        assert out["revenue_cagr_3y"] == 26.0
        assert out["profit_cagr_3y"] == 26.0

    def test_missing_label_yields_none_not_an_error(self):
        df = pd.DataFrame([[200.0, 160.0, 130.0, 100.0]], index=["Total Revenue"],
                          columns=[pd.Timestamp("%d-03-31" % (2026 - i))
                                   for i in range(4)])
        out = fetch._compute_growth_cagr(self._Ticker(df))
        assert out["revenue_cagr_3y"] == 26.0
        assert out["profit_cagr_3y"] is None

    def test_profitable_revenue_with_loss_making_base_splits_cleanly(self):
        """Revenue compounds, profit does not exist. One must be a number and
        the other None -- the pair must not collapse together."""
        df = self._stmt([200.0, 160.0, 130.0, 100.0],
                        [40.0, 10.0, -5.0, -20.0])
        out = fetch._compute_growth_cagr(self._Ticker(df))
        assert out["revenue_cagr_3y"] == 26.0
        assert out["profit_cagr_3y"] is None

    def test_empty_statement_is_none(self):
        out = fetch._compute_growth_cagr(self._Ticker(pd.DataFrame()))
        assert out == {"revenue_cagr_3y": None, "profit_cagr_3y": None}

    def test_raising_ticker_is_none_not_an_exception(self):
        class Boom:
            @property
            def financials(self):
                raise RuntimeError("network down")
        out = fetch._compute_growth_cagr(Boom())
        assert out == {"revenue_cagr_3y": None, "profit_cagr_3y": None}


class TestInfoFailureDoesNotDiscardStatementData:
    """yfinance rate-limits `info` much harder than the statements. A throttled
    `info` must not take the CAGR/ROCE/ROE-fallback down with it, because that
    loss depends on where in a long run the throttle lands and would therefore
    bias the resulting cohort."""

    def _patch(self, monkeypatch, info_exc=None):
        cols = [pd.Timestamp("%d-03-31" % (2026 - i)) for i in range(4)]
        inc = pd.DataFrame(
            [[200.0, 160.0, 130.0, 100.0], [40.0, 30.0, 25.0, 20.0],
             [60.0, 50.0, 40.0, 30.0]],
            index=["Total Revenue", "Net Income", "Operating Income"],
            columns=cols)
        bal = pd.DataFrame(
            [[1000.0] * 4, [400.0] * 4, [2000.0] * 4],
            index=["Stockholders Equity", "Current Liabilities", "Total Assets"],
            columns=cols)

        class FakeTicker:
            def __init__(self, sym):
                self.financials = inc
                self.balance_sheet = bal

            @property
            def info(self):
                if info_exc:
                    raise info_exc
                return {"returnOnEquity": 0.31, "debtToEquity": 25.0,
                        "trailingPE": 30.0, "sector": "Tech"}

        monkeypatch.setattr(fetch.yf, "Ticker", FakeTicker)

    def test_statement_fields_survive_an_info_failure(self, monkeypatch):
        self._patch(monkeypatch, info_exc=RuntimeError("Too Many Requests"))
        f = fetch.get_fundamentals("X")
        assert f["revenue_cagr_3y"] == 26.0
        assert f["profit_cagr_3y"] == 26.0
        assert f["roce"] == 3.8
        # info-derived ROE is gone, but the computed fallback carries the arm
        assert f["roe"] is None
        assert f["roe_effective"] == 4.0
        # info-only fields degrade to None/defaults rather than to a stub dict
        assert f["pe"] is None
        assert f["sector"] == "Unknown"
        assert f["name"] == "X"

    def test_info_success_path_is_unchanged(self, monkeypatch):
        self._patch(monkeypatch)
        f = fetch.get_fundamentals("X")
        assert f["roe"] == 31.0
        assert f["roe_effective"] == 31.0        # info wins over the fallback
        assert f["debt_to_equity"] == 25.0       # percentage scale preserved
        assert f["debt_to_equity_ratio"] == 0.25
        assert f["pe"] == 30.0
        assert f["sector"] == "Tech"
        assert f["revenue_cagr_3y"] == 26.0

    def test_fallback_never_overrides_a_real_info_roe(self, monkeypatch):
        self._patch(monkeypatch)
        f = fetch.get_fundamentals("X")
        assert f["roe_effective"] == f["roe"]


class TestComputeRoe:
    class _T:
        def __init__(self, inc, bal):
            self.financials = inc
            self.balance_sheet = bal

    def _frame(self, label, values):
        cols = [pd.Timestamp("%d-03-31" % (2026 - i)) for i in range(len(values))]
        return pd.DataFrame([values], index=[label], columns=cols)

    def test_computes_roe_from_statements(self):
        inc = self._frame("Net Income", [200.0, 150.0])
        bal = self._frame("Stockholders Equity", [1000.0, 900.0])
        assert fetch._compute_roe(self._T(inc, bal)) == 20.0

    def test_negative_equity_is_none(self):
        """ROE against negative net worth is not a quality signal."""
        inc = self._frame("Net Income", [200.0])
        bal = self._frame("Stockholders Equity", [-500.0])
        assert fetch._compute_roe(self._T(inc, bal)) is None

    def test_zero_equity_is_none(self):
        inc = self._frame("Net Income", [200.0])
        bal = self._frame("Stockholders Equity", [0.0])
        assert fetch._compute_roe(self._T(inc, bal)) is None

    def test_loss_making_gives_negative_roe(self):
        inc = self._frame("Net Income", [-100.0])
        bal = self._frame("Stockholders Equity", [1000.0])
        assert fetch._compute_roe(self._T(inc, bal)) == -10.0

    def test_missing_label_is_none(self):
        inc = self._frame("Total Revenue", [200.0])
        bal = self._frame("Stockholders Equity", [1000.0])
        assert fetch._compute_roe(self._T(inc, bal)) is None

    def test_nan_latest_falls_through_to_a_real_value(self):
        inc = self._frame("Net Income", [float("nan"), 150.0])
        bal = self._frame("Stockholders Equity", [1000.0, 1000.0])
        assert fetch._compute_roe(self._T(inc, bal)) == 15.0

    def test_empty_statements_are_none(self):
        assert fetch._compute_roe(
            self._T(pd.DataFrame(), pd.DataFrame())) is None


class TestRoeFieldSeparation:
    def test_production_roe_field_keeps_its_nones(self):
        """`roe` must stay exactly as yfinance reports it, because main.py
        scores against its current coverage. Only `roe_effective` may carry the
        computed fallback."""
        import inspect
        src = inspect.getsource(fetch.get_fundamentals)
        assert "'roe':               roe," in src
        assert "'roe_effective':     roe_effective," in src
        assert "roe_effective = roe if roe is not None else roe_computed" in src
        # the production field must never be assigned the fallback
        assert "'roe':               roe_effective" not in src
        assert "'roe':               roe_computed" not in src


class TestDebtToEquityUnits:
    """`debt_to_equity` must stay on the percentage scale so production
    screening is unaffected; `debt_to_equity_ratio` is the true ratio."""

    def test_both_fields_are_returned_and_differ_by_100x(self):
        import inspect
        src = inspect.getsource(fetch.get_fundamentals)
        assert "'debt_to_equity':    round(de, 2)" in src
        assert "'debt_to_equity_ratio': de_ratio" in src
        assert "de_ratio = round(de / 100.0, 4)" in inspect.getsource(fetch)

    def test_production_field_is_not_rescaled(self):
        """Guard against a future 'tidy-up' that rescales the shared field and
        silently changes what main.py's max_debt_to_equity gate admits."""
        import inspect
        src = inspect.getsource(fetch.get_fundamentals)
        assert "'debt_to_equity':    round(de / 100" not in src
        assert "'debt_to_equity':    de_ratio" not in src


class TestCagrIsNotTheTtmFigure:
    def test_cagr_and_ttm_are_separate_keys(self):
        """Regression guard for the explicit instruction that TTM year-on-year
        must never be substituted for a multi-year CAGR. A real case: ANTHEM
        had TTM revenue growth of -22.6% while its true 3-year revenue CAGR was
        +26.2%. Collapsing the two would have rejected a genuine compounder."""
        import inspect
        src = inspect.getsource(fetch.get_fundamentals)
        assert "'revenue_cagr_3y':   cagr['revenue_cagr_3y']" in src
        assert "'revenue_growth':    rev_growth" in src
        assert "cagr['revenue_cagr_3y']" in src
        # the TTM value must not be assigned to the CAGR key
        assert "'revenue_cagr_3y':   rev_growth" not in src
        assert "'profit_cagr_3y':    eps_growth" not in src
