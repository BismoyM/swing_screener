from fastapi import APIRouter
from app.services.screener_service import get_opportunities
from app.schemas.screener import Opportunity
from typing import List

router = APIRouter(prefix="/entry", tags=["entry"])


@router.get("", response_model=List[Opportunity])
async def entry_signals():
    raw = get_opportunities()
    results = []
    for item in raw:
        try:
            results.append(Opportunity(**{k: v for k, v in item.items() if k in Opportunity.model_fields}))
        except Exception:
            pass
    return results
