# Phase 5 — OUR Edge Trigger Comparison
Run date: 2026-08-12 13:03 IST
OOS period: 2025-01-01 → 2026-08-12
Symbols tested: 20

## What This Tests
OUR V1 fires a BUY whenever score >= 40 on any bar (if not already in a trade).
OUR EDGE fires only when the score just crossed up through 40 (prev_score < 40 AND curr_score >= 40).
Both use identical exit logic: stop from levels['stop'], target from levels['target_1'], or force-close.

## Results Summary

| Metric | OUR V1 | OUR EDGE |
|---|---:|---:|
| trade_count | 596 | 277 |
| win_rate | 60.9% | 53.1% |
| profit_factor | 1.39 | 1.64 |
| expectancy | ₹295 | ₹535 |
| net_pnl | ₹175,775 | ₹148,291 |
| max_drawdown | ₹-33,959 | ₹-23,609 |
| avg_hold_days | 8.9 | 9.8 |

## Decision

OUR EDGE PREFERRED

Reasoning: Edge trigger reduces noise — EDGE fires fewer, higher-quality entries.

## Skipped Symbols
0 symbols skipped: 
