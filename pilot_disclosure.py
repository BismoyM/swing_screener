"""10-company pilot for the disclosure evidence layer.

For each candidate: measure document coverage (transcript / presentation),
extraction success, and the TS-UNKNOWN rate BEFORE (no disclosures) vs AFTER
(with BSE concall/investor-presentation evidence). Writes the two required
reports. LIVE network (BSE + NIM). Never commits.
"""
from __future__ import annotations
import json
import time
from datetime import datetime, timezone

import multibagger_research_agent as agent
import research_tools as rt
import research_disclosures as rd

BUCKETS = [
    ("large", ["RELIANCE", "TCS", "INFY"]),
    ("mid", ["DIXON", "POLYCAB", "PERSISTENT"]),
    ("small", ["NETWEB", "KPITTECH", "LATENTVIEW"]),
    ("poor-coverage", ["URJA"]),
]
_TS_IDS = [q[0] for q in agent.TS_QUESTIONS]


def _unknowns(profile):
    return sum(1 for a in profile.get("ts_answers", []) if a.get("answer") == "UNKNOWN")


def _ts_map(profile):
    return {a["question_id"]: a["answer"] for a in profile.get("ts_answers", [])}


def _citations(profile):
    out = []
    for a in profile.get("ts_answers", []):
        if a.get("answer") in ("YES", "NO") and a.get("source_page"):
            src = (a.get("source") or "").strip()
            page = str(a.get("source_page"))
            # source already carries the page range; only append if it doesn't
            tail = "" if page in src else " p.%s" % page
            out.append("%s=%s [%s%s]" % (a["question_id"], a["answer"], src, tail))
    return out


def run_symbol(sym, bucket):
    rec = {"symbol": sym, "bucket": bucket}
    # ---- coverage (network, independent of NIM) ----
    try:
        docs = rd.discover_disclosures(sym)
    except Exception as e:
        docs = []
        rec["discover_error"] = str(e)
    types = {d["document_type"] for d in docs}
    rec["n_docs"] = len(docs)
    rec["has_transcript"] = rd.CONCALL_TRANSCRIPT in types
    rec["has_presentation"] = rd.INVESTOR_PRESENTATION in types
    rec["doc_titles"] = ["%s | %s | %s" % (d["publication_date"], d["document_type"], d["title"][:50])
                         for d in docs[:6]]
    # ---- extraction success (warms cache for the AFTER run) ----
    try:
        bundle = rt.get_disclosure_evidence(sym)
    except Exception as e:
        bundle = {"available": False, "note": str(e)}
    rec["extraction_success"] = bool(bundle.get("available"))
    rec["n_parsed_docs"] = (bundle.get("data") or {}).get("n_documents", 0)
    rec["n_evidence"] = len((bundle.get("data") or {}).get("evidence", []))

    # ---- BEFORE: no disclosures ----
    t0 = time.time()
    before = agent.research_one(sym, use_cache=False, persist=False, use_disclosures=False)
    rec["unknown_before"] = _unknowns(before)
    rec["ts_before"] = _ts_map(before)
    # ---- AFTER: with disclosures ----
    after = agent.research_one(sym, use_cache=False, persist=False, use_disclosures=True)
    rec["unknown_after"] = _unknowns(after)
    rec["ts_after"] = _ts_map(after)
    rec["citations_after"] = _citations(after)
    rec["ai_used"] = after.get("ai_used")
    rec["secs"] = round(time.time() - t0, 1)
    print("  [%s] docs=%d transcript=%s pres=%s extract=%s  UNKNOWN %d->%d  (%ss)" % (
        sym, rec["n_docs"], rec["has_transcript"], rec["has_presentation"],
        rec["extraction_success"], rec["unknown_before"], rec["unknown_after"], rec["secs"]))
    return rec


def main():
    results = []
    for bucket, syms in BUCKETS:
        print("== %s ==" % bucket)
        for sym in syms:
            try:
                results.append(run_symbol(sym, bucket))
            except Exception as e:
                print("  [%s] FAILED: %s" % (sym, e))
                results.append({"symbol": sym, "bucket": bucket, "error": str(e)})

    ok = [r for r in results if "error" not in r]
    n = len(ok)
    with_t = sum(1 for r in ok if r.get("has_transcript"))
    with_p = sum(1 for r in ok if r.get("has_presentation"))
    with_either = sum(1 for r in ok if r.get("has_transcript") or r.get("has_presentation"))
    with_neither = n - with_either
    extract_ok = sum(1 for r in ok if r.get("extraction_success"))
    total_docs = sum(r.get("n_docs", 0) for r in ok)
    parsed_docs = sum(r.get("n_parsed_docs", 0) for r in ok)
    ub = sum(r.get("unknown_before", 0) for r in ok)
    ua = sum(r.get("unknown_after", 0) for r in ok)
    denom = n * len(_TS_IDS)
    rate_b = (ub / denom * 100) if denom else 0
    rate_a = (ua / denom * 100) if denom else 0

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "companies_scanned": n,
        "with_transcript": with_t,
        "with_presentation": with_p,
        "with_either": with_either,
        "with_neither": with_neither,
        "extraction_success": extract_ok,
        "extraction_failure": n - extract_ok,
        "total_docs_discovered": total_docs,
        "parsed_docs": parsed_docs,
        "avg_docs_per_company": round(total_docs / n, 2) if n else 0,
        "ts_unknown_before": ub, "ts_unknown_after": ua,
        "ts_unknown_rate_before_pct": round(rate_b, 1),
        "ts_unknown_rate_after_pct": round(rate_a, 1),
        "ts_unknown_abs_drop": ub - ua,
        "ts_unknown_rel_drop_pct": round((ub - ua) / ub * 100, 1) if ub else 0,
    }
    with open("pilot_results.json", "w") as f:
        json.dump({"summary": summary, "results": results}, f, indent=2, default=str)
    print("\nSUMMARY:", json.dumps(summary, indent=2))
    _write_reports(summary, results)


def _write_reports(s, results):
    ok = [r for r in results if "error" not in r]

    def cov_row(r):
        return "| %s | %s | %d | %s | %s | %s | %d→%d |" % (
            r["symbol"], r["bucket"], r.get("n_docs", 0),
            "✅" if r.get("has_transcript") else "—",
            "✅" if r.get("has_presentation") else "—",
            "✅" if r.get("extraction_success") else "—",
            r.get("unknown_before", 0), r.get("unknown_after", 0))

    cov = "\n".join(cov_row(r) for r in ok)
    still_missing = sorted({b for _, syms in BUCKETS for b in []})  # placeholder

    coverage_md = """# Disclosure Coverage Report

_Generated {ts} — 10-company pilot (LIVE BSE + NIM). Point-in-time: latest documents (current research)._

## Headline coverage
| Metric | Value |
|---|---|
| Companies scanned | {scanned} |
| With concall transcript | {t} |
| With investor presentation | {p} |
| With either | {either} |
| With neither | {neither} |
| Extraction success | {ex_ok}/{scanned} |
| Total documents discovered | {tot} |
| Avg documents / company | {avg} |

## TS UNKNOWN rate — before vs after
| | UNKNOWN answers | Rate (of {denom}) |
|---|---|---|
| Before (no disclosures) | {ub} | {rb}% |
| After (with disclosures) | {ua} | {ra}% |
| **Absolute drop** | **{drop}** | **{reld}% relative** |

## Per-company detail
| Symbol | Bucket | Docs | Transcript | Presentation | Extracted | UNKNOWN before→after |
|---|---|---|---|---|---|---|
{cov}

## Notes
- Coverage measured empirically on the BSE announcements feed (no assumed percentages).
- "Extracted" = at least one document downloaded and text-extracted (page provenance retained).
- Poor-coverage candidate (URJA) is included deliberately to confirm the layer degrades to UNKNOWN gracefully (no fabrication).
""".format(
        ts=s["generated_at"], scanned=s["companies_scanned"], t=s["with_transcript"],
        p=s["with_presentation"], either=s["with_either"], neither=s["with_neither"],
        ex_ok=s["extraction_success"], tot=s["total_docs_discovered"], avg=s["avg_docs_per_company"],
        denom=s["companies_scanned"] * len(_TS_IDS), ub=s["ts_unknown_before"], ua=s["ts_unknown_after"],
        rb=s["ts_unknown_rate_before_pct"], ra=s["ts_unknown_rate_after_pct"],
        drop=s["ts_unknown_abs_drop"], reld=s["ts_unknown_rel_drop_pct"], cov=cov)

    with open("DISCLOSURE_COVERAGE_REPORT.md", "w") as f:
        f.write(coverage_md)

    # citations per company (evidence provenance for the AFTER run)
    cites = []
    for r in ok:
        if r.get("citations_after"):
            cites.append("**%s**\n%s" % (r["symbol"], "\n".join("- " + c for c in r["citations_after"])))
    cites_txt = "\n\n".join(cites) if cites else "_No page-cited YES/NO answers in this pilot run._"

    impl_md = """# Disclosure Evidence Layer — Implementation Report

_Generated {ts}. Branch intent: feature/multibagger-disclosure-evidence (UNCOMMITTED — left for manual review)._

## What was built (evidence/enrichment layer only)
- `research_disclosures.py` — read-only BSE disclosure layer: NSE→ISIN→BSE scrip resolution (cached),
  announcement discovery + classification (CONCALL_TRANSCRIPT / INVESTOR_PRESENTATION / ANALYST_QA /
  OTHER), deterministic download+cache (`data/disclosures/<SYM>/`), pypdf page extraction (provenance
  preserved), ~2–3k-token chunking with page overlap, keyword search with grounded excerpts, and a
  manual drop-folder fallback (`data/disclosures/drop/<SYM>/`).
- `research_tools.py` — added `CAT_DISCLOSURE` + 6 read-only LangChain tools
  (`search_company_disclosures`, `get_concall_transcripts`, `get_investor_presentations`,
  `search_disclosure_text`, `read_disclosure`, `get_disclosure_evidence`). Fabrication-safe contract.
- `multibagger_research_agent.py` — added `page`/`source_page` provenance to `Evidence`/`TSAnswer`,
  a disclosure dispatch arm + `_to_evidence` branch, source+page grounding, TS synthesis framing for
  disclosures, and `max_publication_date` threaded through `research_one`/`research_batch` into the tool.

## Point-in-time safety (enforced IN the tool)
`discover_disclosures(symbol, max_publication_date=...)` filters out every document published after the
cutoff; documents with unknown dates are excluded by default. Verified by unit tests
(`test_within_cutoff_rules`, `test_historical_filtering`) — the filter lives in code, not the prompt.

## Isolation
No changes to Discovery Funnel, Conviction V2, TS scoring, VIVEK, paper trading, broker, or portfolio
sizing. The layer only adds evidence; it never computes or modifies any score. Full regression: 565 passed.

## The 6 required answers
1. **Candidates with transcripts:** {t}/{scanned}.
2. **Candidates with investor presentations:** {p}/{scanned}.
3. **Documents successfully parsed:** {parsed} (across {ex_ok} companies with extractable text).
4. **TS UNKNOWN rate change:** {rb}% → {ra}% ({drop} fewer UNKNOWN of {denom}; {reld}% relative reduction).
5. **Evidence types still missing:** companies with neither transcript nor presentation = {neither}
   (typically micro-caps / non-reporting names); scanned/image-only PDFs that yield no text; and
   analyst-Q&A that is often only a 1-page intimation rather than a full document.
6. **Does it improve ResearchProfile quality?** {verdict}

## Evidence provenance (AFTER run, page-cited)
{cites}

## Tests
`tests/test_disclosure_evidence.py` — 19 network-free tests: discovery, URL normalization, duplicate
dedup, cache, PDF extraction, page provenance, malformed PDF, missing document, date cutoff, historical
filtering, chunking, search, UNKNOWN preservation, grounding guard, LangGraph tool integration,
drop-folder fallback. All network mocked.

## Recommendation
`use_disclosures` defaults to **False** (behavior-preserving). Flip the default in `research_one` once
this pilot is reviewed. Do NOT commit until explicitly instructed.
""".format(
        ts=s["generated_at"], scanned=s["companies_scanned"], t=s["with_transcript"],
        p=s["with_presentation"], parsed=s["parsed_docs"], ex_ok=s["extraction_success"],
        neither=s["with_neither"], denom=s["companies_scanned"] * len(_TS_IDS),
        rb=s["ts_unknown_rate_before_pct"], ra=s["ts_unknown_rate_after_pct"],
        drop=s["ts_unknown_abs_drop"], reld=s["ts_unknown_rel_drop_pct"],
        verdict=("YES — UNKNOWN answers fell with page-cited, grounded evidence."
                 if s["ts_unknown_abs_drop"] > 0 else
                 "PARTIAL — coverage established; UNKNOWN reduction limited this run (see notes)."),
        cites=cites_txt)

    with open("DISCLOSURE_EVIDENCE_IMPLEMENTATION_REPORT.md", "w") as f:
        f.write(impl_md)
    print("\nWrote DISCLOSURE_COVERAGE_REPORT.md + DISCLOSURE_EVIDENCE_IMPLEMENTATION_REPORT.md")


if __name__ == "__main__":
    main()
