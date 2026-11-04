"""probe_depth.py -- how far back does Angel's FIVE_MINUTE history go? (3 requests)"""
import sys, time
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
import pandas as pd
from market_data import _AngelDataProvider as A
from angel_instruments import get_symbol_token
assert A._connect()
for sym, frm, to in [("RELIANCE", "2021-06-01 09:15", "2021-08-20 15:30"), ("RELIANCE", "2020-01-01 09:15", "2020-03-20 15:30"),
                     ("RELIANCE", "2018-01-01 09:15", "2018-03-20 15:30")]:
    r = A._smart.getCandleData({"exchange": "NSE", "symboltoken": str(get_symbol_token(sym)), "interval": "FIVE_MINUTE",
                                "fromdate": frm, "todate": to})
    rows = (r or {}).get("data") or []
    print(sym, frm[:10], "->", len(rows), "bars", (rows[0][0], rows[-1][0]) if rows else (r or {}).get("message"))
    time.sleep(1.5)
