import sys, time
sys.path.insert(0, '/Users/bismoy.maharana/Documents/Personal/swing_screener')
from sector_engine import compute_sector
from sector_rotation import SECTOR_STOCKS, SECTOR_INDICES, SECTOR_BASKETS
import yfinance as yf
import pandas as pd

ALL_SECTORS = list(SECTOR_INDICES.keys())
for s in SECTOR_STOCKS:
    if s not in ALL_SECTORS:
        ALL_SECTORS.append(s)

for sector in ALL_SECTORS:
    try:
        r = compute_sector(sector)
        print(f"\nSector: {sector}")
        print(f"  Mapped: {r.total_symbols}  Downloaded: {r.downloaded_symbols}/{r.total_symbols}  Coverage: {r.coverage_pct:.0f}%  {'✅' if r.coverage_ok else '⚠️ LOW'}")
        if r.failed_symbols:
            print(f"  Failed: {r.failed_symbols}")
        print(f"  Breadth: {r.breadth_pct:.0f}%  Vol: {r.vol_expansion:.2f}x  RS: {r.rs_ratio:.2f}  Mom: {r.rs_momentum:.2f}")
        print(f"  Returns: 1D={r.return_1d:+.2f}%  5D={r.return_5d:+.2f}%  1M={r.return_1m:+.2f}%")
        print(f"  Score: {r.score}  Quadrant: {r.quadrant}  Rank: {r.rank}")
        print(f"  Leaders: {len(r.leaders)}  Emerging: {len(r.emerging)}")
        for ldr in r.leaders[:3]:
            print(f"    {ldr.symbol}: RS={ldr.rs_score:.0f} Mom={ldr.momentum_score:.0f} Vol={ldr.vol_ratio:.2f}x ATH={ldr.near_52w_high} EMA={ldr.above_ema20}")
    except Exception as e:
        print(f"\nSector: {sector}  ERROR: {e}")
