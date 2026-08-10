from typing import Any, Dict, List

from fastapi import APIRouter

from app.services.paper_service import get_paper_portfolio, get_paper_positions, get_recent_paper_exits

router = APIRouter(prefix='/paper', tags=['paper'])


@router.get('/portfolio')
async def paper_portfolio() -> Dict[str, Any]:
    payload = get_paper_portfolio()
    return payload if isinstance(payload, dict) else {'portfolio': {}, 'positions': [], 'recent_exits': []}


@router.get('/positions')
async def paper_positions() -> List[Dict[str, Any]]:
    return get_paper_positions()


@router.get('/exits')
async def paper_exits() -> List[Dict[str, Any]]:
    return get_recent_paper_exits()
