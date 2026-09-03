import gzip
import io
import sqlite3
import zipfile
from datetime import date

import pandas as pd
import pytest

import options_history as oh


COLUMNS = [
    "TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "FinInstrmId", "ISIN",
    "TckrSymb", "SctySrs", "XpryDt", "FininstrmActlXpryDt", "StrkPric",
    "OptnTp", "FinInstrmNm", "OpnPric", "HghPric", "LwPric", "ClsPric",
    "LastPric", "PrvsClsgPric", "UndrlygPric", "SttlmPric", "OpnIntrst",
    "ChngInOpnIntrst", "TtlTradgVol", "TtlTrfVal", "TtlNbOfTxsExctd", "SsnId",
    "NewBrdLotQty", "Rmks", "Rsvd1", "Rsvd2", "Rsvd3", "Rsvd4",
]


def _row(**kw):
    base = dict((c, "") for c in COLUMNS)
    base.update({
        "TradDt": "2026-11-23", "BizDt": "2026-11-23", "Sgmt": "FO", "Src": "NSE",
        "FinInstrmTp": "IDO", "FinInstrmId": "1", "TckrSymb": "NIFTY",
        "XpryDt": "2026-11-26", "FininstrmActlXpryDt": "2026-11-26",
        "StrkPric": "23800.00", "OptnTp": "CE", "FinInstrmNm": "NIFTY OPT",
        "OpnPric": "700", "HghPric": "730", "LwPric": "690", "ClsPric": "724.85",
        "LastPric": "725", "PrvsClsgPric": "710", "UndrlygPric": "23914.45",
        "SttlmPric": "724.85", "OpnIntrst": "5980", "ChngInOpnIntrst": "12",
        "TtlTradgVol": "100", "TtlTrfVal": "7248500", "TtlNbOfTxsExctd": "5",
        "SsnId": "F1", "NewBrdLotQty": "65",
    })
    base.update(kw)
    return base


def _write_cache(path, rows):
    df = pd.DataFrame(rows, columns=COLUMNS)
    with gzip.open(str(path), "wt") as fh:
        df.to_csv(fh, index=False)


@pytest.fixture()
def hist(tmp_path, monkeypatch):
    monkeypatch.setattr(oh, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(oh, "DB_PATH", str(tmp_path / "fo_history.db"))
    monkeypatch.setattr(oh, "_DB_INITIALIZED", False)
    monkeypatch.setattr(oh, "_throttle", lambda: None)
    return tmp_path


def test_schema_parsing_filters_options_and_keeps_blank_numeric_nan(hist):
    rows = [
        _row(FinInstrmId="ce", OptnTp="CE"),
        _row(FinInstrmId="pe", OptnTp="PE", ClsPric="", StrkPric="23900.00"),
        _row(FinInstrmId="future", FinInstrmTp="IDF", OptnTp="", StrkPric=""),
    ]
    _write_cache(hist / "fo_bhavcopy_2026-11-23.csv.gz", rows)

    df = oh.load_day(date(2026, 11, 23))

    assert len(df) == 2
    assert set(df["option_type"]) == {"CE", "PE"}
    assert "oi_lots" in df.columns
    assert pd.isna(df[df["option_type"] == "PE"].iloc[0]["close"])


def test_oi_lots_invariant_is_documented_and_not_multiplied(hist):
    _write_cache(hist / "fo_bhavcopy_2026-11-23.csv.gz", [_row(OpnIntrst="5980", NewBrdLotQty="65")])
    oh.index_day(date(2026, 11, 23))

    chain = oh.get_chain("NIFTY", date(2026, 11, 23))

    assert "oi_lots" in oh.__doc__
    assert "Angel OI" in oh.__doc__
    assert chain.iloc[0]["oi_lots"] == 5980
    assert chain.iloc[0]["lot_size"] == 65
    assert chain.iloc[0]["oi_lots"] != 5980 * 65


def test_query_chain_contract_series_expiries_and_underlying(hist):
    rows = [
        _row(TradDt="2026-11-23", BizDt="2026-11-23", OptnTp="CE", ClsPric="724.85"),
        _row(TradDt="2026-11-23", BizDt="2026-11-23", OptnTp="PE", StrkPric="23800.00", ClsPric="50"),
        _row(TradDt="2026-11-24", BizDt="2026-11-24", OptnTp="CE", ClsPric="760", UndrlygPric="24000"),
    ]
    _write_cache(hist / "fo_bhavcopy_2026-11-23.csv.gz", rows[:2])
    _write_cache(hist / "fo_bhavcopy_2026-11-24.csv.gz", [rows[2]])
    oh.build_index()

    chain = oh.get_chain("nifty", date(2026, 11, 23), expiry="2026-11-26")
    series = oh.get_contract_series("NIFTY", "2026-11-26", 23800.0, "CE", date(2026, 11, 23), date(2026, 11, 24))
    under = oh.get_underlying_series("NIFTY", date(2026, 11, 23), date(2026, 11, 24))

    assert len(chain) == 2
    assert list(series["close"]) == [724.85, 760.0]
    assert oh.available_dates("NIFTY") == [date(2026, 11, 23), date(2026, 11, 24)]
    assert oh.expiries_for("NIFTY", date(2026, 11, 23)) == ["2026-11-26"]
    assert list(under["underlying_price"]) == [23914.45, 24000.0]


def test_reindex_is_idempotent_and_blank_numeric_is_null_in_db(hist):
    _write_cache(hist / "fo_bhavcopy_2026-11-23.csv.gz", [_row(ClsPric="")])

    oh.index_day(date(2026, 11, 23))
    oh.index_day(date(2026, 11, 23))

    conn = sqlite3.connect(str(hist / "fo_history.db"))
    rows = conn.execute("SELECT COUNT(*), close FROM fo_options").fetchone()
    conn.close()
    assert rows[0] == 1
    assert rows[1] is None


def test_weekend_and_holiday_skip_logic(hist, monkeypatch):
    called = []

    def fake_get(*args, **kwargs):
        called.append(args)
        raise AssertionError("weekend should not hit network")

    monkeypatch.setattr(oh.requests, "get", fake_get)
    assert oh.fetch_day(date(2026, 11, 22)) is None  # Sunday
    assert (hist / "fo_bhavcopy_2026-11-22.no_data").exists()
    assert called == []

    stats = oh.download_range(date(2026, 11, 21), date(2026, 11, 22))
    assert stats["weekend"] == 2


def _zip_bytes(csv_text):
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        zf.writestr("BhavCopy.csv", csv_text)
    return bio.getvalue()


class FakeResponse:
    def __init__(self, status_code=200, content=b"", content_type="application/zip"):
        self.status_code = status_code
        self.content = content
        self.headers = {"content-type": content_type}


def test_corrupt_html_response_marks_no_data(hist, monkeypatch):
    monkeypatch.setattr(oh.requests, "get", lambda *a, **k: FakeResponse(200, b"<html>no</html>", "text/html"))

    assert oh.fetch_day(date(2026, 11, 23)) is None
    assert (hist / "fo_bhavcopy_2026-11-23.no_data").exists()


def test_fetch_day_extracts_zip_to_gzip_cache(hist, monkeypatch):
    csv_text = pd.DataFrame([_row()], columns=COLUMNS).to_csv(index=False)
    monkeypatch.setattr(oh.requests, "get", lambda *a, **k: FakeResponse(200, _zip_bytes(csv_text)))

    path = oh.fetch_day(date(2026, 11, 23))

    assert path.endswith(".csv.gz")
    df = oh.load_day(date(2026, 11, 23))
    assert len(df) == 1


def test_blocked_response_is_surfaced(hist, monkeypatch):
    monkeypatch.setattr(oh.requests, "get", lambda *a, **k: FakeResponse(403, b"blocked", "text/plain"))

    with pytest.raises(oh.NSEBlockedError):
        oh.fetch_day(date(2026, 11, 23))
