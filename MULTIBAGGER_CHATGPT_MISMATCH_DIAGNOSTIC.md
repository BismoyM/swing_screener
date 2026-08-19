# Diagnostic — Why the ChatGPT multibagger names don't reach our Shortlist

**Date:** 2026-08-17 · **Branch:** `feature/multibagger-selection-fix` · **No code changed. No commit.**
**Method:** current live pipeline, traced per stock. Fundamentals via yfinance (the
Conviction V2 data source). **Angel One token is expired** → price/candle + Kronos
degraded (conviction scores are depressed system-wide); transformation/TS uses
yfinance fundamentals and is intact.

---

## TL;DR

The discrepancy is **almost entirely upstream, in the Discovery Funnel — not in the
new v2 selection logic.** 19 of 20 reference names never reach Conviction V2 or the
evidence gate. When we force them through Conviction V2, **12 would land in the
Shortlist and 7 on the Watchlist** — i.e. the evidence gate *agrees* with the external
research far more than the live output suggests.

Two independent causes, plus one real bug:

1. **6 names hard-rejected by the ₹75,000 Cr size cap** (SOLARINDS, WAAREEENER,
   HITACHIENERGY/POWERINDIA, CGPOWER, LAURUSLABS, DIXON) and **1 by the PE>200 cap**
   (E2E). → **Correct by design** (they are all LOW scale-asymmetry — the same point
   you made about large-caps).
2. **12 names pass every hard gate but are ranked below the top-150 "deep-enrich"
   cutoff** because the cheap discovery score rewards *small-cap + low-PE*, and these
   are *mid-cap + high-PE* growth names. The queue is also **stale (built 15 Aug)**.
   → **Discovery funnel miss** (too narrow for the multibagger objective).
3. **BUG (unrelated to discovery):** the cyclical-vs-structural gate is **not firing in
   production**, so purely-financial TS≥4 spikes (CHENNPETRO, GPPL, …) still enter the
   Shortlist. See §4.

---

## 1. The 3-stage path each stock must survive

```
Discovery Funnel (screener bulk → cheap score → top-150 deep-enrich → gates)
      │   gates: 200 ≤ mcap ≤ 75,000 ; PE ≤ 200 ; ≥1 financial signal ;
      │          cyclical filter ; pledging ≤ 25% ; promoter-drop ≥ -6%
      ▼
Conviction V2  (six pillars — FROZEN)   → multibagger_radar_score
      ▼
Evidence gate  → TS tier + scale_asymmetry + cyclicality → section_for()
      ▼
Portfolio Filter (only Shortlist-eligible names) → top 5–7
```

**Where the 20 die:** 19 die at **stage 1** (never scored). Only MANINDS survives stage 1
(and then lands on the Watchlist at TS 3). None of the 20 is removed by Conviction V2,
the evidence gate, or the Portfolio Filter — because none of them reaches those stages.

## 2. Discovery universe facts

- The screener universe has **3,247** companies. **All 20 reference names are present**
  (NSE symbols: DATAPATTNS, POWERINDIA=Hitachi Energy, APOLLO=Apollo Micro,
  VOLTAMP≈transformer/grid proxy for GE T&D which is not in the universe, etc.).
- The current `discovery_queue.json` was **built 2026-08-15** and contains **113** names
  (only the **top-150** by the cheap snapshot score were deep-enriched).
- Queue profile skew (this is the crux): market-cap **median ₹4,477 Cr**, p90 ₹15,100 Cr,
  **max ₹46,126 Cr**; PE **median 21.5**, 82/113 have PE ≤ 30. **Zero** queue names have
  the "premium growth" profile (>₹20k Cr **and** PE>60) that NETWEB / MTARTECH / SYRMA /
  DATAPATTNS / APOLLO all have. The cheap triage score structurally down-ranks them.

## 3. Per-stock trace + comparison table

`Would-be section` = the section the evidence gate assigns **if** the name is forced
through Conviction V2 today. `Portfolio result` = never evaluated (they don't reach it).

| Stock | ChatGPT thesis | Discovery | TS (evidence) | Conv V2* | Scale | Cyclicality | Would-be section | Portfolio | Final reason (bucket) |
|---|---|---|---|---|---|---|---|---|---|
| NETWEB | AI/HPC data-centre, rev+172% | NOT queued | 4 (sector-theme) | 48 | HIGH | STRUCTURAL | **Shortlist** | never reached | **C** — high-PE mid-cap below top-150 cutoff |
| MTARTECH | nuclear/defence, +80% guide | NOT queued | 6 (sector-theme) | 68 | HIGH | STRUCTURAL | **Shortlist** | never reached | **C** — high-PE mid-cap below cutoff |
| DATAPATTERNS | defence electronics OB | NOT queued | 3 (sector-theme) | 51 | MEDIUM | STRUCTURAL | Watchlist | never reached | **C** — high-PE mid-cap below cutoff |
| SOLARINDS | defence energetics PAT+93% | NOT queued | 2 (financial) | 52 | LOW | STRUCTURAL | Watchlist | never reached | **A** — SIZE gate >₹75k (₹1.81 L Cr) |
| SYRMA | high-value EMS/defence | NOT queued | 6 (sector-theme) | 66 | HIGH | STRUCTURAL | **Shortlist** | never reached | **C** — high-PE mid-cap below cutoff |
| CYIENTDLM | aero/defence OB record | NOT queued | 2 (financial) | 51 | HIGH | STRUCTURAL | Watchlist | never reached | **C** — below top-150 cutoff |
| WAAREEENER | solar cells/BESS OB 61.5k | NOT queued | 6 (sector-theme) | 58 | LOW | STRUCTURAL | Shortlist† | never reached | **A** — SIZE gate >₹75k (₹77.9k) |
| E2E | AI cloud GPU, rev+334% | NOT queued | 1 (financial) | 32 | HIGH | STRUCTURAL | Discovery | never reached | **A** — VALUATION gate PE 251 |
| APARINDS | conductors OB 10k | NOT queued | 3 (sector-theme) | 45 | LOW | STRUCTURAL | Watchlist | never reached | **C** — below cutoff |
| HITACHIENERGY | grid/HVDC/data-centre | NOT queued | 5 (sector-theme) | 69 | LOW | STRUCTURAL | Shortlist† | never reached | **A** — SIZE gate >₹75k (₹1.58 L Cr) |
| CGPOWER | power + semis OB 15.7k | NOT queued | 3 (sector-theme) | 42 | LOW | STRUCTURAL | Watchlist | never reached | **A** — SIZE gate >₹75k (₹1.42 L Cr) |
| ASTRAMICRO | defence radar/RF | NOT queued | 4 (sector-theme) | 50 | HIGH | STRUCTURAL | **Shortlist** | never reached | **C** — high-PE mid-cap below cutoff |
| APOLLOMICRO | defence electronics | NOT queued | 5 (sector-theme) | 58 | HIGH | STRUCTURAL | **Shortlist** | never reached | **C** — high-PE mid-cap below cutoff |
| VOLTAMP | transformers/grid capex | NOT queued | 2 (sector-theme) | 46 | HIGH | STRUCTURAL | Watchlist | never reached | **C** — below cutoff |
| LAURUSLABS | CDMO inflection PAT+126% | NOT queued | 4 (financial only) | 69 | LOW | STRUCTURAL‡ | Shortlist‡ | never reached | **A** — SIZE gate >₹75k (₹97.8k) |
| WABAG | water infra OB 19.4k | NOT queued | 5 (sector-theme) | 62 | HIGH | STRUCTURAL | **Shortlist** | never reached | **C** — below cutoff |
| MANINDS | pipes/Saudi expansion | **in queue** | 3 (financial) | 63 | HIGH | STRUCTURAL | Watchlist | not shortlist-eligible | — in queue → Watchlist (TS 3) |
| THYROCARE | diagnostics vol+28% | NOT queued | 4 (financial only) | 76 | HIGH | STRUCTURAL‡ | Shortlist‡ | never reached | **C** — high-PE mid-cap below cutoff |
| PRECWIRE | winding wire/electrification | NOT queued | 5 (sector-theme) | 69 | HIGH | STRUCTURAL | **Shortlist** | never reached | **C** — below cutoff |
| DIXON | EMS scale | NOT queued | 4 (sector-theme) | 50 | LOW | STRUCTURAL | Shortlist† | never reached | **A** — SIZE gate >₹75k (₹85.3k) |

\* Conviction V2 is depressed system-wide because the Angel token is expired (no
price/momentum pillar). TS/transformation is unaffected (yfinance fundamentals).
† Would-be "Shortlist" but is exactly the scale-constrained large-cap the size gate is
designed to drop (LOW asymmetry) — the funnel and your own thesis agree.
‡ **Mislabeled** STRUCTURAL by the cyclicality bug (see §4); evidence is financial-only.

### Bucket tally (of 20)
- **A — correctly rejected by design: 7** — SOLARINDS, WAAREEENER, HITACHIENERGY,
  CGPOWER, LAURUSLABS, DIXON (size >₹75k) + E2E (PE>200).
- **C — discovery funnel miss (ranking cutoff + stale queue): 12** — NETWEB, MTARTECH,
  DATAPATTERNS, SYRMA, CYIENTDLM, APARINDS, ASTRAMICRO, APOLLOMICRO, VOLTAMP, WABAG,
  THYROCARE, PRECWIRE.
- **In queue: 1** — MANINDS (→ Watchlist, TS 3).
- **B (data missing) / D (scoring suppression) / E (portfolio filter) = 0** — none.

## 4. The one real bug (independent of the ChatGPT question)

Running the live pipeline over the 113-name queue produced this Shortlist:

```
ARIS, GPPL, APCOTEXIND, CHENNPETRO, SJS, TBZ, DPABHUSHAN
```

**Every one has `structural_signals = []` (purely financial TS 4) yet `cyclicality =
STRUCTURAL`, so CHENNPETRO is back at the top of the Shortlist** — precisely what v2 was
meant to prevent.

Root cause: `radar_scorer.finalize_profile()` sets `primary_theme` to a **financial**
signal label ("Revenue Acceleration") when there is no sector theme; then
`transformation_engine.classify_cyclicality()` (line 285) does
`if has_structural or primary_theme: return STRUCTURAL`. Because every scored name has a
truthy `primary_theme`, **`classify_cyclicality` can essentially never return CYCLICAL —
the cyclical-demotion gate is dead in production.** Among the reference names this also
mislabels LAURUSLABS and THYROCARE (financial-only) as STRUCTURAL.

This is **bucket F (implementation bug)**. Per your instruction it is **reported, not
fixed**. (One-line intent fix later: have `classify_cyclicality` treat only a
*SECTOR_CLASSIFIED* theme as structural, not a financial `primary_theme`.)

## 5. Required conclusions

**1) WHY THE DISCREPANCY EXISTS.** The names are filtered/ranked out at the **Discovery
Funnel** before any evidence logic runs. 6 large-caps hit the hard ₹75k size cap, E2E
hits PE>200, and the remaining 12 are premium *mid-cap + high-PE* growth names that the
cheap triage score (tuned for cheap small-caps) ranks below the top-150 deep-enrich
cutoff — compounded by a **2-day-stale queue**. It is **not** the v2 selection logic:
forced through Conviction V2, 12 would be Shortlist and 7 Watchlist.

**2) WHICH MISMATCHES ARE CORRECT BEHAVIOR.** The 7 bucket-A names. The six >₹75k names
are LOW scale-asymmetry (SOLARINDS, WAAREEENER, HITACHIENERGY, CGPOWER, LAURUSLABS,
DIXON) — dropping them matches your own "large-caps aren't asymmetric multibaggers"
principle. E2E (PE 251, TS 1) is correctly out on valuation + thin evidence.

**3) WHICH MISMATCHES ARE DATA / COVERAGE GAPS.** No pure "missing-data" rejections, but
three infra gaps distort the result: (a) the **queue is stale and capped at 150**
deep-enriched; (b) the **screener.in session cookie is weak**, so the funnel's own deep
fetch returns shallow fundamentals for many names (NETWEB came back with no mcap/PE from
screener); (c) the **sector-theme taxonomy** has no *diagnostics/CDMO* bucket, so
THYROCARE and LAURUSLABS produce financial-only signals (which then interact with the §4
bug). (d) **Angel token expired** depresses all conviction scores.

**4) WHICH MISMATCHES ARE POSSIBLE BUGS.** One, and it's important: the **cyclicality
gate is inert** (§4), so purely-financial TS≥4 spikes still populate the Shortlist
(CHENNPETRO, GPPL, ARIS, APCOTEXIND, SJS, TBZ, DPABHUSHAN). This does not affect the
ChatGPT names' *absence*, but it explains why the live Shortlist still looks like the old
behavior.

**5) TOO STRICT OR TOO LOOSE?** **Both, at different stages.** The **Discovery Funnel is
too strict/narrow** for a multibagger objective — the ₹75k hard cap plus a cheap score
biased to low-PE small-caps systematically excludes exactly the premium structural-growth
themes (AI/HPC, defence, EMS, grid) that the external research targets. The **evidence
gate is too loose** because the cyclicality demotion is inert, admitting cyclical/
financial-only names. Net: the pipeline simultaneously **misses genuine structural
candidates upstream** and **admits cyclical ones downstream**.

### Top 5 most important mismatches (would-be Shortlist, wrongly absent)
1. **THYROCARE** — conv 76, TS 4, HIGH asymmetry, your own top pick → not queued (below cutoff). *(Also financial-only under our taxonomy — see §4.)*
2. **NETWEB** — TS 4 sector-theme (AI/HPC), HIGH → not queued (PE 113 + ₹29.7k mid-cap sinks the cheap score).
3. **MTARTECH** — TS 6 sector-theme (nuclear/defence), HIGH → not queued (PE 164).
4. **SYRMA** — TS 6 sector-theme (EMS/defence), HIGH → not queued.
5. **PRECWIRE / APOLLOMICRO / ASTRAMICRO / WABAG** — TS 4–5 sector-theme, HIGH → not queued (all below the top-150 cutoff).

---

*Diagnostic only — no changes were made to the Discovery Funnel, Conviction V2, TS
scoring, Portfolio Filter, VIVEK, OUR, or Kronos, and the reference list was not
hard-coded.*
