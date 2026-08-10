from typing import Any, Dict, List

from fastapi import APIRouter

from app.services.alert_service import get_exit_signals, get_today_alerts

router = APIRouter(prefix='/alerts', tags=['alerts'])


@router.get('/today')
async def today_alerts() -> List[Dict[str, Any]]:
    result = get_today_alerts()
    return result if isinstance(result, list) else []


@router.get('/exits')
async def exit_alerts() -> List[Dict[str, Any]]:
    result = get_exit_signals()
    return result if isinstance(result, list) else []
