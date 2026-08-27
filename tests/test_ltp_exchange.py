"""Offline tests for exchange-aware live-price routing (get_ltp_by_ticker).

Regression guard for the stale-Move-% bug: BSE (.BO) alert tickers used to be
dropped because both providers hardcoded NSE. get_ltp_by_ticker must key by the
full .NS/.BO ticker and fall back to Yahoo for BSE + any Angel miss.
"""
import market_data


def _patch(monkeypatch, angel_return, yahoo_return):
    """Stub both providers; capture the args each was called with."""
    calls = {"angel": None, "yahoo": None}

    def fake_angel(bare_symbols):
        calls["angel"] = list(bare_symbols)
        return dict(angel_return)

    def fake_yahoo(tickers):
        calls["yahoo"] = list(tickers)
        return {t: yahoo_return[t] for t in tickers if t in yahoo_return}

    monkeypatch.setattr(market_data._AngelDataProvider, "get_ltp_bulk", fake_angel)
    monkeypatch.setattr(market_data._YFinanceProvider, "get_ltp_tickers", fake_yahoo)
    return calls


def test_nse_via_angel_bse_via_yahoo(monkeypatch):
    calls = _patch(
        monkeypatch,
        angel_return={"GENESYS": 245.9, "RELIANCE": 1314.4},
        yahoo_return={"OIVL.BO": 6.03, "GUJCOTEX.BO": 3.39},
    )
    out = market_data.get_ltp_by_ticker(
        ["GENESYS.NS", "RELIANCE.NS", "OIVL.BO", "GUJCOTEX.BO"]
    )
    # NSE keyed back to .NS, BSE keyed by full ticker — all present
    assert out == {
        "GENESYS.NS": 245.9,
        "RELIANCE.NS": 1314.4,
        "OIVL.BO": 6.03,
        "GUJCOTEX.BO": 3.39,
    }
    # Angel only got bare NSE symbols; Yahoo only got the BSE tickers
    assert calls["angel"] == ["GENESYS", "RELIANCE"]
    assert calls["yahoo"] == ["OIVL.BO", "GUJCOTEX.BO"]


def test_angel_miss_falls_back_to_yahoo(monkeypatch):
    # Angel returns only GENESYS; FMGOETZE (NSE) must fall through to Yahoo
    calls = _patch(
        monkeypatch,
        angel_return={"GENESYS": 245.9},
        yahoo_return={"FMGOETZE.NS": 574.5},
    )
    out = market_data.get_ltp_by_ticker(["GENESYS.NS", "FMGOETZE.NS"])
    assert out == {"GENESYS.NS": 245.9, "FMGOETZE.NS": 574.5}
    assert calls["yahoo"] == ["FMGOETZE.NS"]


def test_angel_empty_all_via_yahoo(monkeypatch):
    # Angel token dead -> empty; every ticker (incl .NS) resolves via Yahoo
    calls = _patch(
        monkeypatch,
        angel_return={},
        yahoo_return={"GENESYS.NS": 245.9, "OIVL.BO": 6.03},
    )
    out = market_data.get_ltp_by_ticker(["GENESYS.NS", "OIVL.BO"])
    assert out == {"GENESYS.NS": 245.9, "OIVL.BO": 6.03}
    assert calls["yahoo"] == ["GENESYS.NS", "OIVL.BO"]


def test_dedupe_and_blank_handling(monkeypatch):
    calls = _patch(
        monkeypatch,
        angel_return={"A": 10.0},
        yahoo_return={},
    )
    out = market_data.get_ltp_by_ticker(["A.NS", "A.NS", "", None])
    assert out == {"A.NS": 10.0}
    # de-duped to a single bare symbol; no Yahoo call needed
    assert calls["angel"] == ["A"]
    assert calls["yahoo"] is None


def test_angel_exception_is_swallowed(monkeypatch):
    def boom(_):
        raise RuntimeError("token dead")

    monkeypatch.setattr(market_data._AngelDataProvider, "get_ltp_bulk", boom)
    monkeypatch.setattr(
        market_data._YFinanceProvider,
        "get_ltp_tickers",
        lambda tickers: {t: 1.0 for t in tickers},
    )
    out = market_data.get_ltp_by_ticker(["X.NS", "Y.BO"])
    assert out == {"X.NS": 1.0, "Y.BO": 1.0}
