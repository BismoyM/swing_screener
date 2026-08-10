from fastapi import APIRouter
from typing import List
from app.services.sector_service import get_sector_rankings, get_sector_detail, get_sector_leaders
from app.schemas.sector import SectorResult, LeaderStock

router = APIRouter(prefix="/sectors", tags=["sectors"])


@router.get("", response_model=List[SectorResult])
async def sectors():
    raw = get_sector_rankings()
    results = []
    for item in raw:
        try:
            results.append(SectorResult(**{k: v for k, v in item.items() if k in SectorResult.model_fields}))
        except Exception:
            pass
    return results


@router.get("/leaders", response_model=List[LeaderStock])
async def sector_leaders():
    raw = get_sector_leaders()
    leaders = []
    for item in raw:
        try:
            leaders.append(LeaderStock(**{k: v for k, v in item.items() if k in LeaderStock.model_fields}))
        except Exception:
            pass
    return leaders


@router.get("/{sector}", response_model=SectorResult)
async def sector_detail(sector: str):
    data = get_sector_detail(sector)
    data.setdefault("sector", sector)
    return SectorResult(**{k: v for k, v in data.items() if k in SectorResult.model_fields})
