"""
screener_bulk.py — pull the whole universe from screener.in SCREEN pages
using an authenticated session (your own login cookie).

Why: per-company scraping (1,119 pages) gets rate-limited. A screen shows
25 companies per page with Market Cap / P/E / ROCE / quarterly growth all at
once → the full universe is ~80 light requests instead of 1,119.

Screen results require login, so this reads your session cookie from
    data/imports/screener_cookie.txt   (git-ignored, never logged/committed)
or the SCREENER_SESSIONID environment variable.

Output: data/imports/screener_universe.json  {symbol: {snapshot fields}}
        (also git-ignored — it's bulk third-party data)

Usage:
    python3 screener_bulk.py                       # default query, all pages
    python3 screener_bulk.py --query "Market Capitalization > 100"
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import time
import warnings
from pathlib import Path
from typing import Dict, Optional

from bs4 import BeautifulSoup

warnings.filterwarnings("ignore")
log = logging.getLogger("screener_bulk")

from screener_in import _http_get_with_retry, _parse_num  # reuse resilient GET + num parser

_IMPORTS_DIR = Path(__file__).parent / "data" / "imports"
_COOKIE_FILE = _IMPORTS_DIR / "screener_cookie.txt"
_OUT_FILE = _IMPORTS_DIR / "screener_universe.json"
_SCREEN_URL = "https://www.screener.in/screen/raw/"
_DEFAULT_QUERY = "Market Capitalization > 100"
_PAGE_CAP = 200                      # safety: max pages (200 * 25 = 5000 rows)
_PAGE_DELAY = 0.5                    # polite delay between page fetches

# Normalize screener column headers → stable keys. Matching is done on a
# lowercased, symbol-stripped version so it tolerates unit suffixes.
_COL_MAP = [
    ("mar cap", "market_cap_cr"),
    ("market cap", "market_cap_cr"),
    ("p/e", "pe"),
    ("cmp", "cmp"),
    ("roce", "roce"),
    ("roe", "roe"),
    ("div yld", "div_yield"),
    ("qtr profit var", "qtr_profit_var"),
    ("qtr sales var", "qtr_sales_var"),
    ("np qtr", "np_qtr"),
    ("sales qtr", "sales_qtr"),
    ("sales var", "sales_var"),
    ("profit var", "profit_var"),
    ("debt", "debt"),
    ("promoter", "promoter_pct"),
    ("sales growth", "sales_growth"),
    ("profit growth", "profit_growth"),
    ("opm", "opm"),
    ("pledged", "pledged_pct"),
]


def _load_cookie() -> Optional[str]:
    env = os.environ.get("SCREENER_SESSIONID")
    if env:
        return env.strip()
    if _COOKIE_FILE.exists():
        val = _COOKIE_FILE.read_text().strip()
        # tolerate "sessionid=xxxx" or a full cookie string
        m = re.search(r"sessionid=([^;\s]+)", val)
        return m.group(1) if m else (val or None)
    return None


def _session_with_cookie(cookie: str):
    import requests
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Referer": "https://www.screener.in/screens/",
    })
    s.cookies.set("sessionid", cookie, domain=".screener.in")
    return s


def _norm_header(h: str) -> Optional[str]:
    low = h.lower().strip()
    for needle, key in _COL_MAP:
        if needle in low:
            return key
    return None


def _parse_screen_page(html: str):
    """Return (rows, header_keys). rows = list of {symbol, name, <fields>}."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if not table:
        return [], []
    trs = table.find_all("tr")
    if not trs:
        return [], []
    header_cells = [c.get_text(" ", strip=True) for c in trs[0].find_all(["th", "td"])]
    keys = [_norm_header(h) for h in header_cells]

    rows = []
    for tr in trs[1:]:
        cells = tr.find_all(["td", "th"])
        if not cells:
            continue
        texts = [c.get_text(" ", strip=True) for c in cells]
        # skip footer/median rows (no company link)
        link = tr.find("a", href=re.compile(r"/company/"))
        if not link:
            continue
        m = re.search(r"/company/([^/]+)/", link.get("href", ""))
        symbol = m.group(1).upper() if m else None
        if not symbol:
            continue
        row = {"symbol": symbol, "name": link.get_text(strip=True)}
        for key, txt in zip(keys, texts):
            if key and key not in row:
                row[key] = _parse_num(txt)
        rows.append(row)
    return rows, [k for k in keys if k]


def fetch_universe_snapshot(query: str = _DEFAULT_QUERY,
                            cookie: Optional[str] = None) -> Dict[str, dict]:
    cookie = cookie or _load_cookie()
    if not cookie:
        raise RuntimeError(
            f"No session cookie. Put your screener.in sessionid in {_COOKIE_FILE} "
            "or set SCREENER_SESSIONID.")
    sess = _session_with_cookie(cookie)

    out: Dict[str, dict] = {}
    all_keys = set()
    from urllib.parse import quote_plus
    q = quote_plus(query)
    for page in range(1, _PAGE_CAP + 1):
        url = f"{_SCREEN_URL}?query={q}&page={page}"
        resp = _http_get_with_retry(sess, url, timeout=20)
        if resp is None or resp.status_code != 200:
            log.warning("page %d: status %s — stopping", page,
                        getattr(resp, "status_code", "none"))
            break
        if "Get a free account" in resp.text or "Register - Screener" in (
                BeautifulSoup(resp.text, "html.parser").title.string or ""
                if BeautifulSoup(resp.text, "html.parser").title else ""):
            raise RuntimeError(
                "Screener returned a login wall — the sessionid cookie is "
                "missing/expired. Re-copy it from your browser.")
        rows, keys = _parse_screen_page(resp.text)
        all_keys.update(keys)
        if not rows:
            log.info("page %d: no rows — done (%d companies)", page, len(out))
            break
        for r in rows:
            out[r["symbol"]] = r
        log.info("page %2d: +%d rows (total %d)", page, len(rows), len(out))
        time.sleep(_PAGE_DELAY)

    log.info("columns captured: %s", sorted(all_keys))
    return out


def save_snapshot(data: Dict[str, dict]) -> Path:
    _IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"_ts": time.time(), "count": len(data), "companies": data}
    _OUT_FILE.write_text(json.dumps(payload, default=str, indent=0))
    return _OUT_FILE


def load_snapshot() -> Dict[str, dict]:
    if _OUT_FILE.exists():
        try:
            return json.loads(_OUT_FILE.read_text()).get("companies", {})
        except Exception:
            pass
    return {}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="Bulk screener.in universe snapshot")
    ap.add_argument("--query", default=_DEFAULT_QUERY)
    args = ap.parse_args()

    data = fetch_universe_snapshot(args.query)
    p = save_snapshot(data)
    print(f"\nSaved {len(data)} companies -> {p}")
    # show a sample + field coverage
    if data:
        sample = next(iter(data.values()))
        print("Sample row:", json.dumps(sample, default=str))
        keys = {}
        for r in data.values():
            for k, v in r.items():
                if v is not None:
                    keys[k] = keys.get(k, 0) + 1
        print("Field coverage:", {k: f"{v}/{len(data)}" for k, v in sorted(keys.items())})
