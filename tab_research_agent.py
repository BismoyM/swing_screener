# tab_research_agent.py — Streamlit dashboard for the LangGraph Multibagger
# research agent (TS-checklist review + human sign-off queue).
#
# Architecture tier: UI (read-only over research artifacts).
#   * It only DISPLAYS research profiles produced by multibagger_research_agent
#     and records a HUMAN sign-off decision to a sidecar JSON file.
#   * NO trading logic, NO Conviction V2 scoring, NO order placement here.
#     ts_score / ready_for_conviction_v2 are read straight from the profile —
#     the dashboard never computes or modifies them.
#
# Runs two ways:
#   * embedded  :  from tab_research_agent import render_research_agent_tab
#   * standalone:  streamlit run tab_research_agent.py
#
# Streamlit is imported lazily inside render_* so the pure data helpers
# (load_profiles / summarize_profiles / sign-off IO) stay unit-testable without
# a Streamlit runtime.

from __future__ import annotations

import glob
import json
import os
from datetime import datetime, timezone
from typing import Dict, List, Optional

# Keep in sync with multibagger_research_agent.HUMAN_SIGNOFF_TS_SCORE.
HUMAN_SIGNOFF_TS_SCORE = 60

TS_LABELS = {
    "new_growth_engine":               "TS1 · New growth engine?",
    "expansion":                       "TS2 · Capacity / order / customer expansion?",
    "structurally_larger_opportunity": "TS3 · Structurally larger opportunity?",
    "durable_vs_cyclical":             "TS4 · Durable (not merely cyclical)?",
    "path_to_larger_earnings":         "TS5 · Credible path to materially larger earnings?",
}
ANSWER_ICON = {"YES": "✅", "NO": "❌", "UNKNOWN": "⚪"}


# ── path resolution (env-overridable so tests can inject temp dirs) ───────────

def _repo_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def profile_dir() -> str:
    return os.environ.get("RESEARCH_PROFILE_DIR") or os.path.join(_repo_dir(), "data", "research_profiles")


def queue_path() -> str:
    return os.environ.get("RESEARCH_QUEUE_PATH") or os.path.join(_repo_dir(), "research_queue.json")


def signoff_path() -> str:
    return os.environ.get("RESEARCH_SIGNOFF_PATH") or os.path.join(_repo_dir(), "data", "research_signoff.json")


# ── data loading (pure, no Streamlit) ────────────────────────────────────────

def _read_json(path: str) -> Optional[object]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def load_profiles(pdir: Optional[str] = None, qpath: Optional[str] = None) -> List[dict]:
    """Load research profiles from data/research_profiles/*.json AND the
    research_queue.json batch file. Dedups by symbol, keeping the newest
    generated_at. Sorted by ts_score desc. Returns [] when nothing is on disk."""
    pdir = pdir or profile_dir()
    qpath = qpath or queue_path()
    by_symbol: Dict[str, dict] = {}

    def _consider(p: object) -> None:
        if not isinstance(p, dict):
            return
        sym = str(p.get("symbol", "")).upper().strip()
        if not sym:
            return
        prev = by_symbol.get(sym)
        if prev is None or str(p.get("generated_at", "")) >= str(prev.get("generated_at", "")):
            by_symbol[sym] = p

    try:
        for fp in sorted(glob.glob(os.path.join(pdir, "*.json"))):
            _consider(_read_json(fp))
    except Exception:
        pass

    q = _read_json(qpath)
    if isinstance(q, dict):
        for p in (q.get("profiles") or []):
            _consider(p)

    profiles = list(by_symbol.values())
    profiles.sort(key=lambda p: (int(p.get("ts_score", 0) or 0), str(p.get("symbol", ""))), reverse=True)
    return profiles


def summarize_profiles(profiles: List[dict], signoffs: Optional[dict] = None) -> dict:
    signoffs = signoffs or {}
    n = len(profiles)
    ready = sum(1 for p in profiles if p.get("ready_for_conviction_v2"))
    needs = sum(1 for p in profiles if p.get("needs_human_review"))
    signed = sum(1 for p in profiles
                 if (signoffs.get(str(p.get("symbol", "")).upper(), {}) or {}).get("decision") in ("approved", "rejected"))
    avg = round(sum(int(p.get("ts_score", 0) or 0) for p in profiles) / n, 1) if n else 0.0
    ai = sum(1 for p in profiles if p.get("ai_used"))
    return {"total": n, "ready": ready, "needs_review": needs,
            "signed_off": signed, "avg_ts_score": avg, "ai_used": ai}


def filter_profiles(profiles: List[dict], mode: str) -> List[dict]:
    if mode == "Needs sign-off":
        return [p for p in profiles if p.get("needs_human_review")]
    if mode == "Ready for Conviction V2":
        return [p for p in profiles if p.get("ready_for_conviction_v2")]
    if mode == "High conviction (TS≥60)":
        return [p for p in profiles if int(p.get("ts_score", 0) or 0) >= HUMAN_SIGNOFF_TS_SCORE]
    return list(profiles)


# ── human sign-off sidecar (pure, no Streamlit) ──────────────────────────────

def load_signoffs(path: Optional[str] = None) -> dict:
    d = _read_json(path or signoff_path())
    return d if isinstance(d, dict) else {}


def save_signoff(symbol: str, decision: str, note: str = "", by: str = "human",
                 path: Optional[str] = None) -> dict:
    """Record a human sign-off decision (approved / rejected / pending) to the
    sidecar JSON. This is the ONLY thing the dashboard writes; it never touches
    the research profiles or any trading state."""
    path = path or signoff_path()
    data = load_signoffs(path)
    data[str(symbol).upper().strip()] = {
        "decision": decision,
        "note": note,
        "by": by,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except Exception:
        pass
    return data


# ── demo data (clearly labelled — NOT live) ──────────────────────────────────

def sample_profiles() -> List[dict]:
    """Three clearly-labelled EXAMPLE profiles so the dashboard can be demoed
    offline (no NIM / no network). Provenance is stamped 'SAMPLE (not live)'."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _ans(qid, answer, ev, src, conf):
        return {"question_id": qid, "question": TS_LABELS.get(qid, qid),
                "answer": answer, "evidence": ev, "source": src, "confidence": conf}

    demo = [
        ("DIXON", "Dixon Technologies (SAMPLE)", [
            _ans("new_growth_engine", "YES", "New mobile EMS division scaling on PLI orders",
                 "news_client (gnews)", "medium"),
            _ans("expansion", "YES", "Won a large order for a new manufacturing plant",
                 "news_client (gnews)", "medium"),
            _ans("structurally_larger_opportunity", "UNKNOWN", "", "", "low"),
            _ans("durable_vs_cyclical", "UNKNOWN", "", "", "low"),
            _ans("path_to_larger_earnings", "YES", "Margin expansion trend cited across quarters",
                 "news_client (gnews)", "low"),
        ]),
        ("CDSL", "Central Depository Services (SAMPLE)", [
            _ans("new_growth_engine", "UNKNOWN", "", "", "low"),
            _ans("expansion", "UNKNOWN", "", "", "low"),
            _ans("structurally_larger_opportunity", "UNKNOWN", "", "", "low"),
            _ans("durable_vs_cyclical", "NO", "EPS growth (TTM): -19.9%",
                 "fetch.get_fundamentals (yfinance)", "medium"),
            _ans("path_to_larger_earnings", "UNKNOWN", "", "", "low"),
        ]),
        ("IRFC", "Indian Railway Finance Corp (SAMPLE)", [
            _ans(q, "UNKNOWN", "", "", "low") for q in TS_LABELS
        ]),
    ]

    out: List[dict] = []
    for sym, company, answers in demo:
        unknown = sum(1 for a in answers if a["answer"] == "UNKNOWN")
        ts_score = sum({"YES": 20, "UNKNOWN": 10, "NO": 0}.get(a["answer"], 0) for a in answers)
        out.append({
            "symbol": sym, "company": company, "ts_answers": answers,
            "ts_score": ts_score, "ready_for_conviction_v2": unknown < 3,
            "unknown_count": unknown,
            "needs_human_review": unknown >= 3 or ts_score >= HUMAN_SIGNOFF_TS_SCORE,
            "ai_used": True, "coverage": {"financials": True, "news": True, "sector": True},
            "provenance": {"note": "SAMPLE (not live) — demo data for the dashboard"},
            "evidence": [], "generated_at": now, "_sample": True,
        })
    return out


def write_sample_profiles(pdir: Optional[str] = None) -> int:
    pdir = pdir or profile_dir()
    os.makedirs(pdir, exist_ok=True)
    n = 0
    for p in sample_profiles():
        try:
            with open(os.path.join(pdir, "%s.json" % p["symbol"]), "w", encoding="utf-8") as fh:
                json.dump(p, fh, indent=2)
            n += 1
        except Exception:
            pass
    return n


# ── rendering (Streamlit) ────────────────────────────────────────────────────

def _score_color(ts_score: int) -> str:
    if ts_score >= HUMAN_SIGNOFF_TS_SCORE:
        return "#22c55e"   # green — high conviction
    if ts_score >= 40:
        return "#eab308"   # amber
    return "#94a3b8"       # grey — thin


def _render_profile_card(st, p: dict, signoffs: dict) -> None:
    sym = str(p.get("symbol", "?")).upper()
    company = p.get("company") or "(company name not fetched)"
    ts_score = int(p.get("ts_score", 0) or 0)
    ts_answers = p.get("ts_answers", []) or []
    ts_validated_yes = int(p.get("ts_validated_yes",
                                 sum(1 for a in ts_answers
                                     if str(a.get("answer", "")).upper() == "YES")) or 0)
    total_q = len(ts_answers) or 5
    ready = bool(p.get("ready_for_conviction_v2"))
    needs = bool(p.get("needs_human_review"))
    unknown = p.get("unknown_count", "?")
    ai_used = bool(p.get("ai_used"))
    sample = bool(p.get("_sample"))

    decision = (signoffs.get(sym, {}) or {}).get("decision", "pending")
    dec_icon = {"approved": "🟢 approved", "rejected": "🔴 rejected"}.get(decision, "🟡 pending")

    # Honest headline: evidence-validated YES out of 5 — NOT the raw /100.
    title = "%s · %s  —  %d/%d validated YES  ·  %s" % (sym, company, ts_validated_yes, total_q, dec_icon)
    with st.expander(title, expanded=False):
        if sample:
            st.caption("⚠️ SAMPLE profile (demo data — not a live research run)")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Validated YES", "%d/%d" % (ts_validated_yes, total_q),
                  help="Evidence-validated YES answers. A truthful 2/5 beats a fabricated 5/5.")
        c2.metric("TS score (V2 input)", "%d/100" % ts_score,
                  help="Conviction-V2 component: YES=20, UNKNOWN=10, NO=0 — from VALIDATED answers.")
        c3.metric("Unknowns", unknown)
        c4.metric("AI used", "yes" if ai_used else "no")

        if ts_score >= HUMAN_SIGNOFF_TS_SCORE:
            st.warning("High-conviction (TS ≥ %d): human sign-off REQUIRED before Conviction V2 consumes this."
                       % HUMAN_SIGNOFF_TS_SCORE)
        elif needs:
            st.info("Flagged for human review (thin evidence or no core data).")

        st.markdown("**Transformation-Story checklist**")
        _QUAL_ICON = {"DIRECT": "🟢 DIRECT", "SUPPORTING": "🟡 SUPPORTING",
                      "WEAK": "🟠 WEAK", "INSUFFICIENT": "⚪ INSUFFICIENT"}
        for a in p.get("ts_answers", []):
            qid = a.get("question_id", "?")
            ans = str(a.get("answer", "UNKNOWN")).upper()
            icon = ANSWER_ICON.get(ans, "?")
            conf = a.get("confidence", "low")
            qual = str(a.get("evidence_quality", "") or "").upper()
            qual_badge = _QUAL_ICON.get(qual, qual or "—")
            ev = (a.get("evidence") or "").strip() or "_(no supporting evidence)_"
            src = (a.get("source") or "").strip() or "—"
            page = (a.get("source_page") or a.get("page") or "").strip()
            pub = (a.get("publication_date") or "").strip()
            reason = (a.get("reasoning") or "").strip()
            st.markdown("%s **%s** &nbsp; `%s` · evidence: %s · conf: %s"
                        % (icon, TS_LABELS.get(qid, qid), ans, qual_badge, conf))
            meta = "evidence: %s<br/>source: <code>%s</code>" % (ev, src)
            if page:
                meta += " · page: <code>%s</code>" % page
            if pub:
                meta += " · published: <code>%s</code>" % pub
            if reason:
                meta += "<br/><i>why: %s</i>" % reason
            st.markdown("<div style='margin:-6px 0 8px 26px;color:#94a3b8;font-size:0.9em'>"
                        "%s</div>" % meta, unsafe_allow_html=True)

        cov = p.get("coverage", {}) or {}
        if cov:
            st.caption("coverage (source available): "
                       + ", ".join("%s=%s" % (k, "✓" if v else "✗") for k, v in cov.items()))
        # Honest usage line: sources that actually back a validated YES (not merely available).
        used = []
        for a in (p.get("ts_answers", []) or []):
            if str(a.get("answer", "")).upper() == "YES":
                s = (a.get("source") or "").strip()
                if s and s not in used:
                    used.append(s)
        if used:
            st.caption("cited by a validated YES: " + "; ".join(used[:4]))
        else:
            st.caption("cited by a validated YES: none — all checks are UNKNOWN/NO (research-only).")

        # ── human sign-off control ────────────────────────────────────────────
        st.markdown("**Human sign-off**")
        with st.form(key="signoff_%s" % sym, clear_on_submit=False):
            existing_note = (signoffs.get(sym, {}) or {}).get("note", "")
            choice = st.radio("Decision", ["pending", "approved", "rejected"],
                              index=["pending", "approved", "rejected"].index(decision)
                              if decision in ("pending", "approved", "rejected") else 0,
                              horizontal=True, key="dec_%s" % sym)
            note = st.text_input("Reviewer note (optional)", value=existing_note, key="note_%s" % sym)
            submitted = st.form_submit_button("Save sign-off")
        if submitted:
            save_signoff(sym, choice, note=note)
            st.success("Saved sign-off for %s: %s" % (sym, choice))
            _safe_rerun(st)


def _safe_rerun(st) -> None:
    try:
        st.rerun()
    except Exception:
        try:
            st.experimental_rerun()
        except Exception:
            pass


def render_research_agent_tab() -> None:
    import streamlit as st

    st.subheader("🧪 Multibagger Research Agent")
    st.caption("LangGraph agent → TS-checklist evidence for Conviction V2. "
               "Research only — **not** a buy recommendation. The AI never computes the trading score.")

    profiles = load_profiles()
    signoffs = load_signoffs()

    # ── controls: run live research / load sample data ────────────────────────
    with st.expander("⚙️  Run research / load demo data", expanded=not profiles):
        col_run, col_sample = st.columns([2, 1])
        with col_run:
            default_syms = "DIXON, POLYCAB, CDSL"
            syms_raw = st.text_input("Symbols to research (comma-separated)", value=default_syms,
                                     key="research_symbols")
            if st.button("▶ Run live research", key="run_live_research"):
                syms = [s.strip().upper() for s in syms_raw.replace("\n", ",").split(",") if s.strip()]
                if not syms:
                    st.warning("Enter at least one symbol.")
                else:
                    with st.spinner("Researching %d symbol(s) — needs NIM (VPN off) + network…" % len(syms)):
                        try:
                            import multibagger_research_agent as agent
                            agent.research_batch(syms, use_cache=False)
                            st.success("Done — researched %d symbol(s)." % len(syms))
                            _safe_rerun(st)
                        except Exception as exc:
                            st.error("Research run failed: %s" % exc)
        with col_sample:
            st.write("")
            st.write("")
            if st.button("＋ Load 3 SAMPLE profiles", key="load_samples"):
                n = write_sample_profiles()
                st.success("Wrote %d sample profiles." % n)
                _safe_rerun(st)

    if not profiles:
        st.info("No research profiles yet. Run a batch above, or from a terminal:\n\n"
                "`python multibagger_research_agent.py DIXON POLYCAB CDSL --no-cache`")
        return

    # ── summary metrics ───────────────────────────────────────────────────────
    s = summarize_profiles(profiles, signoffs)
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Candidates", s["total"])
    m2.metric("Ready for V2", s["ready"])
    m3.metric("Need sign-off", s["needs_review"])
    m4.metric("Signed off", s["signed_off"])
    m5.metric("Avg TS score", s["avg_ts_score"])

    # ── filter + table ────────────────────────────────────────────────────────
    mode = st.selectbox("Show", ["All", "Needs sign-off", "Ready for Conviction V2",
                                 "High conviction (TS≥60)"], key="research_filter")
    view = filter_profiles(profiles, mode)

    rows = []
    for p in view:
        sym = str(p.get("symbol", "")).upper()
        dec = (signoffs.get(sym, {}) or {}).get("decision", "pending")
        rows.append({
            "Symbol": sym,
            "Company": (p.get("company") or "")[:36],
            "TS": int(p.get("ts_score", 0) or 0),
            "Ready": "✓" if p.get("ready_for_conviction_v2") else "",
            "Review": "✓" if p.get("needs_human_review") else "",
            "Unknowns": p.get("unknown_count", ""),
            "AI": "✓" if p.get("ai_used") else "",
            "Sign-off": dec,
        })
    if rows:
        st.dataframe(rows, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("### Candidate detail + sign-off")
    for p in view:
        _render_profile_card(st, p, signoffs)


# Standalone:  streamlit run tab_research_agent.py
if __name__ == "__main__":
    render_research_agent_tab()
