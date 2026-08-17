"""
daily_engine.morning_kronos — bridge that lets the MORNING BRIEF embed the Kronos
"🤖 KRONOS DISCOVERIES" section inline (no separate email / no separate report).

It runs the daily engine's Kronos short-horizon (5–20D) confirmation/discovery layer
and returns a ready-to-embed HTML card. It is deliberately:

  * FAIL-SAFE   — any error returns a compact note (or '') and NEVER raises, so a
                  Kronos/torch hiccup can never break or delay the morning brief.
  * READ-ONLY   — decision-support only; never places orders, never mutates scoring.
  * TUNABLE     — universe / enable are overridable via env without code changes:
                    MORNING_KRONOS_ENABLED        '0' disables the section (default on)
                    MORNING_KRONOS_INDEX          discovery index (default settings default)
                    MORNING_KRONOS_MAX_UNIVERSE   hard universe cap (default 250)
                    MORNING_KRONOS_ONLY           comma-separated symbols to run EXCLUSIVELY

Persisting is ON by default (cohort 'morning_engine') so Kronos states are recorded
for later outcome validation; it is idempotent (UNIQUE(snapshot_date, symbol, cohort)).
"""
from __future__ import annotations

import os
import sys


def _enabled() -> bool:
    return os.environ.get("MORNING_KRONOS_ENABLED", "1").strip().lower() not in ("0", "false", "no")


def build_kronos_section_html() -> str:
    """Run the Kronos layer and return an HTML card for the morning brief.

    Returns '' when disabled or when there is nothing to show; returns a small
    non-alarming note if the engine errors out. Never raises.
    """
    if not _enabled():
        return ""

    try:
        from daily_engine import pipeline as _pipeline
        from daily_engine import report as _report
        from daily_engine import settings as _settings

        index = os.environ.get("MORNING_KRONOS_INDEX", _settings.KRONOS_DISCOVERY_INDEX)
        only_env = os.environ.get("MORNING_KRONOS_ONLY", "").strip()
        only = [s.strip().upper() for s in only_env.split(",") if s.strip()] or None
        try:
            max_universe = int(os.environ.get("MORNING_KRONOS_MAX_UNIVERSE", "250"))
        except ValueError:
            max_universe = 250

        ctx = _pipeline.run(
            index=index,
            only_symbols=only,
            run_kronos=True,
            run_pretrade=False,   # not needed for the discovery card; avoids extra broker calls
            persist=True,
            top_n=_settings.TOP_N_WATCHLIST,
            max_universe=max_universe,
        )
        return _report.render_kronos_html(ctx)
    except Exception as exc:  # never break the morning brief
        sys.stderr.write("[morning_kronos] skipped (engine error): %r\n" % (exc,))
        return (
            '<div style="background:#fff8e1;border:1px solid #ffe0a3;border-radius:8px;'
            'margin:16px 0;padding:12px 16px;color:#8a6d3b;font-family:Arial,sans-serif">'
            '&#129302; <b>Kronos</b> — temporarily unavailable this morning '
            '(engine error; other sections are unaffected).</div>'
        )
