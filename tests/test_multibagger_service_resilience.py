"""Resilience tests for services.multibagger_service data extraction.

Reproduces the transient "cannot convert the series to float" crash that buried
symbols (e.g. ACUTAAS/MARKSANS) when yfinance returned duplicate row labels or
MultiIndex/duplicate columns under rate-limiting. Fully synthetic — no network.
"""
import pandas as pd

from services import multibagger_service as m


class _FakeTicker:
    def __init__(self, financials=None, cashflow=None):
        self.financials = financials
        self.cashflow = cashflow


# ── _first_scalar ────────────────────────────────────────────────────────────
def test_first_scalar_variants():
    assert m._first_scalar(123.0) == 123.0
    assert m._first_scalar(pd.Series([5.0])) == 5.0
    assert m._first_scalar(pd.Series([7.0, 8.0])) == 7.0            # dup column → first
    assert m._first_scalar(pd.DataFrame({"a": [9.0], "b": [1.0]})) == 9.0
    assert m._first_scalar(pd.Series([float("nan"), 4.0])) == 4.0   # skip NaN
    assert m._first_scalar(pd.Series([], dtype="float64")) is None
    assert m._first_scalar(float("nan")) is None
    assert m._first_scalar(None) is None
    assert m._first_scalar("n/a") is None


# ── _extract_trend under degraded yfinance frames ────────────────────────────
def _fin_with_dupe_row():
    cols = [pd.Timestamp("2025-03-31"), pd.Timestamp("2024-03-31"), pd.Timestamp("2023-03-31")]
    # 'Total Revenue' appears twice → fin.loc['Total Revenue'] is a DataFrame,
    # which is exactly what made float(values_raw[col]) raise before the fix.
    return pd.DataFrame(
        [[300.0, 200.0, 100.0],
         [300.0, 200.0, 100.0],
         [60.0, 40.0, 20.0]],
        index=["Total Revenue", "Total Revenue", "Operating Income"],
        columns=cols,
    )


def test_extract_trend_survives_duplicate_row_label():
    trend = m._extract_trend(_FakeTicker(financials=_fin_with_dupe_row()),
                             ["Total Revenue", "Revenue"], "Revenue")
    assert trend is not None                       # was None / crash before the fix
    assert trend.values[-1] == 300.0               # latest FY value preserved
    assert len(trend.values) >= 2


def test_extract_trend_survives_duplicate_columns():
    cols = [pd.Timestamp("2025-03-31"), pd.Timestamp("2025-03-31"), pd.Timestamp("2024-03-31")]
    fin = pd.DataFrame([[300.0, 300.0, 200.0]], index=["Total Revenue"], columns=cols)
    trend = m._extract_trend(_FakeTicker(financials=fin), ["Total Revenue"], "Revenue")
    assert trend is not None


# ── _extract_fcf under a duplicate cashflow row label ────────────────────────
def test_extract_fcf_survives_duplicate_row_label():
    cols = [pd.Timestamp("2025-03-31"), pd.Timestamp("2024-03-31")]
    cf = pd.DataFrame(
        [[1e9, 8e8],
         [1e9, 8e8],
         [-2e8, -1e8]],
        index=["Operating Cash Flow", "Operating Cash Flow", "Capital Expenditure"],
        columns=cols,
    )
    fcf = m._extract_fcf(_FakeTicker(cashflow=cf))
    assert fcf is not None                         # (1e9 - 2e8) / 1e7 = 80.0 Cr
    assert fcf == 80.0


# ── _close_at guards MultiIndex / duplicate 'Close' columns ──────────────────
def test_close_at_handles_multiindex_columns():
    idx = pd.date_range("2024-01-01", periods=3)
    df = pd.DataFrame(
        [[10.0, 11.0], [12.0, 13.0], [14.0, 15.0]],
        index=idx,
        columns=pd.MultiIndex.from_tuples([("Close", "X.NS"), ("Open", "X.NS")]),
    )
    assert m._close_at(df, -1) == 14.0
    assert m._close_at(df, -3) == 10.0


def test_close_at_normal_series_and_none():
    idx = pd.date_range("2024-01-01", periods=3)
    df = pd.DataFrame({"Close": [10.0, 12.0, 14.0]}, index=idx)
    assert m._close_at(df, -1) == 14.0
    assert m._close_at(None) is None
