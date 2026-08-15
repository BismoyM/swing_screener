"""
daily_engine.__main__ — CLI entry point.

    python -m daily_engine [options]

Runs the daily morning stock + entry prediction engine and prints the shortlist.
The engine is read-only decision support — it never places paper or broker orders.
"""
from __future__ import annotations

import argparse
import sys

from daily_engine import settings, pipeline, report as report_mod


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="daily_engine",
        description="Daily NSE morning stock + entry prediction engine "
                    "(VIVEK primary · OUR secondary · Kronos discovery/confirmation).",
    )
    p.add_argument("--index", default=settings.KRONOS_DISCOVERY_INDEX,
                   help="Kronos discovery universe: 50|100|200|500 (default 100 = NIFTY100).")
    p.add_argument("--symbols", default="",
                   help="Comma-separated extra symbols to force-include in the universe.")
    p.add_argument("--only", default="",
                   help="Comma-separated symbols to run EXCLUSIVELY (skip the discovery index).")
    p.add_argument("--our-full", action="store_true",
                   help="Widen OUR discovery with its full-universe scan (slower).")
    p.add_argument("--no-kronos", action="store_true", help="Skip the Kronos layer entirely.")
    p.add_argument("--no-pretrade", action="store_true", help="Skip read-only pretrade validation.")
    p.add_argument("--no-persist", action="store_true", help="Do not write the outcome snapshot.")
    p.add_argument("--db", default=None, help="Outcome store DB path (default: engine default).")
    p.add_argument("--top", type=int, default=settings.TOP_N_WATCHLIST, help="Top-N watchlist size.")
    p.add_argument("--max-universe", type=int, default=250, help="Hard cap on universe size.")
    p.add_argument("--html", action="store_true", help="Emit the report as HTML instead of text.")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    extra = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    only = [s.strip().upper() for s in args.only.split(",") if s.strip()]

    ctx = pipeline.run(
        index=args.index,
        extra_symbols=extra or None,
        only_symbols=only or None,
        our_full=args.our_full,
        run_kronos=not args.no_kronos,
        run_pretrade=not args.no_pretrade,
        persist=not args.no_persist,
        db_path=args.db,
        top_n=args.top,
        max_universe=args.max_universe,
    )

    if args.html:
        print(report_mod.render_html(ctx))
    else:
        print(ctx["report_text"])
    sys.stderr.write(
        "\n[daily_engine] universe=%d union=%d entry_ready=%d snapshot_rows=%d elapsed=%ss\n"
        % (ctx["universe_size"], ctx["union_size"],
           len(pipeline.entry_ready(ctx)), ctx["rows_written"], ctx["elapsed_s"])
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
