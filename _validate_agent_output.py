"""
Run the LangGraph research agent on 6 real NSE candidates and print a
human-reviewable TS checklist per stock.

Run:  python3 _validate_agent_output.py
"""

import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from multibagger_research_agent import research_one, _TS_IDS, _TS_MAP
import research_tools

# ── candidates (diverse: large-cap, sector-theme, turnaround, financials) ──
CANDIDATES = [
    "DIXON",       # electronics mfg scale-up — expect revenue / earnings signal
    "POLYCAB",     # cable / power infra — mixed financial + sector theme
    "IRFC",        # NBFC / govt capex — low financial data, sector theme only
    "TATAPOWER",   # renewable energy pivot — transformation story
    "CDSL",        # financial infra monopoly — high ROE / low growth
    "RAJESHEXPO",  # smaller cap, gold/silver jewellery — stress-test data gaps
]

# Limit categories so the run is fast on local hardware. Enough to test the TS
# questions: financials (core) + sector (theme) + price (market context).
CATEGORIES = [
    research_tools.CAT_FINANCIALS,
    research_tools.CAT_SECTOR,
    research_tools.CAT_NEWS,
]

SEP = "─" * 70

TS_LABEL = {
    "new_growth_engine":                "TS1: New growth engine?",
    "expansion":                        "TS2: Capacity / order / customer expansion?",
    "structurally_larger_opportunity":  "TS3: Structurally larger opportunity?",
    "durable_vs_cyclical":             "TS4: Durable (not merely cyclical)?",
    "path_to_larger_earnings":          "TS5: Credible path to larger earnings?",
}

ANSWER_ICON = {"YES": "✅", "NO": "❌", "UNKNOWN": "⚪"}

def fmt_profile(p: dict) -> str:
    lines = []
    lines.append(SEP)
    sym = p.get("symbol", "?")
    company = p.get("company", "") or "(company name not fetched)"
    ai_used = "AI (NIM)" if p.get("ai_used") else "rules only (NIM unavailable)"
    lines.append(f"  {sym}  —  {company}  [{ai_used}]")
    lines.append(SEP)

    ts_answers = p.get("ts_answers", [])
    for a in ts_answers:
        qid = a.get("question_id", "?")
        ans = a.get("answer", "UNKNOWN").upper()
        icon = ANSWER_ICON.get(ans, "?")
        lbl = TS_LABEL.get(qid, qid)
        conf = a.get("confidence", "low")
        ev = a.get("evidence", "").strip()
        src = a.get("source", "").strip()
        lines.append(f"  {icon} {lbl}")
        lines.append(f"     Answer     : {ans}  (confidence: {conf})")
        lines.append(f"     Evidence   : {ev or '(none)'}")
        lines.append(f"     Source     : {src or '(none)'}")

    lines.append("")
    ts_score = p.get("ts_score", 0)
    ready    = p.get("ready_for_conviction_v2", False)
    unknown  = p.get("unknown_count", "?")
    review   = p.get("needs_human_review", True)
    lines.append(f"  ts_score              : {ts_score} / 100")
    lines.append(f"  unknown_count         : {unknown}")
    lines.append(f"  ready_for_conviction  : {ready}")
    lines.append(f"  needs_human_review    : {review}")

    # Data coverage
    coverage = p.get("coverage", {})
    cov_str = ", ".join(f"{k}={'✓' if v else '✗'}" for k, v in coverage.items())
    lines.append(f"  coverage              : {cov_str}")

    # Evidence count breakdown
    evidence = p.get("evidence", [])
    fact_types = {}
    for e in evidence:
        ft = e.get("fact_type", "?")
        fact_types[ft] = fact_types.get(ft, 0) + 1
    lines.append(f"  evidence items        : {len(evidence)} total  {fact_types}")

    return "\n".join(lines)


if __name__ == "__main__":
    import nvidia_nim
    import langchain_nim
    # NIM structured calls (with PydanticOutputParser format instructions) are
    # slower than plain text calls. Increase the timeout so we don't time-out
    # during the grounded_structured step inside node_synthesize.
    nvidia_nim.DEFAULT_TIMEOUT = 90.0
    print(f"NIM available: {langchain_nim.available(force=True)}")
    print(f"Using timeout: {nvidia_nim.DEFAULT_TIMEOUT}s")
    print(f"Running on: {CANDIDATES}\n")

    results = []
    for sym in CANDIDATES:
        print(f"  → researching {sym} ...", flush=True)
        try:
            profile = research_one(
                sym,
                categories=CATEGORIES,
                max_iterations=4,
                use_cache=False,
                persist=False,   # don't write to disk during validation
            )
            results.append(profile)
            print(fmt_profile(profile))
            print()
        except Exception as exc:
            print(f"  ERROR on {sym}: {exc}")

    # Summary table
    print("\n" + "═" * 70)
    print("  SUMMARY")
    print("═" * 70)
    print(f"  {'Symbol':<14} {'ts_score':>8}  {'ready?':<8}  {'unknowns':>8}  {'AI?':>5}")
    print("  " + "─" * 46)
    for p in results:
        sym    = p.get("symbol", "?")
        score  = p.get("ts_score", 0)
        ready  = "YES" if p.get("ready_for_conviction_v2") else "NO"
        unk    = p.get("unknown_count", "?")
        ai     = "yes" if p.get("ai_used") else "no"
        print(f"  {sym:<14} {score:>8}  {ready:<8}  {unk:>8}  {ai:>5}")
    print("═" * 70)
