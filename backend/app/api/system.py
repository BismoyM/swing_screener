from typing import Any, Dict

from fastapi import APIRouter

from app.services.system_service import get_system_health

router = APIRouter(prefix='/v1/system', tags=['system'])


@router.get('/health')
async def system_health() -> Dict[str, Any]:
    return get_system_health()


@router.get('/info')
async def system_info() -> Dict[str, Any]:
    return {
        'version': '2.0.0',
        'v1_port': 8501,
        'v2_api_port': 8000,
        'v2_ui_port': 3000,
    }
