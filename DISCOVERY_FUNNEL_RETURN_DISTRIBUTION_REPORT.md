# Discovery Funnel Forward-Return Distribution (PIT Membership)

> **Caveats:** PIT membership is based on annual fundamentals sliced to fiscal-year labels <= formation year, but remains **PIT modulo restatements**. Universe is today's listed stocks, so results have **survivorship bias**. Earlier years have uneven price/fundamental history. Prices use the existing `backtest_multibagger` history path; forward prices are outcomes, not selection inputs. This is analysis only, not threshold tuning or validation.
>
> **Control design (important for reading the edge):** The Control basket is the **entire size-valid universe INCLUDING the Funnel-passing names** (a superset), identical to `backtest_pit.py`'s control. Because the Funnel's own winners are also counted inside Control, the reported `Funnel - Control` edge is a **dilution-conservative** estimate — a disjoint control (size-band *minus* funnel) would show a modestly larger gap. The edge is kept on the same footing as the earlier PIT Stage-1 result for consistency; it is deliberately **not** re-designed here.

_Generated: 2026-08-15 10:00_

## Headline cumulative hit-rates

### 12M: Funnel vs Control cumulative hit-rates
| Year | F >=30 | C >=30 | edge | F >=50 | C >=50 | edge | F >=100 | C >=100 | edge | F avg | C avg | F med | C med |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 2021 | 62.7% | 61.7% | +0.9pp | 47.3% | 47.2% | +0.2pp | 28.5% | 25.8% | +2.7pp | +82.4% | +76.2% | +45.7% | +45.7% |
| 2022 | 22.1% | 22.4% | -0.3pp | 12.7% | 13.1% | -0.3pp | 4.3% | 4.5% | -0.2pp | +7.4% | +7.6% | -5.8% | -3.9% |
| 2023 | 72.3% | 71.9% | +0.4pp | 53.5% | 52.5% | +1.0pp | 27.3% | 25.2% | +2.1pp | +87.8% | +85.3% | +55.3% | +55.2% |
| 2024 | 31.7% | 30.2% | +1.5pp | 21.2% | 19.9% | +1.3pp | 7.6% | 6.9% | +0.7pp | +22.3% | +20.9% | +10.0% | +10.1% |

### 24M: Funnel vs Control cumulative hit-rates
| Year | F >=30 | C >=30 | edge | F >=50 | C >=50 | edge | F >=100 | C >=100 | edge | F avg | C avg | F med | C med |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 2021 | 59.6% | 57.5% | +2.1pp | 53.9% | 51.7% | +2.3pp | 34.8% | 34.0% | +0.8pp | +95.5% | +88.9% | +59.9% | +56.4% |
| 2022 | 63.7% | 62.5% | +1.2pp | 51.7% | 51.3% | +0.4pp | 31.7% | 32.2% | -0.4pp | +112.4% | +108.7% | +58.3% | +54.1% |
| 2023 | 69.7% | 68.9% | +0.8pp | 59.0% | 57.9% | +1.0pp | 40.0% | 38.9% | +1.1pp | +128.9% | +127.7% | +74.9% | +72.0% |
| 2024 | 30.8% | 31.2% | -0.4pp | 20.7% | 22.1% | -1.3pp | 9.2% | 9.1% | +0.0pp | +19.8% | +20.3% | +1.6% | +3.7% |

## Detailed distribution by formation year and horizon

## Formation year 2021

Coverage: enough PIT fundamental history **825**, insufficient/no PIT row **307**, PIT-quality before price/size **695**.

### 12M horizon
Reference returns: Nifty50 **+27.2%**, NiftyMidcap50 **+39.9%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 10.3% | 13.4% | -3.1pp |
| 0-30% | 27.0% | 24.9% | +2.1pp |
| 30-50% | 15.4% | 14.6% | +0.8pp |
| 50-100% | 18.8% | 21.4% | -2.6pp |
| 100-200% | 17.9% | 16.5% | +1.4pp |
| 200-300% | 3.1% | 2.9% | +0.2pp |
| 300%+ | 7.5% | 6.4% | +1.1pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 62.7% | 61.7% | +0.9pp |
| >=50% | 47.3% | 47.2% | +0.2pp |
| >=100% | 28.5% | 25.8% | +2.7pp |
| >=200% | 10.7% | 9.3% | +1.3pp |
| >=300% | 7.5% | 6.4% | +1.1pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 319 | 319 | 0 | 0 | +82.4% | +45.7% | -49.5% | +932.4% | -18.7% | -58.0% |
| Control | 515 | 515 | 0 | 0 | +76.2% | +45.7% | -49.5% | +932.4% | -18.8% | -58.0% |

Interpretation: 12M: distribution shifted upward; fewer losers; no 30-100% winner lift.

### 18M horizon
Reference returns: Nifty50 **+25.8%**, NiftyMidcap50 **+36.1%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 16.9% | 19.0% | -2.1pp |
| 0-30% | 27.6% | 26.6% | +1.0pp |
| 30-50% | 12.5% | 12.8% | -0.3pp |
| 50-100% | 15.7% | 15.9% | -0.2pp |
| 100-200% | 16.3% | 15.7% | +0.6pp |
| 200-300% | 7.5% | 6.8% | +0.7pp |
| 300%+ | 3.4% | 3.1% | +0.3pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 55.5% | 54.4% | +1.1pp |
| >=50% | 42.9% | 41.6% | +1.4pp |
| >=100% | 27.3% | 25.6% | +1.6pp |
| >=200% | 11.0% | 9.9% | +1.1pp |
| >=300% | 3.4% | 3.1% | +0.3pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 319 | 319 | 0 | 0 | +74.3% | +39.7% | -74.2% | +783.1% | -30.4% | -77.6% |
| Control | 515 | 515 | 0 | 0 | +68.6% | +34.8% | -74.2% | +783.1% | -30.9% | -77.6% |

Interpretation: 18M: distribution shifted upward; fewer losers; no 30-100% winner lift.

### 24M horizon
Reference returns: Nifty50 **+29.5%**, NiftyMidcap50 **+43.9%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 17.6% | 19.2% | -1.7pp |
| 0-30% | 22.9% | 23.3% | -0.4pp |
| 30-50% | 5.6% | 5.8% | -0.2pp |
| 50-100% | 19.1% | 17.7% | +1.5pp |
| 100-200% | 23.5% | 22.9% | +0.6pp |
| 200-300% | 4.4% | 5.0% | -0.7pp |
| 300%+ | 6.9% | 6.0% | +0.9pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 59.6% | 57.5% | +2.1pp |
| >=50% | 53.9% | 51.7% | +2.3pp |
| >=100% | 34.8% | 34.0% | +0.8pp |
| >=200% | 11.3% | 11.1% | +0.2pp |
| >=300% | 6.9% | 6.0% | +0.9pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 319 | 319 | 0 | 0 | +95.5% | +59.9% | -74.6% | +1230.0% | -33.6% | -77.6% |
| Control | 515 | 515 | 0 | 0 | +88.9% | +56.4% | -74.6% | +1230.0% | -33.8% | -77.6% |

Interpretation: 24M: distribution shifted upward; fewer losers; more 30-100% winners.

**Year read-through:** 12M: distribution shifted upward; fewer losers; no 30-100% winner lift. 18M: distribution shifted upward; fewer losers; no 30-100% winner lift. 24M: distribution shifted upward; fewer losers; more 30-100% winners.

## Formation year 2022

Coverage: enough PIT fundamental history **863**, insufficient/no PIT row **269**, PIT-quality before price/size **785**.

### 12M horizon
Reference returns: Nifty50 **+1.9%**, NiftyMidcap50 **+2.9%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 55.5% | 54.1% | +1.4pp |
| 0-30% | 22.4% | 23.5% | -1.1pp |
| 30-50% | 9.4% | 9.4% | -0.0pp |
| 50-100% | 8.4% | 8.5% | -0.1pp |
| 100-200% | 4.3% | 4.5% | -0.2pp |
| 200-300% | 0.0% | 0.0% | +0.0pp |
| 300%+ | 0.0% | 0.0% | +0.0pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 22.1% | 22.4% | -0.3pp |
| >=50% | 12.7% | 13.1% | -0.3pp |
| >=100% | 4.3% | 4.5% | -0.2pp |
| >=200% | 0.0% | 0.0% | +0.0pp |
| >=300% | 0.0% | 0.0% | +0.0pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 416 | 416 | 0 | 0 | +7.4% | -5.8% | -72.8% | +197.2% | -27.3% | -72.8% |
| Control | 597 | 597 | 0 | 0 | +7.6% | -3.9% | -91.3% | +197.2% | -27.3% | -96.8% |

Interpretation: 12M: matched or lagged control; more/equal losers; no 30-100% winner lift.

### 18M horizon
Reference returns: Nifty50 **+13.9%**, NiftyMidcap50 **+28.9%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 38.2% | 37.9% | +0.4pp |
| 0-30% | 19.2% | 18.4% | +0.8pp |
| 30-50% | 10.6% | 11.7% | -1.1pp |
| 50-100% | 18.8% | 19.3% | -0.5pp |
| 100-200% | 8.2% | 7.5% | +0.6pp |
| 200-300% | 2.6% | 2.7% | -0.0pp |
| 300%+ | 2.4% | 2.5% | -0.1pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 42.5% | 43.7% | -1.2pp |
| >=50% | 32.0% | 32.0% | -0.0pp |
| >=100% | 13.2% | 12.7% | +0.5pp |
| >=200% | 5.0% | 5.2% | -0.1pp |
| >=300% | 2.4% | 2.5% | -0.1pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 416 | 416 | 0 | 0 | +48.2% | +23.7% | -82.6% | +1752.5% | -31.4% | -84.1% |
| Control | 597 | 597 | 0 | 0 | +47.6% | +23.7% | -87.9% | +1752.5% | -31.5% | -96.8% |

Interpretation: 18M: edge concentrated in large winners, not the whole distribution; more/equal losers; no 30-100% winner lift.

### 24M horizon
Reference returns: Nifty50 **+25.3%**, NiftyMidcap50 **+62.2%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 21.4% | 21.8% | -0.4pp |
| 0-30% | 14.9% | 15.7% | -0.8pp |
| 30-50% | 12.0% | 11.2% | +0.8pp |
| 50-100% | 20.0% | 19.1% | +0.9pp |
| 100-200% | 14.2% | 15.7% | -1.6pp |
| 200-300% | 6.0% | 5.9% | +0.1pp |
| 300%+ | 11.5% | 10.6% | +1.0pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 63.7% | 62.5% | +1.2pp |
| >=50% | 51.7% | 51.3% | +0.4pp |
| >=100% | 31.7% | 32.2% | -0.4pp |
| >=200% | 17.5% | 16.4% | +1.1pp |
| >=300% | 11.5% | 10.6% | +1.0pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 416 | 416 | 0 | 0 | +112.4% | +58.3% | -72.5% | +2648.9% | -31.9% | -84.1% |
| Control | 597 | 597 | 0 | 0 | +108.7% | +54.1% | -83.5% | +2648.9% | -32.0% | -96.8% |

Interpretation: 24M: distribution shifted upward; fewer losers; more 30-100% winners.

**Year read-through:** 12M: matched or lagged control; more/equal losers; no 30-100% winner lift. 18M: edge concentrated in large winners, not the whole distribution; more/equal losers; no 30-100% winner lift. 24M: distribution shifted upward; fewer losers; more 30-100% winners.

## Formation year 2023

Coverage: enough PIT fundamental history **893**, insufficient/no PIT row **239**, PIT-quality before price/size **826**.

### 12M horizon
Reference returns: Nifty50 **+23.0%**, NiftyMidcap50 **+57.7%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 8.5% | 8.3% | +0.3pp |
| 0-30% | 19.2% | 19.8% | -0.6pp |
| 30-50% | 18.8% | 19.4% | -0.6pp |
| 50-100% | 26.2% | 27.3% | -1.1pp |
| 100-200% | 19.9% | 18.6% | +1.3pp |
| 200-300% | 3.9% | 3.2% | +0.8pp |
| 300%+ | 3.5% | 3.5% | +0.0pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 72.3% | 71.9% | +0.4pp |
| >=50% | 53.5% | 52.5% | +1.0pp |
| >=100% | 27.3% | 25.2% | +2.1pp |
| >=200% | 7.4% | 6.7% | +0.8pp |
| >=300% | 3.5% | 3.5% | +0.0pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 458 | 458 | 0 | 0 | +87.8% | +55.3% | -32.3% | +1146.6% | -15.9% | -54.4% |
| Control | 630 | 630 | 0 | 0 | +85.3% | +55.2% | -32.3% | +1146.6% | -15.7% | -54.4% |

Interpretation: 12M: distribution shifted upward; more/equal losers; no 30-100% winner lift.

### 18M horizon
Reference returns: Nifty50 **+41.3%**, NiftyMidcap50 **+92.9%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 4.8% | 5.1% | -0.3pp |
| 0-30% | 12.4% | 12.4% | +0.1pp |
| 30-50% | 12.9% | 12.9% | +0.0pp |
| 50-100% | 24.7% | 25.6% | -0.9pp |
| 100-200% | 27.3% | 26.5% | +0.8pp |
| 200-300% | 7.6% | 7.8% | -0.1pp |
| 300%+ | 10.3% | 9.8% | +0.4pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 82.8% | 82.5% | +0.2pp |
| >=50% | 69.9% | 69.7% | +0.2pp |
| >=100% | 45.2% | 44.1% | +1.1pp |
| >=200% | 17.9% | 17.6% | +0.3pp |
| >=300% | 10.3% | 9.8% | +0.4pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 458 | 458 | 0 | 0 | +140.7% | +86.1% | -40.6% | +1974.9% | -20.9% | -58.8% |
| Control | 630 | 630 | 0 | 0 | +139.6% | +85.7% | -40.6% | +1974.9% | -20.6% | -58.8% |

Interpretation: 18M: distribution shifted upward; fewer losers; no 30-100% winner lift.

### 24M horizon
Reference returns: Nifty50 **+33.1%**, NiftyMidcap50 **+73.1%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 11.4% | 12.1% | -0.7pp |
| 0-30% | 19.0% | 19.0% | -0.1pp |
| 30-50% | 10.7% | 11.0% | -0.3pp |
| 50-100% | 19.0% | 19.0% | -0.1pp |
| 100-200% | 20.3% | 20.3% | -0.0pp |
| 200-300% | 10.9% | 9.8% | +1.1pp |
| 300%+ | 8.7% | 8.7% | +0.0pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 69.7% | 68.9% | +0.8pp |
| >=50% | 59.0% | 57.9% | +1.0pp |
| >=100% | 40.0% | 38.9% | +1.1pp |
| >=200% | 19.7% | 18.6% | +1.1pp |
| >=300% | 8.7% | 8.7% | +0.0pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 458 | 458 | 0 | 0 | +128.9% | +74.9% | -56.5% | +2175.4% | -28.6% | -73.3% |
| Control | 630 | 630 | 0 | 0 | +127.7% | +72.0% | -56.5% | +2175.4% | -28.2% | -73.3% |

Interpretation: 24M: distribution shifted upward; fewer losers; no 30-100% winner lift.

**Year read-through:** 12M: distribution shifted upward; more/equal losers; no 30-100% winner lift. 18M: distribution shifted upward; fewer losers; no 30-100% winner lift. 24M: distribution shifted upward; fewer losers; no 30-100% winner lift.

## Formation year 2024

Coverage: enough PIT fundamental history **915**, insufficient/no PIT row **217**, PIT-quality before price/size **774**.

### 12M horizon
Reference returns: Nifty50 **+8.2%**, NiftyMidcap50 **+9.7%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 41.3% | 39.8% | +1.5pp |
| 0-30% | 27.1% | 30.0% | -3.0pp |
| 30-50% | 10.5% | 10.3% | +0.2pp |
| 50-100% | 13.5% | 13.0% | +0.6pp |
| 100-200% | 6.6% | 6.2% | +0.4pp |
| 200-300% | 0.7% | 0.4% | +0.2pp |
| 300%+ | 0.4% | 0.3% | +0.1pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 31.7% | 30.2% | +1.5pp |
| >=50% | 21.2% | 19.9% | +1.3pp |
| >=100% | 7.6% | 6.9% | +0.7pp |
| >=200% | 1.1% | 0.7% | +0.4pp |
| >=300% | 0.4% | 0.3% | +0.1pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 458 | 458 | 0 | 0 | +22.3% | +10.0% | -72.7% | +456.3% | -25.5% | -72.7% |
| Control | 679 | 679 | 0 | 0 | +20.9% | +10.1% | -72.7% | +456.3% | -25.3% | -72.7% |

Interpretation: 12M: distribution shifted upward; more/equal losers; more 30-100% winners.

### 18M horizon
Reference returns: Nifty50 **+14.0%**, NiftyMidcap50 **+19.0%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 37.3% | 35.9% | +1.4pp |
| 0-30% | 29.0% | 29.9% | -0.9pp |
| 30-50% | 9.0% | 9.1% | -0.2pp |
| 50-100% | 10.0% | 11.6% | -1.6pp |
| 100-200% | 11.8% | 10.9% | +0.9pp |
| 200-300% | 1.7% | 1.8% | -0.0pp |
| 300%+ | 1.1% | 0.7% | +0.4pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 33.6% | 34.2% | -0.5pp |
| >=50% | 24.7% | 25.0% | -0.4pp |
| >=100% | 14.6% | 13.4% | +1.2pp |
| >=200% | 2.8% | 2.5% | +0.3pp |
| >=300% | 1.1% | 0.7% | +0.4pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 458 | 458 | 0 | 0 | +31.0% | +14.3% | -74.9% | +517.9% | -36.4% | -80.5% |
| Control | 679 | 679 | 0 | 0 | +30.6% | +16.0% | -74.9% | +517.9% | -35.9% | -80.5% |

Interpretation: 18M: edge concentrated in large winners, not the whole distribution; more/equal losers; no 30-100% winner lift.

### 24M horizon
Reference returns: Nifty50 **+16.5%**, NiftyMidcap50 **+22.6%**.

| Bucket | Funnel | Control | Edge |
|---|--:|--:|--:|
| <0% | 48.3% | 47.0% | +1.3pp |
| 0-30% | 21.0% | 21.8% | -0.8pp |
| 30-50% | 10.0% | 9.1% | +0.9pp |
| 50-100% | 11.6% | 13.0% | -1.4pp |
| 100-200% | 6.6% | 6.9% | -0.4pp |
| 200-300% | 1.5% | 1.3% | +0.2pp |
| 300%+ | 1.1% | 0.9% | +0.2pp |

| Threshold | Funnel | Control | Edge |
|---|--:|--:|--:|
| >=30% | 30.8% | 31.2% | -0.4pp |
| >=50% | 20.7% | 22.1% | -1.3pp |
| >=100% | 9.2% | 9.1% | +0.0pp |
| >=200% | 2.6% | 2.2% | +0.4pp |
| >=300% | 1.1% | 0.9% | +0.2pp |

| Group | basket n | return n | dropped missing start | dropped missing horizon | avg | median | worst | best | avg maxDD | worst maxDD |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Funnel | 458 | 458 | 0 | 0 | +19.8% | +1.6% | -71.7% | +682.7% | -40.5% | -80.5% |
| Control | 679 | 679 | 0 | 0 | +20.3% | +3.7% | -71.7% | +682.7% | -40.0% | -80.5% |

Interpretation: 24M: edge concentrated in large winners, not the whole distribution; more/equal losers; no 30-100% winner lift.

**Year read-through:** 12M: distribution shifted upward; more/equal losers; more 30-100% winners. 18M: edge concentrated in large winners, not the whole distribution; more/equal losers; no 30-100% winner lift. 24M: edge concentrated in large winners, not the whole distribution; more/equal losers; no 30-100% winner lift.

## Coverage notes

| Year | Horizon | Funnel basket n | Funnel return n | Funnel dropped | Control basket n | Control return n | Control dropped |
|---|---:|--:|--:|--:|--:|--:|--:|
| 2021 | 12M | 319 | 319 | 0 | 515 | 515 | 0 |
| 2021 | 18M | 319 | 319 | 0 | 515 | 515 | 0 |
| 2021 | 24M | 319 | 319 | 0 | 515 | 515 | 0 |
| 2022 | 12M | 416 | 416 | 0 | 597 | 597 | 0 |
| 2022 | 18M | 416 | 416 | 0 | 597 | 597 | 0 |
| 2022 | 24M | 416 | 416 | 0 | 597 | 597 | 0 |
| 2023 | 12M | 458 | 458 | 0 | 630 | 630 | 0 |
| 2023 | 18M | 458 | 458 | 0 | 630 | 630 | 0 |
| 2023 | 24M | 458 | 458 | 0 | 630 | 630 | 0 |
| 2024 | 12M | 458 | 458 | 0 | 679 | 679 | 0 |
| 2024 | 18M | 458 | 458 | 0 | 679 | 679 | 0 |
| 2024 | 24M | 458 | 458 | 0 | 679 | 679 | 0 |

## Data provenance

- Prices / returns: yfinance=1012, angel=109, none=13.
- Market-cap now for back-derived shares: screener=933.
- Fundamentals: Screener.in annual tables cached in `data/imports/pit_history.json`.
- Membership: imported `backtest_pit.pit_decision()` and `backtest_pit._has_valid_price_and_size()`; no funnel thresholds changed.
