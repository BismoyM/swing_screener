"""Read-only diagnostic: is the disclosure pipeline finding the right pages for
TS1-TS5? Runs OFFLINE against the warm pilot cache (no NIM). For each company it
reproduces exactly what the agent saw (rd.get_disclosure_evidence defaults), then
cross-references the pilot's actual TS answers to classify every (company, theme):

  GROUNDED      excerpt retrieved  AND  agent answered YES/NO
  SYNTHESIS-MISS excerpt retrieved  BUT agent answered UNKNOWN  (LLM didn't bite)
  RETRIEVAL-MISS no excerpt          AND agent answered UNKNOWN  (keyword/page miss)

This isolates where the leak is without changing any code.
"""
from __future__ import annotations
import json
import research_disclosures as rd

STUCK = ["INFY", "DIXON", "PERSISTENT", "NETWEB", "KPITTECH"]
CONTROL = ["TCS", "RELIANCE", "POLYCAB", "LATENTVIEW"]
THEMES = list(rd.TS_THEME_QUERIES.keys())

pilot = {r["symbol"]: r for r in json.load(open("pilot_results.json"))["results"]}
tally = {"GROUNDED": 0, "SYNTHESIS-MISS": 0, "RETRIEVAL-MISS": 0}


def diagnose(sym):
    print("\n=== %s ===" % sym)
    bundle = rd.get_disclosure_evidence(sym)  # offline (use_cache=True default)
    data = bundle.get("data") or {}
    used = data.get("documents", [])
    print("  discovered=%s  used(top2)=%d  chunks=%s" % (
        data.get("discovered"), len(used), data.get("n_chunks")))
    for d in used:
        print("    - %s | %s | %s" % (d.get("document_type"), d.get("publication_date"), (d.get("title") or "")[:56]))
    has_transcript_used = any(d.get("document_type") == rd.CONCALL_TRANSCRIPT for d in used)
    if not has_transcript_used:
        print("    ! no CONCALL_TRANSCRIPT among the 2 read docs")

    ev_by_theme = {}
    for ev in data.get("evidence", []):
        ev_by_theme.setdefault(ev["theme"], ev)  # per_theme=1 -> at most one

    ts_after = (pilot.get(sym) or {}).get("ts_after", {})
    for th in THEMES:
        ev = ev_by_theme.get(th)
        ans = ts_after.get(th, "n/a")
        if ev:
            page = ev.get("page")
            snip = " ".join((ev.get("excerpt") or "").split())[:150]
            cls = "GROUNDED" if ans in ("YES", "NO") else "SYNTHESIS-MISS"
            print("    [%s] p.%s ans=%s  <%s>" % (th, page, ans, cls))
            print("        \"%s\"" % snip)
        else:
            cls = "RETRIEVAL-MISS" if ans not in ("YES", "NO") else "GROUNDED"
            print("    [%s] (no excerpt) ans=%s  <%s>" % (th, ans, cls))
        tally[cls] = tally.get(cls, 0) + 1


def main():
    print("STUCK companies (5->5 UNKNOWN in pilot):")
    for s in STUCK:
        diagnose(s)
    print("\n\nCONTROL companies (some grounded answers in pilot):")
    for s in CONTROL:
        diagnose(s)
    print("\n\n=== CLASSIFICATION TALLY (all companies x 5 themes) ===")
    for k, v in tally.items():
        print("  %-16s %d" % (k, v))


if __name__ == "__main__":
    main()
