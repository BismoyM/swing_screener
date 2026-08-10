from fastapi import APIRouter
from typing import List, Dict, Any
from app.services.portfolio_service import get_paper_trades

router = APIRouter(prefix="/paper", tags=["paper"])


@router.get("", response_model=List[Dict[str, Any]])
async def paper_trades():
    return get_paper_trades()
