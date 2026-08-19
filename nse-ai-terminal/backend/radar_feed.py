"""Read-only feed builders for the terminal's Multibagger Radar subtabs.

This mirrors the pure (non-Streamlit) data assembly in
``tab_multibagger_radar.py`` so the React terminal shows the same content as the
Streamlit dashboard. It only READS the isolated telemetry store
(``outcome_store``) — it never writes, scores, or alters any engine.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from datetime import date as _date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_OUTCOME_DB = _REPO_ROOT / "data" / "outcomes" / "outcome_store.db"

_TS_QUESTION_LABELS = {
    "new_growth_engine": "New growth engine",
    "expansion": "Capacity / order-book / customer expansion",
    "structurally_larger_opportunity": "Structurally larger opportunity",
    "durable_vs_cyclical": "Durable (not merely cyclical)",
    "path_to_larger_earnings": "Credible path to larger earnings",
}

_SHORTLIST_N = 7
_FIRST_HORIZON_DAYS = 30


def _import_store():
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    import outcome_store as store  # pure stdlib (json/sqlite3)
    return store


def _first_maturity_date(snapshot_date: str, horizon_days: int = _FIRST_HORIZON_DAYS) -> Optional[str]:
    try:
        d = datetime.strptime(snapshot_date, "%Y-%m-%d").date()
        return (d + timedelta(days=horizon_days)).isoformat()
    except Exception:
        return None


def _load_json_field(snap: dict, field: str) -> dict:
    raw = snap.get(field)
    if not raw:
        return {}
    try:
        return json.loads(raw) if isinstance(raw, str) else dict(raw)
    except Exception:
        return {}


def _ts_grounded_count(snap: dict, rp: dict) -> int:
    if snap.get("ts_score") is not None:
        try:
            return int(round(float(snap["ts_score"])))
        except Exception:
            pass
    return sum(1 for a in rp.get("ts_answers", []) if str(a.get("answer", "")).upper() == "YES")


def _thesis_line(theme: str, ts_grounded: int, ts_unknown: Optional[int]) -> str:
    theme = theme or "Transformation candidate"
    if ts_grounded and ts_grounded >= 1:
        return f"{theme} — {ts_grounded}/5 transformation signals grounded in company disclosures."
    unk = ts_unknown if ts_unknown is not None else 5
    return f"{theme} — no disclosure-grounded transformation signal yet ({unk}/5 UNKNOWN)."


def _main_risk_line(ts_grounded: int, ts_unknown: Optional[int], rp: dict) -> str:
    u = ts_unknown if ts_unknown is not None else max(0, 5 - (ts_grounded or 0))
    if u >= 4:
        return "Transformation thesis largely unverified — 4–5/5 questions UNKNOWN."
    if (ts_grounded or 0) >= 5:
        return "Thesis fully evidence-backed; forward delivery still unproven (execution / valuation risk)."
    if rp.get("needs_human_review"):
        return "Flagged for human review — mixed evidence across the 5 questions."
    return f"Partial evidence — {u}/5 transformation questions still UNKNOWN."


def _ts_evidence_rows(snap: dict) -> List[dict]:
    rp = _load_json_field(snap, "research_profile_json")
    rows: List[dict] = []
    for i, a in enumerate(rp.get("ts_answers", []), 1):
        qid = a.get("question_id", "")
        rows.append({
            "id": f"TS{i}",
            "question_id": qid,
            "label": _TS_QUESTION_LABELS.get(qid, a.get("question", qid)),
            "answer": str(a.get("answer", "UNKNOWN")).upper(),
            "evidence": (a.get("evidence", "") or "").strip()[:260],
            "source": (a.get("source", "") or "").strip(),
            "source_page": (a.get("source_page", "") or "").strip(),
        })
    return rows


def _shortlist_row(snap: dict) -> dict:
    rp = _load_json_field(snap, "research_profile_json")
    meta = _load_json_field(snap, "meta_json")
    ts_grounded = _ts_grounded_count(snap, rp)
    ts_unknown = snap.get("ts_unknown_count")
    theme = meta.get("primary_theme") or "—"
    return {
        "rank": snap.get("rank"),
        "symbol": snap.get("symbol"),
        "sector": snap.get("sector") or "—",
        "theme": theme,
        "conviction": snap.get("conviction_score"),
        "ts_grounded": ts_grounded,
        "ts_total": 5,
        "ts_unknown": ts_unknown,
        "kronos_state": snap.get("kronos_state") or "unavailable",
        "thesis": _thesis_line(theme, ts_grounded, ts_unknown),
        "main_risk": _main_risk_line(ts_grounded, ts_unknown, rp),
        "needs_review": bool(rp.get("needs_human_review")),
    }


def build_outcome_overview() -> dict:
    """Assemble the Live-Validation view. Never writes/scores. On any failure
    returns {'available': False, '_error': ...} so the UI degrades gracefully."""
    try:
        store = _import_store()
        db_path = str(_OUTCOME_DB)
        tops = store.get_snapshots(db_path, cohort="radar_top10")
        if not tops:
            return {"available": False}

        snapshot_date = max(s["snapshot_date"] for s in tops)
        tops = [s for s in tops if s["snapshot_date"] == snapshot_date]
        tops_sorted = sorted(tops, key=lambda s: (s.get("rank") or 99, s.get("symbol") or ""))
        control = store.get_snapshots(db_path, cohort="control", snapshot_date=snapshot_date)

        shortlist = [_shortlist_row(s) for s in tops_sorted[:_SHORTLIST_N]]
        research = {s["symbol"]: _ts_evidence_rows(s) for s in tops_sorted}

        outcomes = store.get_outcomes(db_path)
        by_status = dict(Counter(o["status"] for o in outcomes))
        horizons = sorted({o["horizon_days"] for o in outcomes})
        matured = sum(v for k, v in by_status.items() if k in ("complete", "partial"))
        pending = by_status.get("pending", 0)

        kronos_states = dict(Counter((s.get("kronos_state") or "unavailable") for s in tops_sorted))
        any_kronos = any(k not in ("unavailable", None) for k in kronos_states)

        try:
            age_days = (_date.today() - datetime.strptime(snapshot_date, "%Y-%m-%d").date()).days
        except Exception:
            age_days = None
        freshness = "unknown" if age_days is None else ("fresh" if age_days <= 7 else "stale")

        grounded = sum(
            1 for s in tops_sorted
            if _ts_grounded_count(s, _load_json_field(s, "research_profile_json")) >= 1
        )

        return {
            "available": True,
            "snapshot_date": snapshot_date,
            "cohort_label": "FROZEN HISTORICAL COHORT",
            "shortlist": shortlist,
            "research": research,
            "cohort_symbols": [s["symbol"] for s in tops_sorted],
            "validation": {
                "discovery_funnel": "PIT-tested — weak standalone edge (manageability filter)",
                "conviction_v2": "Partially PIT-validated — frozen (not tuned to history)",
                "outcome_engine": "LIVE",
                "first_maturity_horizon": _FIRST_HORIZON_DAYS,
                "first_maturity_date": _first_maturity_date(snapshot_date, _FIRST_HORIZON_DAYS),
            },
            "cohort": {
                "top10": len(tops_sorted),
                "control": len(control),
                "outcomes_total": len(outcomes),
                "pending": pending,
                "matured": matured,
                "by_status": by_status,
                "horizons": horizons,
            },
            "kronos": {
                "status": "PROMISING / RESEARCH ONLY",
                "affects_conviction": False,
                "states": kronos_states,
                "any_confirmation": any_kronos,
                "confirmations": {"5D": None, "10D": None, "20D": None},
                "note": ("Recorded as metadata only — never used in Conviction V2 or any "
                         "score. Best treated as a short-horizon (~5–20D) confirmation "
                         "signal, not a multibagger predictor."),
            },
            "data_quality": {
                "snapshot_age_days": age_days,
                "freshness": freshness,
                "n": len(tops_sorted),
                "priced": sum(1 for s in tops_sorted if s.get("entry_price")),
                "with_research": sum(1 for s in tops_sorted if s.get("research_profile_json")),
                "grounded": grounded,
                "control_n": len(control),
                "control_priced": sum(1 for s in control if s.get("entry_price")),
            },
        }
    except Exception as exc:  # pragma: no cover - defensive
        return {"available": False, "_error": str(exc)}
