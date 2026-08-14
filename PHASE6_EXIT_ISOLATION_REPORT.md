# Phase 6 — Exit Isolation Comparison
Run date: 2026-08-12 13:04 IST
OOS period: 2025-01-01 → 2026-08-12
Symbols tested: 20

## Variants
- **A**: OUR EDGE entry (score cross-up >= 40) + OUR EXIT (stop / target_1 / force-close)
- **B**: OUR EDGE entry (same) + VIVEK EXIT (VEQ_Sell / VEQ_Close / force-close)
- **C**: VIVEK V1 reference (VEQ_BUY entry + VEQ_Sell / VEQ_Close exit)

## Results Summary

| Metric | A: EDGE+OUR | B: EDGE+VEQ | C: VIVEK V1 |
|---|---:|---:|---:|
| trade_count | 277 | 117 | 107 |
| win_rate | 53.1% | 37.6% | 33.6% |
| profit_factor | 1.64 | 1.02 | 1.00 |
| expectancy | ₹535 | ₹62 | ₹5 |
| net_pnl | ₹148,291 | ₹7,252 | ₹521 |
| max_drawdown | ₹-23,609 | ₹-88,840 | ₹-70,646 |
| avg_hold_days | 9.8 | 68.7 | 49.7 |

## Decision

VARIANT A WINS (OUR EDGE + OUR EXIT)

## What This Means
Variant A vs B isolates whether VIVEK's exit signals improve returns over a simple
stop/target approach on the same OUR EDGE entries.
Variant C is a reference: VIVEK plain BUY (not CONFIRMED_BUY) with VIVEK exits.

## Skipped Symbols
0 symbols skipped.
