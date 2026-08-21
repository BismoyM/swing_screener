"""Headless radar-cache rebuild — shared by the Streamlit tab and the scheduler.

The Multibagger Radar reads a disk cache (``.radar_candidates_cache.json``).
Until now that cache was only ever rebuilt when someone opened the Streamlit
radar tab (or clicked "Refresh Scan"); the React terminal's "Refresh" button
merely re-reads the file. With no headless rebuild the cache went stale for days
and the dashboard kept showing an old PARTIAL run — the "this multibagger is
working??? I see no change" symptom.

This module provides a runtime-free rebuild entrypoint so ``automate.py radar``
(cron) can refresh the cache on a schedule. It reuses the tab's canonical
serialisation and atomic cache-write so both frontends read one identical
artifact — no format divergence.

RESEARCH ONLY — NOT A BUY RECOMMENDATION. No trading-layer imports.
"""

import logging
from typing import Callable, List, Optional

logger = logging.getLogger(__name__)


def rebuild_radar_cache(
    n: int = 30,
    top_n: int = 80,
    progress: Optional[Callable[[str], None]] = None,
) -> List[dict]:
    """Rebuild and persist the radar disk cache; return the serialised rows.

    Mirrors the tab's cold-scan path: source the scan universe from the
    Discovery Funnel (falling back to the service default when unavailable),
    build up to ``n`` company profiles, serialise them, and atomically write the
    shared disk cache (including the run-metadata contract). Raises on a hard
    build failure so the scheduler logs it; the underlying writer never persists
    an error/empty artifact.
    """
    def _say(msg):
        logger.info(msg)
        if progress is not None:
            progress(msg)

    from services.multibagger_service import get_radar_candidates
    # Reuse the tab's canonical serialiser + atomic writer so the scheduled
    # artifact is byte-for-byte the same shape the Streamlit tab produces.
    from tab_multibagger_radar import _profile_to_dict, _write_radar_disk_cache

    universe = None
    try:
        from discovery_funnel import get_research_queue_symbols
        universe = get_research_queue_symbols(top_n=top_n) or None
        if universe:
            _say("radar  universe: {} symbols from discovery funnel".format(len(universe)))
    except Exception as exc:
        logger.debug("discovery funnel unavailable, using service default: %s", exc)
        universe = None

    profiles = get_radar_candidates(universe=universe, n=n)
    result = [_profile_to_dict(p) for p in profiles]
    _write_radar_disk_cache(result)
    _say("radar  rebuilt cache with {} candidate(s)".format(len(result)))
    return result
