from fastapi import APIRouter
from app.services.screener_service import get_opportunities
from app.schemas.screener import ScreenerResponse, Opportunity
from datetime import datetime, timezone

router = APIRouter(prefix="/screener", tags=["screener"])


@router.get("", response_model=ScreenerResponse)
async def screener():
    raw = get_opportunities()
    opps = []
    for item in raw:
        try:
            opps.append(Opportunity(**{k: v for k, v in item.items() if k in Opportunity.model_fields}))
        except Exception:
            pass
    return ScreenerResponse(
        opportunities=opps,
        count=len(opps),
        scan_time=datetime.now(timezone.utc).isoformat(),
    )
