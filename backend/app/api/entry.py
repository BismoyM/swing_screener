from typing import Any, Dict, List

from fastapi import APIRouter

from app.services.entry_service import get_entry_report, get_pretrade_report

router = APIRouter(prefix='/entry', tags=['entry'])


def _to_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _market_context(payload: Dict[str, Any]) -> Dict[str, Any]:
    market = payload.get('market') if isinstance(payload.get('market'), dict) else {}
    drawdown = payload.get('drawdown') if isinstance(payload.get('drawdown'), dict) else {}
    return {
        'regime': market.get('regime'),
        'action': payload.get('overall_signal') or payload.get('signal'),
        'slots_available': payload.get('new_slots'),
        'max_risk_per_trade': drawdown.get('size_multiplier'),
        'nifty_now': payload.get('nifty_now') if isinstance(payload.get('nifty_now'), dict) else {},
        'reasons': _to_list(payload.get('reasons')),
    }


@router.get('/report')
async def entry_report() -> Dict[str, Any]:
    payload = get_entry_report()
    return {
        'candidates': _to_list(payload.get('groups', {}).get('entry_ready') if isinstance(payload.get('groups'), dict) else []),
        'zones': _to_list(payload.get('opportunities')),
        'pretrade_checks': [],
        'market_context': _market_context(payload),
    }


@router.get('/pretrade/{symbol}')
async def entry_pretrade(symbol: str) -> Dict[str, Any]:
    result = get_pretrade_report(symbol)
    return result if isinstance(result, dict) else {}
