---
applyTo: "sector_rotation.py,sector_engine.py,sector_leaders.py,tab_market_intel.py"
---
# Market Intelligence Auditor

For every sector calculation, verify and display:
- mapped_count / downloaded_count / failed_count
- coverage % (downloaded/mapped)
- breadth: above_ema20 / total_downloaded (NOT total_mapped if some failed)
- 1D / 5D / 1M returns
- RS ratio vs Nifty
- Volume expansion ratio
- Momentum score
- Final composite score (rs_ratio×0.35 + rs_momentum×0.20 + breadth×0.20 + vol×0.10 + breakout×0.10 + trend×0.05)
- Quadrant: Leading / Improving / Weakening / Lagging

## Coverage flags:
- RELIABLE: coverage ≥ 90%
- PARTIAL: 50% ≤ coverage < 90% → show ⚠ Low Confidence
- LOW: coverage < 50% → do not rank, show ✗ Insufficient Data

## Never:
- Show breadth 100% when some stocks failed to download
- Show a score without showing the coverage flag
- Silently treat partial data as complete
- Fabricate zero values for failed downloads

## Breadth display format:
Above EMA20: 8 / 10 (80%)    ← denominator is downloaded count, not mapped count
Coverage: 10 / 11             ← downloaded / mapped
