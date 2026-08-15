# Conviction V2 PIT Validation Report

> **Classification: PARTIALLY PIT.** Average genuinely PIT-available score weight: **83.6%**. This is not a full V2 validation because historical PE is unavailable and D/E is only approximated.

_Generated: 2026-08-15 10:31_

Source caveat: this reconstructs **V2 scoring logic on PIT Screener annual inputs**. Live V2 uses yfinance/fetch financial fields, so this approximates the literal frozen production pipeline.

## Input availability by formation year

| Year | candidate n | scored n | PIT-available score weight | Business | Earnings | Runway | Market | Valuation | Risk | Frozen V2 coverage |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 2021 | 420 | 420 | 81.5% | 100.0% | 100.0% | 100.0% | 60.1% | 0.0% | 74.9% | 99.3% |
| 2022 | 513 | 513 | 83.7% | 100.0% | 100.0% | 100.0% | 74.6% | 0.0% | 74.8% | 99.4% |
| 2023 | 550 | 550 | 84.4% | 100.0% | 100.0% | 100.0% | 79.3% | 0.0% | 74.7% | 99.5% |
| 2024 | 527 | 527 | 84.8% | 100.0% | 100.0% | 100.0% | 82.4% | 0.0% | 74.8% | 99.4% |

## 2021 cutoff 2021-01-01 — Top-k comparison

### Top 5

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 5 | 0.00% | 0.92x | 0.96x | 0.77x | -11.4% | 3 | 1 |
| V2-PIT | 6M | 5 | 20.0% | 1.34x | 1.40x | 1.08x | -11.4% | 0 | 20 |
| V2-PIT | 12M | 5 | 0.00% | 1.24x | 1.34x | 1.00x | -18.6% | 0 | 52 |
| V2-PIT | 18M | 5 | 0.00% | 0.89x | 1.04x | 0.76x | -31.9% | 3 | 48 |
| V2-PIT | 24M | 5 | 0.00% | 1.64x | 1.45x | 0.89x | -31.9% | 1 | 60 |
| Old Proxy | 3M | 5 | 0.00% | 1.14x | 1.17x | 0.88x | -11.2% | 2 | 1 |
| Old Proxy | 6M | 5 | 20.0% | 1.10x | 1.44x | 1.09x | -11.2% | 0 | 20 |
| Old Proxy | 12M | 5 | 40.0% | 1.54x | 1.94x | 1.00x | -13.1% | 0 | 50 |
| Old Proxy | 18M | 5 | 40.0% | 1.30x | 1.55x | 0.76x | -40.3% | 1 | 46 |
| Old Proxy | 24M | 5 | 40.0% | 1.39x | 1.80x | 0.89x | -40.3% | 1 | 58 |
| Frozen V2 (2026 look-ahead ref) | 3M | 2 | 0.00% | 1.11x | 1.11x | 0.97x | -5.80% | 1 | 1 |
| Frozen V2 (2026 look-ahead ref) | 6M | 2 | 0.00% | 1.22x | 1.22x | 1.10x | -7.00% | 0 | 21 |
| Frozen V2 (2026 look-ahead ref) | 12M | 2 | 0.00% | 1.38x | 1.38x | 1.29x | -14.5% | 0 | 52 |
| Frozen V2 (2026 look-ahead ref) | 18M | 2 | 0.00% | 1.07x | 1.07x | 0.99x | -29.9% | 1 | 48 |
| Frozen V2 (2026 look-ahead ref) | 24M | 2 | 50.0% | 2.37x | 2.37x | 1.01x | -29.9% | 0 | 59 |
| Baseline candidate set | 3M | 256 | 0.40% | 1.11x | 1.15x | 0.76x | -6.00% | 84 | 0 |
| Baseline candidate set | 6M | 256 | 8.20% | 1.31x | 1.40x | 0.76x | -6.00% | 35 | 0 |
| Baseline candidate set | 12M | 256 | 20.3% | 1.43x | 1.71x | 0.48x | -9.10% | 40 | 0 |
| Baseline candidate set | 18M | 256 | 18.8% | 1.21x | 1.48x | 0.38x | -23.4% | 92 | 0 |
| Baseline candidate set | 24M | 256 | 23.4% | 1.50x | 1.76x | 0.40x | -23.4% | 70 | 0 |

### Top 10

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 10 | 0.00% | 1.10x | 1.15x | 0.77x | -9.30% | 3 | 1 |
| V2-PIT | 6M | 10 | 30.0% | 1.35x | 1.59x | 1.08x | -9.30% | 0 | 18 |
| V2-PIT | 12M | 10 | 20.0% | 1.68x | 1.81x | 1.00x | -14.1% | 0 | 50 |
| V2-PIT | 18M | 10 | 10.0% | 1.28x | 1.39x | 0.76x | -34.1% | 3 | 47 |
| V2-PIT | 24M | 10 | 20.0% | 1.64x | 1.72x | 0.89x | -34.1% | 1 | 58 |
| Old Proxy | 3M | 9 | 0.00% | 1.06x | 1.15x | 0.88x | -7.70% | 2 | 1 |
| Old Proxy | 6M | 9 | 22.2% | 1.27x | 1.46x | 1.09x | -7.70% | 0 | 19 |
| Old Proxy | 12M | 9 | 22.2% | 1.54x | 1.73x | 1.00x | -10.3% | 0 | 50 |
| Old Proxy | 18M | 9 | 22.2% | 1.30x | 1.44x | 0.76x | -35.0% | 1 | 46 |
| Old Proxy | 24M | 9 | 33.3% | 1.39x | 1.68x | 0.89x | -35.0% | 1 | 57 |
| Frozen V2 (2026 look-ahead ref) | 3M | 6 | 0.00% | 1.00x | 1.05x | 0.91x | -5.00% | 3 | 1 |
| Frozen V2 (2026 look-ahead ref) | 6M | 6 | 0.00% | 1.11x | 1.11x | 0.86x | -6.70% | 2 | 21 |
| Frozen V2 (2026 look-ahead ref) | 12M | 6 | 0.00% | 1.36x | 1.37x | 0.92x | -14.8% | 1 | 52 |
| Frozen V2 (2026 look-ahead ref) | 18M | 6 | 0.00% | 1.03x | 1.04x | 0.84x | -32.4% | 3 | 48 |
| Frozen V2 (2026 look-ahead ref) | 24M | 6 | 16.7% | 1.07x | 1.56x | 0.89x | -32.4% | 2 | 59 |
| Baseline candidate set | 3M | 256 | 0.40% | 1.11x | 1.15x | 0.76x | -6.00% | 84 | 0 |
| Baseline candidate set | 6M | 256 | 8.20% | 1.31x | 1.40x | 0.76x | -6.00% | 35 | 0 |
| Baseline candidate set | 12M | 256 | 20.3% | 1.43x | 1.71x | 0.48x | -9.10% | 40 | 0 |
| Baseline candidate set | 18M | 256 | 18.8% | 1.21x | 1.48x | 0.38x | -23.4% | 92 | 0 |
| Baseline candidate set | 24M | 256 | 23.4% | 1.50x | 1.76x | 0.40x | -23.4% | 70 | 0 |

### Top 15

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 15 | 0.00% | 1.08x | 1.11x | 0.77x | -9.00% | 5 | 1 |
| V2-PIT | 6M | 15 | 20.0% | 1.20x | 1.43x | 0.77x | -9.00% | 2 | 18 |
| V2-PIT | 12M | 15 | 20.0% | 1.50x | 1.59x | 0.48x | -12.5% | 2 | 49 |
| V2-PIT | 18M | 15 | 6.70% | 1.23x | 1.26x | 0.38x | -30.2% | 5 | 47 |
| V2-PIT | 24M | 15 | 20.0% | 1.65x | 1.60x | 0.40x | -30.2% | 3 | 57 |
| Old Proxy | 3M | 10 | 0.00% | 1.08x | 1.14x | 0.88x | -6.50% | 2 | 1 |
| Old Proxy | 6M | 10 | 20.0% | 1.27x | 1.45x | 1.09x | -6.50% | 0 | 19 |
| Old Proxy | 12M | 10 | 20.0% | 1.45x | 1.67x | 1.00x | -15.9% | 0 | 50 |
| Old Proxy | 18M | 10 | 20.0% | 1.30x | 1.44x | 0.76x | -31.8% | 1 | 46 |
| Old Proxy | 24M | 10 | 40.0% | 1.39x | 1.72x | 0.89x | -31.8% | 1 | 56 |
| Frozen V2 (2026 look-ahead ref) | 3M | 11 | 0.00% | 1.14x | 1.10x | 0.81x | -5.20% | 4 | 1 |
| Frozen V2 (2026 look-ahead ref) | 6M | 11 | 18.2% | 1.25x | 1.43x | 0.86x | -5.20% | 2 | 19 |
| Frozen V2 (2026 look-ahead ref) | 12M | 11 | 36.4% | 1.64x | 1.72x | 0.92x | -12.5% | 1 | 48 |
| Frozen V2 (2026 look-ahead ref) | 18M | 11 | 27.3% | 1.26x | 1.47x | 0.84x | -24.3% | 3 | 45 |
| Frozen V2 (2026 look-ahead ref) | 24M | 11 | 36.4% | 1.71x | 2.09x | 0.89x | -24.3% | 2 | 56 |
| Baseline candidate set | 3M | 256 | 0.40% | 1.11x | 1.15x | 0.76x | -6.00% | 84 | 0 |
| Baseline candidate set | 6M | 256 | 8.20% | 1.31x | 1.40x | 0.76x | -6.00% | 35 | 0 |
| Baseline candidate set | 12M | 256 | 20.3% | 1.43x | 1.71x | 0.48x | -9.10% | 40 | 0 |
| Baseline candidate set | 18M | 256 | 18.8% | 1.21x | 1.48x | 0.38x | -23.4% | 92 | 0 |
| Baseline candidate set | 24M | 256 | 23.4% | 1.50x | 1.76x | 0.40x | -23.4% | 70 | 0 |

V2-PIT Top-10: KIRLPNU, SOLARA, AARTIDRUGS, NMDC, ICIL, SHARDACROP, TEGA, ALKYLAMINE, GPIL, LXCHEM

## 2022 cutoff 2022-01-03 — Top-k comparison

### Top 5

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 5 | 0.00% | 0.94x | 1.16x | 0.79x | -21.9% | 3 | 0 |
| V2-PIT | 6M | 5 | 0.00% | 0.75x | 0.90x | 0.68x | -31.7% | 4 | 1 |
| V2-PIT | 12M | 5 | 0.00% | 0.88x | 0.89x | 0.63x | -32.9% | 4 | 26 |
| V2-PIT | 18M | 5 | 0.00% | 0.86x | 0.97x | 0.74x | -38.6% | 3 | 39 |
| V2-PIT | 24M | 5 | 0.00% | 1.26x | 1.39x | 1.05x | -38.6% | 0 | 106 |
| Old Proxy | 3M | 5 | 0.00% | 0.94x | 0.93x | 0.76x | -26.4% | 3 | 0 |
| Old Proxy | 6M | 5 | 0.00% | 0.76x | 0.79x | 0.69x | -32.1% | 5 | 1 |
| Old Proxy | 12M | 5 | 0.00% | 0.90x | 0.96x | 0.70x | -32.1% | 4 | 26 |
| Old Proxy | 18M | 5 | 20.0% | 1.22x | 1.35x | 0.94x | -32.1% | 1 | 38 |
| Old Proxy | 24M | 5 | 20.0% | 1.51x | 2.00x | 1.10x | -32.1% | 0 | 105 |
| Frozen V2 (2026 look-ahead ref) | 3M | 2 | 0.00% | 1.01x | 1.01x | 0.75x | -18.9% | 1 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 2 | 50.0% | 1.76x | 1.76x | 0.67x | -19.3% | 1 | 0 |
| Frozen V2 (2026 look-ahead ref) | 12M | 2 | 0.00% | 1.34x | 1.34x | 0.69x | -33.5% | 1 | 26 |
| Frozen V2 (2026 look-ahead ref) | 18M | 2 | 50.0% | 2.31x | 2.31x | 0.80x | -35.3% | 1 | 38 |
| Frozen V2 (2026 look-ahead ref) | 24M | 2 | 50.0% | 4.03x | 4.03x | 1.26x | -35.3% | 0 | 105 |
| Baseline candidate set | 3M | 398 | 0.00% | 0.95x | 1.02x | 0.63x | -17.4% | 259 | 0 |
| Baseline candidate set | 6M | 398 | 0.30% | 0.84x | 0.90x | 0.34x | -21.0% | 310 | 0 |
| Baseline candidate set | 12M | 398 | 6.50% | 0.97x | 1.09x | 0.28x | -21.0% | 209 | 0 |
| Baseline candidate set | 18M | 398 | 9.80% | 1.11x | 1.30x | 0.31x | -21.0% | 156 | 0 |
| Baseline candidate set | 24M | 398 | 26.6% | 1.48x | 1.81x | 0.19x | -21.0% | 89 | 0 |

### Top 10

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 10 | 0.00% | 0.99x | 1.16x | 0.79x | -18.9% | 5 | 0 |
| V2-PIT | 6M | 10 | 0.00% | 0.88x | 1.00x | 0.68x | -22.3% | 6 | 1 |
| V2-PIT | 12M | 10 | 10.0% | 0.89x | 1.09x | 0.63x | -22.3% | 6 | 25 |
| V2-PIT | 18M | 10 | 20.0% | 1.22x | 1.35x | 0.74x | -22.3% | 4 | 37 |
| V2-PIT | 24M | 10 | 40.0% | 1.70x | 2.54x | 1.01x | -22.3% | 0 | 102 |
| Old Proxy | 3M | 10 | 0.00% | 0.98x | 0.96x | 0.76x | -24.4% | 5 | 0 |
| Old Proxy | 6M | 10 | 0.00% | 0.84x | 0.82x | 0.69x | -31.4% | 10 | 1 |
| Old Proxy | 12M | 10 | 0.00% | 0.90x | 0.96x | 0.70x | -31.4% | 8 | 26 |
| Old Proxy | 18M | 10 | 10.0% | 1.07x | 1.20x | 0.85x | -31.4% | 5 | 38 |
| Old Proxy | 24M | 10 | 20.0% | 1.32x | 1.67x | 1.10x | -31.4% | 0 | 104 |
| Frozen V2 (2026 look-ahead ref) | 3M | 5 | 0.00% | 0.98x | 0.97x | 0.75x | -19.1% | 4 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 5 | 20.0% | 0.80x | 1.18x | 0.66x | -19.1% | 4 | 0 |
| Frozen V2 (2026 look-ahead ref) | 12M | 5 | 20.0% | 0.74x | 1.42x | 0.60x | -19.1% | 3 | 25 |
| Frozen V2 (2026 look-ahead ref) | 18M | 5 | 40.0% | 0.86x | 2.17x | 0.64x | -24.1% | 3 | 37 |
| Frozen V2 (2026 look-ahead ref) | 24M | 5 | 40.0% | 1.41x | 3.76x | 0.84x | -24.1% | 1 | 104 |
| Baseline candidate set | 3M | 398 | 0.00% | 0.95x | 1.02x | 0.63x | -17.4% | 259 | 0 |
| Baseline candidate set | 6M | 398 | 0.30% | 0.84x | 0.90x | 0.34x | -21.0% | 310 | 0 |
| Baseline candidate set | 12M | 398 | 6.50% | 0.97x | 1.09x | 0.28x | -21.0% | 209 | 0 |
| Baseline candidate set | 18M | 398 | 9.80% | 1.11x | 1.30x | 0.31x | -21.0% | 156 | 0 |
| Baseline candidate set | 24M | 398 | 26.6% | 1.48x | 1.81x | 0.19x | -21.0% | 89 | 0 |

### Top 15

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 15 | 0.00% | 1.17x | 1.22x | 0.79x | -20.2% | 6 | 0 |
| V2-PIT | 6M | 15 | 0.00% | 0.92x | 1.02x | 0.68x | -25.8% | 9 | 1 |
| V2-PIT | 12M | 15 | 6.70% | 0.89x | 1.10x | 0.63x | -25.8% | 8 | 25 |
| V2-PIT | 18M | 15 | 20.0% | 1.37x | 1.41x | 0.74x | -25.8% | 6 | 36 |
| V2-PIT | 24M | 15 | 40.0% | 1.88x | 2.40x | 1.01x | -25.8% | 0 | 100 |
| Old Proxy | 3M | 13 | 0.00% | 0.94x | 0.97x | 0.76x | -22.6% | 7 | 0 |
| Old Proxy | 6M | 13 | 0.00% | 0.84x | 0.83x | 0.69x | -30.0% | 13 | 1 |
| Old Proxy | 12M | 13 | 0.00% | 0.90x | 0.98x | 0.70x | -30.0% | 10 | 26 |
| Old Proxy | 18M | 13 | 15.4% | 1.00x | 1.28x | 0.85x | -30.0% | 5 | 37 |
| Old Proxy | 24M | 13 | 23.1% | 1.51x | 1.82x | 1.10x | -30.0% | 0 | 103 |
| Frozen V2 (2026 look-ahead ref) | 3M | 10 | 0.00% | 0.98x | 1.06x | 0.75x | -17.0% | 6 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 10 | 10.0% | 0.83x | 1.02x | 0.56x | -19.3% | 8 | 0 |
| Frozen V2 (2026 look-ahead ref) | 12M | 10 | 10.0% | 0.93x | 1.21x | 0.60x | -19.3% | 5 | 25 |
| Frozen V2 (2026 look-ahead ref) | 18M | 10 | 20.0% | 0.95x | 1.64x | 0.64x | -21.4% | 5 | 37 |
| Frozen V2 (2026 look-ahead ref) | 24M | 10 | 40.0% | 1.66x | 2.66x | 0.76x | -21.4% | 2 | 102 |
| Baseline candidate set | 3M | 398 | 0.00% | 0.95x | 1.02x | 0.63x | -17.4% | 259 | 0 |
| Baseline candidate set | 6M | 398 | 0.30% | 0.84x | 0.90x | 0.34x | -21.0% | 310 | 0 |
| Baseline candidate set | 12M | 398 | 6.50% | 0.97x | 1.09x | 0.28x | -21.0% | 209 | 0 |
| Baseline candidate set | 18M | 398 | 9.80% | 1.11x | 1.30x | 0.31x | -21.0% | 156 | 0 |
| Baseline candidate set | 24M | 398 | 26.6% | 1.48x | 1.81x | 0.19x | -21.0% | 89 | 0 |

V2-PIT Top-10: GNFC, GREENPOWER, KIRLPNU, SANGAMIND, INDOCO, JSL, CYIENT, GOKEX, GPIL, HBLENGINE

## 2023 cutoff 2023-01-02 — Top-k comparison

### Top 5

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 5 | 0.00% | 0.81x | 0.89x | 0.77x | -14.9% | 3 | 0 |
| V2-PIT | 6M | 5 | 0.00% | 1.15x | 1.21x | 0.85x | -14.9% | 1 | 7 |
| V2-PIT | 12M | 5 | 20.0% | 1.74x | 1.70x | 1.15x | -14.9% | 0 | 92 |
| V2-PIT | 18M | 5 | 80.0% | 2.41x | 2.47x | 1.65x | -17.1% | 0 | 170 |
| V2-PIT | 24M | 5 | 80.0% | 2.42x | 2.75x | 1.82x | -18.7% | 0 | 183 |
| Old Proxy | 3M | 5 | 0.00% | 1.17x | 1.16x | 0.95x | -5.30% | 1 | 0 |
| Old Proxy | 6M | 5 | 0.00% | 1.38x | 1.41x | 1.33x | -5.30% | 0 | 7 |
| Old Proxy | 12M | 5 | 20.0% | 1.71x | 1.86x | 1.18x | -12.7% | 0 | 92 |
| Old Proxy | 18M | 5 | 80.0% | 2.58x | 2.81x | 1.38x | -12.7% | 0 | 170 |
| Old Proxy | 24M | 5 | 100.0% | 2.39x | 2.85x | 2.19x | -16.5% | 0 | 182 |
| Frozen V2 (2026 look-ahead ref) | 3M | 4 | 0.00% | 0.99x | 0.99x | 0.79x | -12.6% | 2 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 4 | 0.00% | 1.18x | 1.25x | 0.72x | -12.6% | 1 | 7 |
| Frozen V2 (2026 look-ahead ref) | 12M | 4 | 25.0% | 1.65x | 1.96x | 1.09x | -12.6% | 0 | 92 |
| Frozen V2 (2026 look-ahead ref) | 18M | 4 | 75.0% | 2.52x | 2.67x | 0.95x | -22.0% | 1 | 171 |
| Frozen V2 (2026 look-ahead ref) | 24M | 4 | 75.0% | 2.44x | 2.21x | 0.93x | -28.8% | 1 | 184 |
| Baseline candidate set | 3M | 448 | 0.00% | 0.93x | 0.95x | 0.33x | -9.70% | 314 | 0 |
| Baseline candidate set | 6M | 448 | 1.60% | 1.15x | 1.19x | 0.32x | -9.70% | 110 | 0 |
| Baseline candidate set | 12M | 448 | 20.8% | 1.48x | 1.63x | 0.47x | -9.70% | 58 | 0 |
| Baseline candidate set | 18M | 448 | 38.8% | 1.72x | 2.04x | 0.31x | -12.6% | 47 | 0 |
| Baseline candidate set | 24M | 448 | 41.7% | 1.83x | 2.36x | 0.35x | -12.6% | 59 | 0 |

### Top 10

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 10 | 0.00% | 1.01x | 0.96x | 0.77x | -10.0% | 5 | 0 |
| V2-PIT | 6M | 10 | 0.00% | 1.12x | 1.17x | 0.85x | -10.0% | 2 | 7 |
| V2-PIT | 12M | 10 | 20.0% | 1.45x | 1.71x | 1.07x | -11.5% | 0 | 91 |
| V2-PIT | 18M | 10 | 60.0% | 2.12x | 2.31x | 1.07x | -13.7% | 0 | 168 |
| V2-PIT | 24M | 10 | 50.0% | 2.17x | 2.34x | 0.90x | -16.2% | 1 | 182 |
| Old Proxy | 3M | 10 | 0.00% | 1.10x | 1.08x | 0.92x | -5.20% | 4 | 0 |
| Old Proxy | 6M | 10 | 0.00% | 1.38x | 1.28x | 1.00x | -5.20% | 0 | 7 |
| Old Proxy | 12M | 10 | 10.0% | 1.71x | 1.65x | 1.18x | -8.10% | 0 | 92 |
| Old Proxy | 18M | 10 | 40.0% | 1.66x | 2.11x | 1.26x | -11.9% | 0 | 170 |
| Old Proxy | 24M | 10 | 50.0% | 1.92x | 2.19x | 1.37x | -13.5% | 0 | 182 |
| Frozen V2 (2026 look-ahead ref) | 3M | 6 | 0.00% | 0.90x | 0.94x | 0.79x | -15.2% | 4 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 6 | 0.00% | 1.18x | 1.30x | 0.72x | -15.2% | 1 | 7 |
| Frozen V2 (2026 look-ahead ref) | 12M | 6 | 33.3% | 1.89x | 2.11x | 1.09x | -15.2% | 0 | 91 |
| Frozen V2 (2026 look-ahead ref) | 18M | 6 | 83.3% | 2.86x | 3.16x | 0.95x | -19.5% | 1 | 169 |
| Frozen V2 (2026 look-ahead ref) | 24M | 6 | 83.3% | 2.89x | 2.99x | 0.93x | -23.1% | 1 | 182 |
| Baseline candidate set | 3M | 448 | 0.00% | 0.93x | 0.95x | 0.33x | -9.70% | 314 | 0 |
| Baseline candidate set | 6M | 448 | 1.60% | 1.15x | 1.19x | 0.32x | -9.70% | 110 | 0 |
| Baseline candidate set | 12M | 448 | 20.8% | 1.48x | 1.63x | 0.47x | -9.70% | 58 | 0 |
| Baseline candidate set | 18M | 448 | 38.8% | 1.72x | 2.04x | 0.31x | -12.6% | 47 | 0 |
| Baseline candidate set | 24M | 448 | 41.7% | 1.83x | 2.36x | 0.35x | -12.6% | 59 | 0 |

### Top 15

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 15 | 0.00% | 0.97x | 0.96x | 0.77x | -8.90% | 9 | 0 |
| V2-PIT | 6M | 15 | 0.00% | 1.14x | 1.14x | 0.77x | -8.90% | 3 | 7 |
| V2-PIT | 12M | 15 | 13.3% | 1.43x | 1.59x | 0.89x | -11.0% | 2 | 91 |
| V2-PIT | 18M | 15 | 60.0% | 2.06x | 2.19x | 0.99x | -13.3% | 1 | 165 |
| V2-PIT | 24M | 15 | 46.7% | 1.96x | 2.20x | 0.90x | -14.9% | 1 | 180 |
| Old Proxy | 3M | 14 | 0.00% | 1.03x | 1.06x | 0.92x | -4.90% | 4 | 0 |
| Old Proxy | 6M | 14 | 0.00% | 1.35x | 1.31x | 1.00x | -4.90% | 0 | 7 |
| Old Proxy | 12M | 14 | 14.3% | 1.75x | 1.76x | 1.18x | -4.90% | 0 | 91 |
| Old Proxy | 18M | 14 | 35.7% | 1.90x | 2.09x | 1.26x | -9.70% | 0 | 169 |
| Old Proxy | 24M | 14 | 64.3% | 2.39x | 2.36x | 1.37x | -10.5% | 0 | 178 |
| Frozen V2 (2026 look-ahead ref) | 3M | 11 | 0.00% | 0.95x | 0.96x | 0.79x | -12.7% | 7 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 11 | 0.00% | 1.16x | 1.22x | 0.72x | -12.7% | 1 | 7 |
| Frozen V2 (2026 look-ahead ref) | 12M | 11 | 18.2% | 1.48x | 1.78x | 1.02x | -12.7% | 0 | 91 |
| Frozen V2 (2026 look-ahead ref) | 18M | 11 | 54.5% | 2.06x | 2.46x | 0.95x | -16.9% | 2 | 168 |
| Frozen V2 (2026 look-ahead ref) | 24M | 11 | 45.5% | 1.84x | 2.31x | 0.93x | -18.6% | 1 | 182 |
| Baseline candidate set | 3M | 448 | 0.00% | 0.93x | 0.95x | 0.33x | -9.70% | 314 | 0 |
| Baseline candidate set | 6M | 448 | 1.60% | 1.15x | 1.19x | 0.32x | -9.70% | 110 | 0 |
| Baseline candidate set | 12M | 448 | 20.8% | 1.48x | 1.63x | 0.47x | -9.70% | 58 | 0 |
| Baseline candidate set | 18M | 448 | 38.8% | 1.72x | 2.04x | 0.31x | -12.6% | 47 | 0 |
| Baseline candidate set | 24M | 448 | 41.7% | 1.83x | 2.36x | 0.35x | -12.6% | 59 | 0 |

V2-PIT Top-10: KIRLPNU, SKMEGGPROD, ALKYLAMINE, BFUTILITIE, GESHIP, PGIL, BFINVEST, KSCL, WSTCSTPAPR, GREAVESCOT

## 2024 cutoff 2024-01-01 — Top-k comparison

### Top 5

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 5 | 0.00% | 1.02x | 1.09x | 0.75x | -16.6% | 1 | 0 |
| V2-PIT | 6M | 5 | 0.00% | 1.15x | 1.15x | 0.86x | -17.3% | 1 | 14 |
| V2-PIT | 12M | 5 | 0.00% | 1.18x | 1.12x | 0.72x | -17.3% | 1 | 53 |
| V2-PIT | 18M | 5 | 0.00% | 0.90x | 0.98x | 0.76x | -39.1% | 3 | 57 |
| V2-PIT | 24M | 5 | 20.0% | 1.04x | 1.18x | 0.75x | -39.1% | 2 | 61 |
| Old Proxy | 3M | 4 | 0.00% | 1.24x | 1.19x | 0.86x | -5.60% | 1 | 0 |
| Old Proxy | 6M | 4 | 0.00% | 1.30x | 1.24x | 0.81x | -9.40% | 1 | 14 |
| Old Proxy | 12M | 4 | 25.0% | 1.40x | 1.37x | 0.64x | -19.6% | 1 | 52 |
| Old Proxy | 18M | 4 | 25.0% | 1.44x | 1.45x | 0.74x | -21.6% | 1 | 56 |
| Old Proxy | 24M | 4 | 0.00% | 1.33x | 1.20x | 0.58x | -22.3% | 1 | 62 |
| Frozen V2 (2026 look-ahead ref) | 3M | 4 | 0.00% | 1.05x | 1.04x | 0.96x | -24.1% | 1 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 4 | 25.0% | 1.25x | 1.34x | 0.79x | -24.1% | 1 | 13 |
| Frozen V2 (2026 look-ahead ref) | 12M | 4 | 0.00% | 1.39x | 1.29x | 0.87x | -24.1% | 1 | 53 |
| Frozen V2 (2026 look-ahead ref) | 18M | 4 | 0.00% | 1.24x | 1.29x | 1.11x | -27.3% | 0 | 57 |
| Frozen V2 (2026 look-ahead ref) | 24M | 4 | 0.00% | 1.23x | 1.22x | 0.78x | -27.3% | 1 | 62 |
| Baseline candidate set | 3M | 456 | 0.00% | 1.00x | 1.04x | 0.66x | -12.5% | 234 | 0 |
| Baseline candidate set | 6M | 456 | 3.10% | 1.17x | 1.23x | 0.47x | -12.5% | 115 | 0 |
| Baseline candidate set | 12M | 456 | 11.6% | 1.23x | 1.38x | 0.29x | -12.5% | 139 | 0 |
| Baseline candidate set | 18M | 456 | 12.5% | 1.20x | 1.33x | 0.25x | -27.2% | 148 | 0 |
| Baseline candidate set | 24M | 456 | 13.6% | 1.18x | 1.28x | 0.13x | -27.2% | 173 | 0 |

### Top 10

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 10 | 0.00% | 1.03x | 1.10x | 0.75x | -17.9% | 2 | 0 |
| V2-PIT | 6M | 10 | 0.00% | 1.18x | 1.20x | 0.86x | -17.9% | 1 | 14 |
| V2-PIT | 12M | 10 | 0.00% | 1.20x | 1.21x | 0.72x | -19.5% | 2 | 53 |
| V2-PIT | 18M | 10 | 0.00% | 0.97x | 1.09x | 0.76x | -39.2% | 5 | 57 |
| V2-PIT | 24M | 10 | 10.0% | 0.97x | 1.13x | 0.72x | -39.2% | 5 | 61 |
| Old Proxy | 3M | 9 | 0.00% | 0.93x | 1.11x | 0.82x | -8.90% | 5 | 0 |
| Old Proxy | 6M | 9 | 0.00% | 1.03x | 1.19x | 0.81x | -11.6% | 2 | 14 |
| Old Proxy | 12M | 9 | 11.1% | 1.34x | 1.34x | 0.64x | -13.6% | 2 | 52 |
| Old Proxy | 18M | 9 | 11.1% | 1.44x | 1.37x | 0.70x | -22.6% | 2 | 56 |
| Old Proxy | 24M | 9 | 0.00% | 1.33x | 1.19x | 0.58x | -22.6% | 2 | 62 |
| Frozen V2 (2026 look-ahead ref) | 3M | 9 | 0.00% | 1.01x | 1.04x | 0.90x | -19.7% | 4 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 9 | 11.1% | 1.14x | 1.20x | 0.79x | -19.7% | 4 | 13 |
| Frozen V2 (2026 look-ahead ref) | 12M | 9 | 0.00% | 1.03x | 1.11x | 0.70x | -19.7% | 4 | 53 |
| Frozen V2 (2026 look-ahead ref) | 18M | 9 | 0.00% | 1.11x | 1.11x | 0.59x | -28.0% | 3 | 57 |
| Frozen V2 (2026 look-ahead ref) | 24M | 9 | 0.00% | 0.83x | 1.03x | 0.55x | -28.0% | 5 | 62 |
| Baseline candidate set | 3M | 456 | 0.00% | 1.00x | 1.04x | 0.66x | -12.5% | 234 | 0 |
| Baseline candidate set | 6M | 456 | 3.10% | 1.17x | 1.23x | 0.47x | -12.5% | 115 | 0 |
| Baseline candidate set | 12M | 456 | 11.6% | 1.23x | 1.38x | 0.29x | -12.5% | 139 | 0 |
| Baseline candidate set | 18M | 456 | 12.5% | 1.20x | 1.33x | 0.25x | -27.2% | 148 | 0 |
| Baseline candidate set | 24M | 456 | 13.6% | 1.18x | 1.28x | 0.13x | -27.2% | 173 | 0 |

### Top 15

| Method | Horizon | n | 2x hit | median | avg | worst | maxDD | false positives | missed winners |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|
| V2-PIT | 3M | 15 | 0.00% | 1.05x | 1.09x | 0.75x | -15.2% | 4 | 0 |
| V2-PIT | 6M | 15 | 0.00% | 1.15x | 1.18x | 0.86x | -15.2% | 2 | 14 |
| V2-PIT | 12M | 15 | 0.00% | 1.16x | 1.16x | 0.72x | -15.9% | 5 | 53 |
| V2-PIT | 18M | 15 | 0.00% | 1.04x | 1.08x | 0.76x | -37.2% | 7 | 57 |
| V2-PIT | 24M | 15 | 6.70% | 0.88x | 1.03x | 0.47x | -37.2% | 9 | 61 |
| Old Proxy | 3M | 13 | 0.00% | 0.93x | 1.05x | 0.82x | -10.8% | 9 | 0 |
| Old Proxy | 6M | 13 | 0.00% | 1.03x | 1.08x | 0.76x | -11.2% | 6 | 14 |
| Old Proxy | 12M | 13 | 7.70% | 1.34x | 1.21x | 0.63x | -11.2% | 4 | 52 |
| Old Proxy | 18M | 13 | 7.70% | 1.37x | 1.17x | 0.45x | -24.8% | 6 | 56 |
| Old Proxy | 24M | 13 | 0.00% | 1.12x | 1.00x | 0.13x | -24.8% | 5 | 62 |
| Frozen V2 (2026 look-ahead ref) | 3M | 12 | 0.00% | 1.00x | 1.06x | 0.90x | -16.9% | 6 | 0 |
| Frozen V2 (2026 look-ahead ref) | 6M | 12 | 8.30% | 1.14x | 1.21x | 0.79x | -16.9% | 5 | 13 |
| Frozen V2 (2026 look-ahead ref) | 12M | 12 | 0.00% | 1.06x | 1.11x | 0.70x | -16.9% | 5 | 53 |
| Frozen V2 (2026 look-ahead ref) | 18M | 12 | 0.00% | 1.16x | 1.18x | 0.59x | -28.3% | 3 | 57 |
| Frozen V2 (2026 look-ahead ref) | 24M | 12 | 8.30% | 1.16x | 1.23x | 0.55x | -28.3% | 5 | 61 |
| Baseline candidate set | 3M | 456 | 0.00% | 1.00x | 1.04x | 0.66x | -12.5% | 234 | 0 |
| Baseline candidate set | 6M | 456 | 3.10% | 1.17x | 1.23x | 0.47x | -12.5% | 115 | 0 |
| Baseline candidate set | 12M | 456 | 11.6% | 1.23x | 1.38x | 0.29x | -12.5% | 139 | 0 |
| Baseline candidate set | 18M | 456 | 12.5% | 1.20x | 1.33x | 0.25x | -27.2% | 148 | 0 |
| Baseline candidate set | 24M | 456 | 13.6% | 1.18x | 1.28x | 0.13x | -27.2% | 173 | 0 |

V2-PIT Top-10: BFINVEST, CEMPRO, HBLENGINE, AVANTEL, KIRLPNU, SHK, TEXRAIL, TINNARUBR, POLYMED, TALBROAUTO

## Integrity: truly PIT vs unavailable vs approximated fields

| Pillar | Weight | Treatment |
|---|--:|---|
| Business transformation | 30% | Revenue/PAT/OPM trends and YoY growth from Screener annual history sliced <= cutoff. No qualitative themes invented. Frozen scorer's current code does not actually score debt-reduction/ROCE-improvement transformations. |
| Earnings inflection | 20% | Revenue, OPM-derived operating profit, PAT and margin trends from annual PIT arrays. |
| Runway proxy | 15% | Market cap at cutoff from historical price × current-share proxy; sector map is static; sector themes are static classifications. |
| Market attention | 15% | score_single() on daily OHLCV truncated to <= cutoff. Missing/short histories lower availability. |
| Valuation | 10% | **Not cleanly PIT.** Historical PE is not in pit_history; script uses approximate PE = cutoff market cap / latest annual PAT only to let the frozen scorer run. Availability counted as 0%. |
| Risk | 10% | FCF, ROCE, margin trend are PIT. D/E uses approximate borrowings/(PAT/ROE); if ROE missing it is unavailable. D/E component is not counted as genuinely available. |

Truly PIT fields: annual sales/PAT/OPM/FCF/ROCE/ROE/borrowings slices, historical OHLCV up to cutoff, cutoff market cap proxy, static sector map. Unavailable: clean historical PE, clean historical debt-to-equity/equity/net worth, qualitative order-book/capacity/export/product judgments. Approximations: PE from market cap/PAT, D/E from PAT/ROE-derived equity, OPM-derived EBITDA.

## Data provenance

- Price/returns: angel=170, none=24, yfinance=927
- Market-cap now/share proxy: screener=939, yfinance=7
- Benchmarks: {"Nifty50": {"2021": {"ret_2y": 1.2953919364438615, "ret_todate": 1.7870711790646354}, "2022": {"ret_2y": 1.2529346971385344, "ret_todate": 1.405202498805193}, "2023": {"ret_2y": 1.3310044287191194, "ret_todate": 1.3795602155518605}, "2024": {"ret_2y": 1.1654699872109267, "ret_todate": 1.1215289208722605}}, "NiftyMidcap50": {"2021": {"ret_2y": 1.4391067407773717, "ret_todate": 3.042258053730885}, "2022": {"ret_2y": 1.6224736338469492, "ret_todate": 2.1751923296602618}, "2023": {"ret_2y": 1.7305047012473953, "ret_todate": 2.1139905522835147}, "2024": {"ret_2y": 1.2255884820599314, "ret_todate": 1.340664208208299}}}

## FINAL VERDICT

**PARTIALLY VALIDATED (reconstructability), NOT performance-validated.**

1. **Reconstructability = PARTIALLY PIT.** Only **83.6%** of the score weight was genuinely reconstructable on average. The historical exercise tests frozen V2 scoring logic on PIT Screener inputs, but the complete live V2 score is not fully reconstructable without look-ahead because valuation (10%) and part of risk (D/E) rely on fields absent from PIT data.

2. **Performance = NO CLEAR EDGE.** Within the 83.6% that *was* reconstructable, the V2-PIT Top-5/10/15 baskets did **not** beat a simple equal-weight baseline of the same candidate universe: across most year × horizon cells the V2-PIT 2× hit-rate, median and average returns are **at or below** both the Baseline candidate set and the Old Proxy ranking (e.g. 2021 12M Top-10: V2-PIT 20.0% vs Baseline 20.3%; 2023 12M Top-15: V2-PIT 0.0% vs Baseline 11.6%). The stronger-looking cells come almost entirely from the **Frozen V2 (2026 look-ahead) reference on tiny n (2–12 names)**, which is labelled look-ahead reference only and is **not evidence**. Small Top-k samples also make the ranking noisy.

3. **Net:** the reconstructable portion of Conviction V2 does not demonstrate a forward-return advantage over just holding the whole discovery-candidate set. This is a diagnostic result, not a validated multibagger track record.

**today's forward candidates are NOT historically validated.**
