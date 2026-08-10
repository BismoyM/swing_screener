from typing import Any, Dict, List

from fastapi import APIRouter

from app.services.sector_service import (
    get_market_breadth,
    get_sector_detail,
    get_sector_heatmap,
    get_sector_leaders_by_sector,
    get_sector_rankings,
    get_sector_rotation,
)
from app.schemas.sector import SectorResult

router = APIRouter(prefix="/sectors", tags=["sectors"])
market_router = APIRouter(prefix="/market", tags=["market"])


@router.get("", response_model=List[SectorResult])
async def sectors() -> List[SectorResult]:
    raw = get_sector_rankings()
    results: List[SectorResult] = []
    for item in raw:
        try:
            payload = {
                'sector': item.get('name') or item.get('sector'),
                'rank': item.get('rank'),
                'score': item.get('score'),
                'quadrant': item.get('quadrant'),
                'breadth_above': 0,
                'breadth_total': 0,
                'breadth_pct': item.get('breadth') or 0.0,
                'coverage_flag': item.get('coverage_flag') or 'PARTIAL',
                'return_1d': item.get('trend_1d'),
                'return_5d': item.get('trend_5d'),
                'return_1m': item.get('trend_20d'),
                'rs_ratio': item.get('rs_ratio'),
                'volume_expansion': item.get('volume_ratio'),
                'leaders': [],
            }
            results.append(SectorResult(**payload))
        except Exception:
            continue
    return results


@router.get("/rotation", response_model=Dict[str, Any])
async def sector_rotation() -> Dict[str, Any]:
    return get_sector_rotation()


@router.get("/heatmap", response_model=Dict[str, Any])
async def sector_heatmap() -> Dict[str, Any]:
    return get_sector_heatmap()


@router.get("/{sector_name}/leaders", response_model=Dict[str, Any])
async def sector_leaders(sector_name: str) -> Dict[str, Any]:
    return get_sector_leaders_by_sector(sector_name)


@router.get("/{sector}", response_model=SectorResult)
async def sector_detail(sector: str) -> SectorResult:
    data = get_sector_detail(sector)
    payload = {
        'sector': data.get('sector') or sector,
        'rank': data.get('rank'),
        'score': data.get('score'),
        'quadrant': data.get('quadrant'),
        'breadth_above': 0,
        'breadth_total': 0,
        'breadth_pct': data.get('breadth') or 0.0,
        'coverage_flag': data.get('coverage_flag') or 'PARTIAL',
        'return_1d': data.get('trend_1d'),
        'return_5d': data.get('trend_5d'),
        'return_1m': data.get('trend_20d'),
        'rs_ratio': data.get('rs_ratio'),
        'volume_expansion': data.get('volume_ratio'),
        'leaders': [],
    }
    return SectorResult(**payload)


@market_router.get("/breadth", response_model=Dict[str, Any])
async def market_breadth() -> Dict[str, Any]:
    return get_market_breadth()
