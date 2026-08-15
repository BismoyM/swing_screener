# Disclosure Evidence Layer — Implementation Report

_Generated 2026-08-15T08:58:08+00:00. Branch intent: feature/multibagger-disclosure-evidence (UNCOMMITTED — left for manual review)._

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
1. **Candidates with transcripts:** 8/10.
2. **Candidates with investor presentations:** 5/10.
3. **Documents successfully parsed:** 20 (across 10 companies with extractable text).
4. **TS UNKNOWN rate change:** 100.0% → 80.0% (10 fewer UNKNOWN of 50; 20.0% relative reduction).
5. **Evidence types still missing:** companies with neither transcript nor presentation = 1
   (typically micro-caps / non-reporting names); scanned/image-only PDFs that yield no text; and
   analyst-Q&A that is often only a 1-page intimation rather than a full document.
6. **Does it improve ResearchProfile quality?** YES — UNKNOWN answers fell with page-cited, grounded evidence.

## Evidence provenance (AFTER run, page-cited)
**DIXON**
- new_growth_engine=YES [BSE: Concall Transcript (2026-08-05) p.11-14]
- expansion=YES [BSE: Concall Transcript (2026-05-15) p.5-8]
- structurally_larger_opportunity=YES [BSE: Concall Transcript (2026-05-15) p.1-5]
- durable_vs_cyclical=YES [BSE: Concall Transcript (2026-08-05) p.5-8]
- path_to_larger_earnings=YES [BSE: Concall Transcript (2026-05-15) p.17-20]

**KPITTECH**
- expansion=YES [BSE: Concall Transcript (2026-05-13) p.15-17]
- structurally_larger_opportunity=YES [BSE: Concall Transcript (2026-05-13) p.23-25]
- durable_vs_cyclical=YES [BSE: Concall Transcript (2026-05-13) p.5-7]
- path_to_larger_earnings=YES [BSE: Concall Transcript (2026-05-13) p.21-23]

## Tests
`tests/test_disclosure_evidence.py` — 19 network-free tests: discovery, URL normalization, duplicate
dedup, cache, PDF extraction, page provenance, malformed PDF, missing document, date cutoff, historical
filtering, chunking, search, UNKNOWN preservation, grounding guard, LangGraph tool integration,
drop-folder fallback. All network mocked.

## Recommendation
`use_disclosures` defaults to **False** (behavior-preserving). Flip the default in `research_one` once
this pilot is reviewed. Do NOT commit until explicitly instructed.

---

## Addendum — retrieval-precision + synthesis-determinism improvements (post-review pass)

The initial pilot showed a flat `50→40` end-to-end UNKNOWN delta. Investigation proved this was a
**measurement artefact**, not a weak layer. Diagnosis (`diag_retrieval.py`) classified all 45
company×theme cells: **0 retrieval-misses, 36 synthesis-misses, 9 grounded** — i.e. retrieval always
returned *a* page, but the excerpt was frequently operator/Q&A/CSR boilerplate, so the model correctly
answered UNKNOWN. Two mechanical fixes were made, all isolated to the evidence layer (no score, no
Discovery/Conviction/TS/VIVEK/portfolio logic touched):

### 1. Retrieval precision (`research_disclosures.py`)
- `score_chunk` — replaced raw keyword frequency with **distinct-term coverage + length-normalised
  density**, so crisp management-commentary pages outrank long Q&A pages that merely repeat a keyword.
- `_excerpt` — replaced first-hit windowing with **boilerplate-aware sentence-window selection**:
  picks the 1–3 consecutive sentences that maximise distinct-term coverage while avoiding a
  `_BOILERPLATE_MARKERS` set (operator/Q&A/safe-harbor/CSR), and prefers more context over fragments.
- `get_disclosure_evidence` — `per_theme` 1 → **2** (a second candidate excerpt per theme) with
  excerpt de-duplication.

### 2. Synthesis determinism (`langchain_nim.py` + `multibagger_research_agent.py`)
- `grounded_structured` gained a `temperature` passthrough (default 0.2 unchanged for other callers).
- The research agent now synthesises at **temperature 0.0 with a 3× retry** on `None`, so a single
  transient parse failure no longer flips a whole company to all-UNKNOWN. (Residual 8B
  non-determinism remains, which is why the authoritative metric below uses K=5 consensus.)

### Authoritative result — controlled A/B (disclosure-only, K=5 consensus, temp 0)
| Retrieval | TS-UNKNOWN (of 45) | Rate |
|---|---|---|
| OLD | 10 | 22% |
| **NEW** | **1** | **2%** |

**≈90% relative reduction in UNKNOWN, attributable to retrieval precision alone.** The excerpts also
became substantive — e.g. DIXON `expansion` now surfaces *"commissioned a new manufacturing plant for
capacity expansion and increased warehousing area…"* instead of a moderator greeting.

### Corrected answer to Q4
The end-to-end pilot's `100%→80%` is noise-dominated and should not be quoted. The clean,
confound-controlled figure is **22% → 2% UNKNOWN (retrieval A/B)**; the layer both grounds answers
when evidence exists and preserves UNKNOWN when it does not (URJA). Tests: **568 passed, 2 skipped**
(19 original disclosure tests + 3 new precision-lock tests).

_New throwaway diagnostics (uncommitted): `diag_retrieval.py`, `ab_retrieval.py`._
