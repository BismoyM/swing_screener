from collections import defaultdict, deque
from typing import Dict, List, Optional, Tuple

import pandas as pd

_LAST_PARSE_ERRORS = []
_LAST_MATCH_ERRORS = []


BROKER_COLUMN_SETS = {
    "angel_one": {
        "symbol",
        "exchange",
        "segment",
        "series",
        "trade date",
        "trade type",
        "quantity",
        "price",
        "trade no",
        "order no",
    },
    "zerodha": {
        "symbol",
        "trade date",
        "exchange",
        "segment",
        "series",
        "trade type",
        "quantity",
        "price",
        "order id",
        "trade id",
        "order execution time",
    },
    "upstox": {
        "instrument name",
        "trade date",
        "buy/sell",
        "quantity",
        "price",
        "exchange",
    },
}


def _normalise_col(name: object) -> str:
    return str(name or "").strip().lower().replace("_", " ")


def _find_column(columns: List[str], keywords: Tuple[str, ...], exclude: Tuple[str, ...] = ()) -> Optional[str]:
    normalised = {col: _normalise_col(col) for col in columns}
    for col, norm in normalised.items():
        if all(word in norm for word in keywords) and not any(word in norm for word in exclude):
            return col
    for col, norm in normalised.items():
        if any(word in norm for word in keywords) and not any(word in norm for word in exclude):
            return col
    return None


def _normalised_column_lookup(df: pd.DataFrame) -> Dict[str, str]:
    return {_normalise_col(col): col for col in df.columns}


def _build_generic_mapping(df: pd.DataFrame) -> Dict[str, Optional[str]]:
    columns = list(df.columns)
    mapping = {
        "symbol": _find_column(columns, ("symbol",))
        or _find_column(columns, ("ticker",))
        or _find_column(columns, ("instrument",), exclude=("type",))
        or _find_column(columns, ("security",)),
        "date": _find_column(columns, ("trade", "date"))
        or _find_column(columns, ("order", "execution", "time"))
        or _find_column(columns, ("date",)),
        "trade_type": _find_column(columns, ("trade", "type"))
        or _find_column(columns, ("buy", "sell"))
        or _find_column(columns, ("side",))
        or _find_column(columns, ("type",), exclude=("instrument", "product", "order")),
        "quantity": _find_column(columns, ("quantity",))
        or _find_column(columns, ("qty",)),
        "price": _find_column(columns, ("average", "price"))
        or _find_column(columns, ("avg", "price"))
        or _find_column(columns, ("trade", "price"))
        or _find_column(columns, ("price",), exclude=("trigger",)),
        "exchange": _find_column(columns, ("exchange",)),
    }
    required = ("symbol", "date", "trade_type", "quantity", "price")
    if any(not mapping[key] for key in required):
        raise ValueError(
            "Unrecognized broker trade CSV. Expected Angel One, Zerodha, Upstox, "
            "or generic columns for symbol, date, buy/sell, quantity, and price."
        )
    return mapping


def detect_broker(df: pd.DataFrame) -> str:
    columns = set(_normalised_column_lookup(df))
    if BROKER_COLUMN_SETS["angel_one"].issubset(columns):
        return "angel_one"
    if BROKER_COLUMN_SETS["zerodha"].issubset(columns):
        return "zerodha"
    if BROKER_COLUMN_SETS["upstox"].issubset(columns):
        return "upstox"
    _build_generic_mapping(df)
    return "generic"


def _symbol_from_row(row: pd.Series, symbol_col: str, broker: str, series_col: Optional[str] = None) -> str:
    raw_symbol = str(row.get(symbol_col, "") or "").strip().upper()
    if not raw_symbol:
        raise ValueError("missing symbol")
    if raw_symbol.endswith(".NS") or raw_symbol.endswith(".BO"):
        raw_symbol = raw_symbol.rsplit(".", 1)[0]
    if broker == "upstox" and "(" in raw_symbol:
        raw_symbol = raw_symbol.split("(", 1)[0].strip()
    if raw_symbol.endswith("-EQ"):
        raw_symbol = raw_symbol[:-3]
    if series_col:
        series = str(row.get(series_col, "") or "").strip().upper()
        if series and raw_symbol.endswith("-" + series):
            raw_symbol = raw_symbol[: -(len(series) + 1)]
    return raw_symbol.strip()


def _parse_trade_date(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        raise ValueError("missing trade date")
    parsed = pd.to_datetime(value, errors="coerce", dayfirst=True)
    if pd.isna(parsed):
        raise ValueError("invalid trade date")
    return parsed.date().isoformat()


def _parse_trade_type(value: object) -> str:
    text = str(value or "").strip().upper()
    if "BUY" in text:
        return "BUY"
    if "SELL" in text:
        return "SELL"
    raise ValueError("invalid trade type")


def _parse_quantity(value: object) -> int:
    qty = pd.to_numeric(value, errors="coerce")
    if pd.isna(qty):
        raise ValueError("invalid quantity")
    qty_int = int(abs(float(qty)))
    if qty_int <= 0:
        raise ValueError("quantity must be positive")
    return qty_int


def _parse_price(value: object) -> float:
    price = pd.to_numeric(value, errors="coerce")
    if pd.isna(price):
        raise ValueError("invalid price")
    price_float = round(float(price), 4)
    if price_float <= 0:
        raise ValueError("price must be positive")
    return price_float


def _parse_exchange(value: object, symbol: str) -> str:
    text = str(value or "").strip().upper()
    if "BSE" in text or symbol.endswith(".BO"):
        return "BSE"
    return "NSE"


def _column_mapping_for_broker(df: pd.DataFrame, broker: str) -> Dict[str, Optional[str]]:
    _lookup = _normalised_column_lookup(df)
    if broker == "angel_one":
        return {
            "symbol": _lookup["symbol"],
            "date": _lookup["trade date"],
            "trade_type": _lookup["trade type"],
            "quantity": _lookup["quantity"],
            "price": _lookup["price"],
            "exchange": _lookup["exchange"],
            "series": _lookup["series"],
        }
    if broker == "zerodha":
        return {
            "symbol": _lookup["symbol"],
            "date": _lookup["trade date"],
            "trade_type": _lookup["trade type"],
            "quantity": _lookup["quantity"],
            "price": _lookup["price"],
            "exchange": _lookup["exchange"],
            "series": _lookup["series"],
        }
    if broker == "upstox":
        return {
            "symbol": _lookup["instrument name"],
            "date": _lookup["trade date"],
            "trade_type": _lookup["buy/sell"],
            "quantity": _lookup["quantity"],
            "price": _lookup["price"],
            "exchange": _lookup["exchange"],
            "series": None,
        }
    mapping = _build_generic_mapping(df)
    mapping["series"] = None
    return mapping


def parse_trades(df: pd.DataFrame) -> List[dict]:
    global _LAST_PARSE_ERRORS
    _LAST_PARSE_ERRORS = []

    broker = detect_broker(df)
    mapping = _column_mapping_for_broker(df, broker)
    trades = []

    for row_pos, (_, row) in enumerate(df.iterrows()):
        try:
            raw_symbol = str(row.get(mapping["symbol"], "") or "").strip().upper()
            symbol = _symbol_from_row(row, mapping["symbol"], broker, mapping.get("series"))
            trade = {
                "symbol": symbol,
                "trade_date": _parse_trade_date(row.get(mapping["date"])),
                "trade_type": _parse_trade_type(row.get(mapping["trade_type"])),
                "quantity": _parse_quantity(row.get(mapping["quantity"])),
                "price": _parse_price(row.get(mapping["price"])),
                "exchange": _parse_exchange(row.get(mapping.get("exchange")), raw_symbol or symbol),
                "broker": broker,
                "raw_row": row_pos,
            }
            trades.append(trade)
        except Exception as exc:
            _LAST_PARSE_ERRORS.append("Row {0} skipped: {1}".format(row_pos + 2, exc))

    return trades


def match_trades(trades: List[dict]) -> List[dict]:
    global _LAST_MATCH_ERRORS
    _LAST_MATCH_ERRORS = []

    lots = defaultdict(deque)
    matched = []
    ordered = sorted(
        trades,
        key=lambda t: (t.get("trade_date") or "", int(t.get("raw_row") or 0), t.get("trade_type") or ""),
    )

    for trade in ordered:
        symbol = trade.get("symbol")
        if not symbol:
            continue

        if trade.get("trade_type") == "BUY":
            lots[symbol].append({
                "entry_date": trade.get("trade_date"),
                "entry_price": float(trade.get("price") or 0),
                "remaining": int(trade.get("quantity") or 0),
                "broker": trade.get("broker") or "generic",
            })
            continue

        sell_remaining = int(trade.get("quantity") or 0)
        while sell_remaining > 0 and lots[symbol]:
            buy_lot = lots[symbol][0]
            shares = min(buy_lot["remaining"], sell_remaining)
            entry_price = float(buy_lot["entry_price"])
            exit_price = float(trade.get("price") or 0)
            pnl = round((exit_price - entry_price) * shares, 2)
            pnl_pct = round((exit_price / entry_price - 1) * 100, 2) if entry_price else None
            matched.append({
                "symbol": symbol,
                "entry_date": buy_lot["entry_date"],
                "entry_price": entry_price,
                "exit_date": trade.get("trade_date"),
                "exit_price": exit_price,
                "shares": shares,
                "pnl": pnl,
                "pnl_pct": pnl_pct,
                "status": "CLOSED",
                "broker": buy_lot["broker"],
            })
            buy_lot["remaining"] -= shares
            sell_remaining -= shares
            if buy_lot["remaining"] == 0:
                lots[symbol].popleft()

        if sell_remaining > 0:
            _LAST_MATCH_ERRORS.append(
                "Unmatched SELL skipped for {0} on {1}: {2} shares".format(
                    symbol,
                    trade.get("trade_date") or "unknown date",
                    sell_remaining,
                )
            )

    for symbol, queue in lots.items():
        for buy_lot in queue:
            if buy_lot["remaining"] <= 0:
                continue
            matched.append({
                "symbol": symbol,
                "entry_date": buy_lot["entry_date"],
                "entry_price": float(buy_lot["entry_price"]),
                "exit_date": None,
                "exit_price": None,
                "shares": int(buy_lot["remaining"]),
                "pnl": None,
                "pnl_pct": None,
                "status": "OPEN",
                "broker": buy_lot["broker"],
            })

    return sorted(matched, key=lambda t: (t.get("entry_date") or "", t.get("symbol") or ""))


def import_to_journal(matched: List[dict]) -> dict:
    from journal import add_trade, close_trade, get_all_trades

    existing_trades = get_all_trades(limit=1000000) or []
    existing_keys = {
        (
            str(t.get("symbol") or "").upper(),
            str(t.get("entry_date") or ""),
            round(float(t.get("entry_price") or 0), 4),
            int(t.get("shares") or 0),
        )
        for t in existing_trades
    }

    imported = 0
    skipped = 0
    errors = []

    for trade in matched:
        try:
            key = (
                str(trade.get("symbol") or "").upper(),
                str(trade.get("entry_date") or ""),
                round(float(trade.get("entry_price") or 0), 4),
                int(trade.get("shares") or 0),
            )
            if key in existing_keys:
                skipped += 1
                continue

            entry_price = round(float(trade.get("entry_price") or 0), 4)
            stop_loss = round(entry_price * 0.93, 2)
            shares = int(trade.get("shares") or 0)
            broker = trade.get("broker") or "generic"
            trade_id = add_trade(
                symbol=str(trade.get("symbol") or "").upper(),
                entry_price=entry_price,
                stop_loss=stop_loss,
                shares=shares,
                entry_date=trade.get("entry_date"),
                setup_notes="Imported from {0} CSV".format(broker),
                setup_type="REAL_TRADE",
            )
            if not trade_id:
                raise ValueError("journal add_trade() did not return a trade id")

            if trade.get("status") == "CLOSED" and trade.get("exit_price") is not None:
                close_trade(
                    int(trade_id),
                    float(trade.get("exit_price")),
                    exit_reason="MANUAL",
                    exit_date=trade.get("exit_date"),
                )

            existing_keys.add(key)
            imported += 1
        except Exception as exc:
            errors.append(
                "{0} {1}: {2}".format(
                    trade.get("symbol") or "UNKNOWN",
                    trade.get("entry_date") or "unknown entry",
                    exc,
                )
            )

    return {"imported": imported, "skipped": skipped, "errors": errors}


def get_real_trades() -> List[dict]:
    from journal import get_all_trades

    trades = get_all_trades(limit=1000000) or []
    real_trades = [
        trade for trade in trades
        if str(trade.get("setup_type") or "").upper() == "REAL_TRADE"
    ]
    return sorted(
        real_trades,
        key=lambda trade: (trade.get("entry_date") or "", trade.get("id") or 0),
        reverse=True,
    )


def get_parse_errors() -> List[str]:
    return list(_LAST_PARSE_ERRORS)


def get_match_errors() -> List[str]:
    return list(_LAST_MATCH_ERRORS)
