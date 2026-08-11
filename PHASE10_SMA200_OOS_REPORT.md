# Phase 10 — SMA200 Structure Filter OOS Validation
Run date: 2026-08-11 23:34 IST
OOS period: 2025-01-01 → 2026-08-11
Symbols tested: 50
VIVEK implementation: CORRECTED (commit b613250)
SMA period: 200 (FROZEN)

## Implementation Audit
- Filter: Close > SMA200  ✅ IMPLEMENTED
- Future leak: None ✅ CONFIRMED
- Paper runner modified: No ✅ CONFIRMED

## Results Summary


| Metric | VIVEK BASELINE | VIVEK+SMA200 |
|---|---:|---:|
| trade_count | 250 | 63 |
| win_rate | 38.8% | 41.3% |
| profit_factor | 1.64 | 1.96 |
| expectancy | ₹1,441 | ₹2,319 |
| net_pnl | ₹360,216 | ₹146,123 |
| max_drawdown | ₹-70,987 | ₹-38,183 |
| avg_winner | ₹9,483 | ₹11,457 |
| avg_loser | ₹-3,658 | ₹-4,101 |
| largest_win | ₹53,134 | ₹53,134 |
| largest_loss | ₹-33,021 | ₹-33,021 |
| avg_hold_days | 55.3 | 52.2 |
| exposure_pct | 100.0% | 100.0% |

## Regime Analysis (H1 vs H2)
### H1

| Metric | VIVEK BASELINE | VIVEK+SMA200 |
|---|---:|---:|
| trade_count | 120 | 4 |
| win_rate | 39.2% | 25.0% |
| profit_factor | 1.22 | 0.15 |
| expectancy | ₹515 | ₹-8,012 |
| net_pnl | ₹61,748 | ₹-32,047 |
| max_drawdown | ₹-53,618 | ₹-33,021 |
| avg_winner | ₹7,322 | ₹5,528 |
| avg_loser | ₹-3,868 | ₹-12,525 |
| largest_win | ₹41,399 | ₹5,528 |
| largest_loss | ₹-33,021 | ₹-33,021 |
| avg_hold_days | 60.1 | 32.5 |
| exposure_pct | 100.0% | 100.0% |

### H2

| Metric | VIVEK BASELINE | VIVEK+SMA200 |
|---|---:|---:|
| trade_count | 130 | 59 |
| win_rate | 38.5% | 42.4% |
| profit_factor | 2.08 | 2.56 |
| expectancy | ₹2,296 | ₹3,020 |
| net_pnl | ₹298,468 | ₹178,170 |
| max_drawdown | ₹-25,452 | ₹-17,414 |
| avg_winner | ₹11,514 | ₹11,694 |
| avg_loser | ₹-3,465 | ₹-3,358 |
| largest_win | ₹53,134 | ₹53,134 |
| largest_loss | ₹-9,879 | ₹-7,433 |
| avg_hold_days | 50.8 | 53.5 |
| exposure_pct | 100.0% | 100.0% |

## Removed Trade Audit
- removed_total: 187
- removed_winners: 71 | removed_winners_pnl: ₹621,960
- removed_losers: 116 | removed_losers_pnl: ₹407,867
- net_benefit: ₹-214,093

## Removed Trade List
| symbol | entry_date | pnl | win_flag |
|---|---|---:|---|
| 20MICRONS | 2025-03-10 | ₹6,118 | True |
| 20MICRONS | 2026-04-17 | ₹2,112 | True |
| 360ONE | 2025-04-23 | ₹2,681 | True |
| 360ONE | 2025-09-18 | ₹-3,607 | False |
| 360ONE | 2026-04-17 | ₹-265 | False |
| 3MINDIA | 2025-03-25 | ₹-193 | False |
| 3MINDIA | 2025-07-14 | ₹774 | True |
| 63MOONS | 2025-03-21 | ₹-6,342 | False |
| 63MOONS | 2025-05-16 | ₹9,623 | True |
| 63MOONS | 2026-02-11 | ₹-4,104 | False |
| 63MOONS | 2026-04-17 | ₹-1,409 | False |
| AADHARHFC | 2025-03-11 | ₹3,319 | True |
| AADHARHFC | 2025-07-02 | ₹3,591 | True |
| AADHARHFC | 2026-03-18 | ₹-3,792 | False |
| AADHARHFC | 2026-04-16 | ₹-2,381 | False |
| AARTIDRUGS | 2025-04-25 | ₹14,212 | True |
| AARTIDRUGS | 2025-09-12 | ₹-925 | False |
| AARTIDRUGS | 2026-04-17 | ₹723 | True |
| AARTIDRUGS | 2026-07-06 | ₹6,607 | True |
| AARTIIND | 2025-02-13 | ₹-2,814 | False |
| AARTIIND | 2025-04-23 | ₹-253 | False |
| AARTIIND | 2025-07-01 | ₹-2,362 | False |
| AARTIIND | 2025-11-10 | ₹-2,633 | False |
| AARTIPHARM | 2025-02-13 | ₹-4,631 | False |
| AARTIPHARM | 2025-05-13 | ₹1,119 | True |
| AARTIPHARM | 2025-09-12 | ₹-4,581 | False |
| AARTIPHARM | 2025-12-24 | ₹-4,190 | False |
| AARTIPHARM | 2026-04-16 | ₹-3,758 | False |
| AARTIPHARM | 2026-06-25 | ₹11,580 | True |
| AAVAS | 2025-03-11 | ₹3,106 | True |
| AAVAS | 2025-06-10 | ₹-2,584 | False |
| AAVAS | 2025-10-08 | ₹-3,049 | False |
| AAVAS | 2025-11-14 | ₹-4,451 | False |
| AAVAS | 2026-04-16 | ₹-603 | False |
| ABB | 2025-04-01 | ₹-4,514 | False |
| ABB | 2025-04-22 | ₹1,921 | True |
| ABB | 2025-09-17 | ₹-3,778 | False |
| ABB | 2025-11-28 | ₹-1,770 | False |
| ABBOTINDIA | 2025-02-13 | ₹867 | True |
| ABBOTINDIA | 2025-04-17 | ₹-1,009 | False |
| ABBOTINDIA | 2025-05-21 | ₹2,144 | True |
| ABBOTINDIA | 2026-03-06 | ₹-1,368 | False |
| ABBOTINDIA | 2026-05-08 | ₹-878 | False |
| ABBOTINDIA | 2026-07-14 | ₹1,137 | True |
| ABCAPITAL | 2025-03-20 | ₹22,705 | True |
| ABCAPITAL | 2025-08-06 | ₹11,619 | True |
| ABDL | 2025-04-24 | ₹-3,880 | False |
| ABDL | 2025-05-13 | ₹37,207 | True |
| ABDL | 2026-04-15 | ₹10,671 | True |
| ABFRL | 2025-04-07 | ₹1,208 | True |
| ABFRL | 2025-04-16 | ₹-32,823 | False |
| ABFRL | 2025-08-26 | ₹-949 | False |
| ABFRL | 2026-04-21 | ₹-2,825 | False |
| ABFRL | 2026-08-05 | ₹-2,148 | False |
| ABLBL | 2025-09-10 | ₹-4,800 | False |
| ABLBL | 2025-10-08 | ₹-3,528 | False |
| ABLBL | 2026-04-16 | ₹-4,465 | False |
| ABREL | 2025-04-25 | ₹-2,348 | False |
| ABREL | 2025-05-16 | ₹3,795 | True |
| ABREL | 2025-09-18 | ₹-4,682 | False |
| ABREL | 2025-10-31 | ₹-6,469 | False |
| ABREL | 2026-04-13 | ₹-3,389 | False |
| ABREL | 2026-06-29 | ₹2,368 | True |
| ABSLAMC | 2025-04-23 | ₹14,387 | True |
| ACC | 2025-03-28 | ₹-1,917 | False |
| ACC | 2025-07-01 | ₹-2,807 | False |
| ACC | 2025-09-17 | ₹-2,115 | False |
| ACC | 2026-05-29 | ₹-1,951 | False |
| ACC | 2026-07-07 | ₹-2,401 | False |
| ACE | 2025-03-25 | ₹-2,539 | False |
| ACE | 2025-05-20 | ₹-3,752 | False |
| ACE | 2025-09-10 | ₹-5,654 | False |
| ACE | 2026-02-10 | ₹-3,156 | False |
| ACE | 2026-04-15 | ₹-2,574 | False |
| ACE | 2026-06-16 | ₹7,080 | True |
| ACI | 2025-03-13 | ₹7,140 | True |
| ACI | 2025-08-19 | ₹-801 | False |
| ACI | 2026-01-06 | ₹-5,239 | False |
| ACI | 2026-01-20 | ₹-1,054 | False |
| ACI | 2026-07-17 | ₹-2,841 | False |
| ACMESOLAR | 2025-04-17 | ₹15,231 | True |
| ACMESOLAR | 2026-02-11 | ₹26,759 | True |
| ACUTAAS | 2025-02-13 | ₹-3,671 | False |
| ACUTAAS | 2025-07-17 | ₹5,067 | True |
| ADANIENSOL | 2025-03-13 | ₹4,657 | True |
| ADANIENSOL | 2025-05-14 | ₹-2,008 | False |
| ADANIENSOL | 2025-07-11 | ₹-4,221 | False |
| ADANIENSOL | 2025-09-16 | ₹7,066 | True |
| ADANIENT | 2025-03-20 | ₹-97 | False |
| ADANIENT | 2025-05-14 | ₹-511 | False |
| ADANIENT | 2025-09-18 | ₹-2,124 | False |
| ADANIENT | 2026-02-09 | ₹-3,566 | False |
| ADANIENT | 2026-04-16 | ₹19,413 | True |
| ADANIGREEN | 2025-03-25 | ₹-2,431 | False |
| ADANIGREEN | 2025-05-15 | ₹-1,785 | False |
| ADANIGREEN | 2025-07-01 | ₹-2,114 | False |
| ADANIGREEN | 2025-09-16 | ₹812 | True |
| ADANIGREEN | 2026-02-10 | ₹-5,423 | False |
| ADANIPORTS | 2025-03-10 | ₹9,938 | True |
| ADANIPORTS | 2025-09-11 | ₹2,077 | True |
| ADANIPOWER | 2025-03-20 | ₹1,687 | True |
| ADANIPOWER | 2025-05-20 | ₹17,302 | True |
| ADFFOODS | 2025-06-04 | ₹-872 | False |
| ADFFOODS | 2026-02-05 | ₹-7,042 | False |
| ADFFOODS | 2026-04-17 | ₹19,070 | True |
| ADOR | 2025-04-23 | ₹-3,515 | False |
| ADOR | 2025-05-15 | ₹4,418 | True |
| ADOR | 2025-09-19 | ₹1,430 | True |
| ADVENZYMES | 2025-04-21 | ₹3,200 | True |
| ADVENZYMES | 2025-09-02 | ₹-3,923 | False |
| ADVENZYMES | 2026-02-12 | ₹-5,562 | False |
| ADVENZYMES | 2026-04-16 | ₹7,423 | True |
| AEGISLOG | 2025-03-21 | ₹-464 | False |
| AEGISLOG | 2025-09-17 | ₹-2,489 | False |
| AEGISLOG | 2026-04-17 | ₹2,469 | True |
| AEGISLOG | 2026-05-21 | ₹41,285 | True |
| AEGISVOPAK | 2025-10-03 | ₹-359 | False |
| AEGISVOPAK | 2026-02-27 | ₹-9,879 | False |
| AEGISVOPAK | 2026-05-06 | ₹-1,146 | False |
| AEGISVOPAK | 2026-06-15 | ₹12,187 | True |
| AEROENTER | 2025-05-29 | ₹4,374 | True |
| AEROENTER | 2025-11-11 | ₹-6,516 | False |
| AEROENTER | 2026-04-10 | ₹24,804 | True |
| AEROFLEX | 2025-06-13 | ₹6,262 | True |
| AEROFLEX | 2025-09-22 | ₹-3,713 | False |
| AEROFLEX | 2025-10-30 | ₹-3,066 | False |
| AETHER | 2025-03-04 | ₹-4,759 | False |
| AETHER | 2025-07-09 | ₹-1,319 | False |
| AETHER | 2025-10-24 | ₹9,108 | True |
| AFCONS | 2025-03-24 | ₹-5,015 | False |
| AFCONS | 2025-05-15 | ₹-3,404 | False |
| AFCONS | 2025-06-13 | ₹-2,136 | False |
| AFCONS | 2025-08-21 | ₹1,103 | True |
| AFCONS | 2026-04-10 | ₹-1,689 | False |
| AFFLE | 2025-03-26 | ₹-3,236 | False |
| AFFLE | 2025-04-22 | ₹6,985 | True |
| AFFLE | 2025-09-11 | ₹-2,166 | False |
| AFFLE | 2025-12-26 | ₹-3,798 | False |
| AFFLE | 2026-04-20 | ₹-1,941 | False |
| AFFLE | 2026-07-15 | ₹5,372 | True |
| AGARIND | 2025-03-21 | ₹-5,446 | False |
| AGARIND | 2025-04-17 | ₹-3,426 | False |
| AGARIND | 2025-05-21 | ₹-3,629 | False |
| AGARIND | 2025-09-15 | ₹-4,573 | False |
| AGARIND | 2026-02-04 | ₹-8,226 | False |
| AGARIND | 2026-05-08 | ₹684 | True |
| AGI | 2025-03-26 | ₹3,179 | True |
| AGI | 2025-07-18 | ₹-748 | False |
| AGI | 2026-04-16 | ₹669 | True |
| AGI | 2026-06-04 | ₹8,463 | True |
| AGIIL | 2025-03-25 | ₹-9,727 | False |
| AGIIL | 2025-04-30 | ₹22,088 | True |
| AIAENG | 2025-05-19 | ₹-502 | False |
| AIAENG | 2025-07-10 | ₹-3,475 | False |
| AIAENG | 2025-10-06 | ₹7,941 | True |
| AIIL | 2025-04-01 | ₹-5,389 | False |
| AIIL | 2025-04-16 | ₹41,399 | True |
| AIIL | 2026-04-24 | ₹-5,228 | False |
| AJANTPHARM | 2025-03-25 | ₹-7,066 | False |
| AJANTPHARM | 2025-04-22 | ₹-3,130 | False |
| AJANTPHARM | 2025-07-07 | ₹-2,257 | False |
| AJMERA | 2025-03-25 | ₹-8,469 | False |
| AJMERA | 2025-06-03 | ₹2,156 | True |
| AJMERA | 2025-09-04 | ₹898 | True |
| AJMERA | 2026-04-23 | ₹-3,577 | False |
| AJMERA | 2026-06-17 | ₹-5,051 | False |
| AKUMS | 2025-04-23 | ₹2,917 | True |
| AKUMS | 2025-10-23 | ₹-3,523 | False |
| AKUMS | 2025-12-24 | ₹-2,946 | False |
| AKUMS | 2026-02-04 | ₹35,435 | True |
| ALIVUS | 2025-04-30 | ₹-3,229 | False |
| ALIVUS | 2025-07-17 | ₹-4,983 | False |
| ALIVUS | 2025-09-23 | ₹-4,336 | False |
| ALIVUS | 2026-01-30 | ₹4,929 | True |
| ALKEM | 2025-03-24 | ₹-2,268 | False |
| ALKEM | 2025-04-15 | ₹-443 | False |
| ALKEM | 2025-07-18 | ₹4,963 | True |
| ALKYLAMINE | 2025-03-26 | ₹-2,139 | False |
| ALKYLAMINE | 2025-05-20 | ₹8,986 | True |
| ALKYLAMINE | 2026-04-20 | ₹18,058 | True |
| ALLCARGO | 2025-05-16 | ₹4,577 | True |
| ALLCARGO | 2026-04-16 | ₹-1,570 | False |
| ALLCARGO | 2026-08-10 | ₹4,957 | True |
| ALOKINDS | 2025-04-23 | ₹348 | True |
| ALOKINDS | 2026-02-06 | ₹-3,404 | False |
| ALOKINDS | 2026-04-16 | ₹-6,505 | False |
| ALOKINDS | 2026-07-06 | ₹-3,292 | False |

## Decision
OOS INCONCLUSIVE

Reasoning: 1) trade_count 63 ✓; 2) expectancy 2319.42 ✓; 3) net_pnl 146123.43 ✓; 4) profit_factor 1.96 vs baseline 1.64 ✓; 5) removed-trade net benefit -214092.89 ✗; 6) H1/H2 filtered net_pnl -32046.89 / 178170.32 ✗

## What This Means
The OOS read is not strong enough to justify adoption or rejection; keep the rule out of paper/live execution and gather more untouched forward data before making a decision.
