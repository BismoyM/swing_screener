# Disclosure Coverage Report

_Generated 2026-08-15T08:58:08+00:00 — 10-company pilot (LIVE BSE + NIM). Point-in-time: latest documents (current research)._

## Headline coverage
| Metric | Value |
|---|---|
| Companies scanned | 10 |
| With concall transcript | 8 |
| With investor presentation | 5 |
| With either | 9 |
| With neither | 1 |
| Extraction success | 10/10 |
| Total documents discovered | 140 |
| Avg documents / company | 14.0 |

## TS UNKNOWN rate — before vs after
| | UNKNOWN answers | Rate (of 50) |
|---|---|---|
| Before (no disclosures) | 50 | 100.0% |
| After (with disclosures) | 40 | 80.0% |
| **Absolute drop** | **10** | **20.0% relative** |

## Per-company detail
| Symbol | Bucket | Docs | Transcript | Presentation | Extracted | UNKNOWN before→after |
|---|---|---|---|---|---|---|
| RELIANCE | large | 16 | — | ✅ | ✅ | 5→5 |
| TCS | large | 7 | ✅ | — | ✅ | 5→5 |
| INFY | large | 2 | ✅ | — | ✅ | 5→5 |
| DIXON | mid | 24 | ✅ | — | ✅ | 5→0 |
| POLYCAB | mid | 24 | ✅ | — | ✅ | 5→5 |
| PERSISTENT | mid | 21 | ✅ | ✅ | ✅ | 5→5 |
| NETWEB | small | 16 | ✅ | ✅ | ✅ | 5→5 |
| KPITTECH | small | 18 | ✅ | ✅ | ✅ | 5→0 |
| LATENTVIEW | small | 10 | ✅ | ✅ | ✅ | 5→5 |
| URJA | poor-coverage | 2 | — | — | ✅ | 5→5 |

## Notes
- Coverage measured empirically on the BSE announcements feed (no assumed percentages).
- "Extracted" = at least one document downloaded and text-extracted (page provenance retained).
- Poor-coverage candidate (URJA) is included deliberately to confirm the layer degrades to UNKNOWN gracefully (no fabrication).

---

## ⚠️ Addendum — the pilot's single-run before/after is NOISE-dominated (read this)

The `50 → 40` figure above is **not** a reliable measure of the retrieval layer, because
the end-to-end pilot conflates three sources of variance:
1. **8B synthesis non-determinism** — with *identical* evidence the NIM 8B model returns
   bimodal answer vectors (observed: 7/8 runs all-YES, 1/8 all-UNKNOWN) even at temperature 0.
2. **Intermittent parse failures** — `grounded_structured` occasionally returns `None`, which
   flips a whole company to all-UNKNOWN.
3. **Network-evidence variance** — `research_one` re-gathers news/price each run, so the facts
   themselves change between the "before" and "after" passes.

### Authoritative measurement — controlled A/B (confounds removed)
To measure the retrieval change cleanly we hold everything else fixed: **disclosure-only
evidence** (no network), **majority-vote consensus over K=5 synthesis runs** (averages out model
noise), **temperature 0 + retry**. The only variable is the retrieval method.

| Retrieval method | TS-UNKNOWN (of 45) | Rate |
|---|---|---|
| OLD (raw keyword-frequency, top-1/theme, first-hit excerpt) | 10 | 22% |
| **NEW (distinct-coverage+density, top-2/theme, boilerplate-aware sentence windows)** | **1** | **2%** |
| **Improvement** | **9 fewer** | **≈90% relative** |

Per company: TCS 3→0, LATENTVIEW 4→0, KPITTECH 2→0, DIXON 1→0; RELIANCE/INFY/PERSISTENT/NETWEB
already 0; POLYCAB 0→1 (one borderline theme, consensus noise). URJA (no docs) stays 5/5 in both
arms — the safety property holds. _Reproduce with `ab_retrieval.py`._
