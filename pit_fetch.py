#!/usr/bin/env python3
"""Fetch Screener.in annual history for point-in-time multibagger backtests.

Writes a resumable JSON artifact under data/imports/ (gitignored). The Screener
cookie is attached by screener_in._get_session(); this script never reads or
prints it.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Dict

from screener_in import fetch_company_extended
from universe import get_universe

OUT = Path("data/imports/pit_history.json")
WORKERS = 4
SCHEMA_VERSION = 2


def _load() -> dict:
    if OUT.exists():
        try:
            data = json.loads(OUT.read_text())
            if isinstance(data, dict) and isinstance(data.get("companies"), dict):
                return data
        except Exception:
            pass
    return {"_ts": None, "companies": {}}


def _save(data: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    data["_ts"] = datetime.now().isoformat(timespec="seconds")
    partial = OUT.with_suffix(".json.partial")
    partial.write_text(json.dumps(data, indent=2, sort_keys=True))
    partial.replace(OUT)


def _fetch_one(symbol: str) -> tuple:
    data = fetch_company_extended(symbol, force_refresh=True)
    row: Dict[str, object] = {
        "_schema": SCHEMA_VERSION,
        "symbol": symbol,
        "market_cap_cr": data.get("market_cap_cr"),
        "pe": data.get("pe"),
    }
    if data.get("error"):
        row["error"] = data.get("error")
    hist = data.get("history") or {}
    if isinstance(hist, dict):
        row.update(hist)
    return symbol, row


def run() -> dict:
    data = _load()
    companies = data.setdefault("companies", {})
    symbols = list(get_universe())
    todo = [s for s in symbols if not isinstance(companies.get(s), dict)
            or companies.get(s, {}).get("_schema") != SCHEMA_VERSION]
    print(f"PIT fetch: {len(companies)} cached, {len(todo)} remaining, {len(symbols)} universe")
    if not todo:
        _save(data)
        return data

    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futures = {ex.submit(_fetch_one, s): s for s in todo}
        for fut in as_completed(futures):
            sym = futures[fut]
            try:
                sym, row = fut.result()
            except Exception as exc:
                row = {"symbol": sym, "error": str(exc)}
            companies[sym] = row
            done += 1
            if done % 50 == 0 or done == len(todo):
                _save(data)
                elapsed = time.time() - t0
                print(f"PIT fetch: {done}/{len(todo)} this run, {len(companies)}/{len(symbols)} total in {elapsed/60:.1f}m")
    _save(data)
    return data


if __name__ == "__main__":
    run()
