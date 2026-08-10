import logging
from typing import Any, Dict, List

from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_paper_portfolio() -> Dict[str, Any]:
    try:
        from paper_engine import get_open_positions, get_portfolio_state, get_recent_exits

        port = get_portfolio_state()
        pos = get_open_positions()
        exits = get_recent_exits(limit=10)
        return {'portfolio': port, 'positions': pos, 'recent_exits': exits}
    except Exception as exc:
        logger.error('paper portfolio failed: %s', exc)
        return {'portfolio': {}, 'positions': [], 'recent_exits': []}


def get_paper_positions() -> List[Dict[str, Any]]:
    return list(get_paper_portfolio().get('positions', []))


def get_recent_paper_exits() -> List[Dict[str, Any]]:
    return list(get_paper_portfolio().get('recent_exits', []))
