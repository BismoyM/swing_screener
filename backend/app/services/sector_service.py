import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def _safe_int(value: Any) -> Optional[int]:
    try:
        if value is None:
            return None
        return int(value)
    except Exception:
        return None


def _coverage_label(flag: Any, unreliable: bool) -> str:
    text = str(flag or '').upper()
    if unreliable or '❌' in text or 'LOW' in text:
        return 'LOW'
    if '⚠' in text or 'PARTIAL' in text:
        return 'PARTIAL'
    return 'RELIABLE'


try:
    from sector_engine import get_cached_results, SectorResult as V1SectorResult  # type: ignore
except Exception as exc:  # pragma: no cover
    logger.warning('sector_engine import failed: %s', exc)
    get_cached_results = None  # type: ignore
    V1SectorResult = None  # type: ignore

try:
    from sector_leaders import get_sector_leaders as v1_get_sector_leaders  # type: ignore
except Exception as exc:  # pragma: no cover
    logger.warning('sector_leaders import failed: %s', exc)
    v1_get_sector_leaders = None  # type: ignore

try:
    from breadth import get_breadth_data as v1_get_breadth_data  # type: ignore
except Exception as exc:  # pragma: no cover
    logger.warning('breadth import failed: %s', exc)
    v1_get_breadth_data = None  # type: ignore

try:
    from regime import detect_regime as v1_detect_regime  # type: ignore
except Exception as exc:  # pragma: no cover
    logger.warning('regime import failed: %s', exc)
    v1_detect_regime = None  # type: ignore

try:
    from market_data import get_candles as v1_get_candles  # type: ignore
except Exception as exc:  # pragma: no cover
    logger.warning('market_data import failed: %s', exc)
    v1_get_candles = None  # type: ignore


_EMPTY_ROTATION = {
    'sectors': [],
    'top_gainers': [],
    'weak_sectors': [],
    'last_updated': None,
}

_EMPTY_LEADERS = {
    'sector': '',
    'leaders': [],
    'emerging': [],
    'volume_leaders': [],
}

_EMPTY_BREADTH = {
    'market_regime': 'UNKNOWN',
    'breadth_pct': None,
    'stocks_above_50dma': None,
    'vix': None,
    'vix_label': 'UNKNOWN',
    'distribution_days': None,
    'accumulation_days': None,
    'institutional_score': None,
}

_EMPTY_HEATMAP = {'cells': []}


def _get_sector_results() -> List[Dict[str, Any]]:
    if get_cached_results is None:
        return []
    try:
        results = get_cached_results() or []
        return results if isinstance(results, list) else []
    except Exception as exc:
        logger.error('get_cached_results failed: %s', exc)
        return []


def _format_sector_row(item: Dict[str, Any], prev_rank: Optional[int]) -> Dict[str, Any]:
    rank = _safe_int(item.get('rank'))
    score = _safe_float(item.get('score'))
    rank_change = prev_rank - rank if prev_rank is not None and rank is not None else None
    return {
        'name': str(item.get('name') or item.get('sector') or 'Unknown'),
        'score': score,
        'rs_ratio': _safe_float(item.get('rs_ratio')),
        'rs_momentum': _safe_float(item.get('rs_momentum')),
        'breadth': _safe_float(item.get('breadth_pct')),
        'volume_ratio': _safe_float(item.get('vol_expansion')),
        'breakout_pct': _safe_float(item.get('breakout_pct')),
        'trend_1d': _safe_float(item.get('return_1d')),
        'trend_5d': _safe_float(item.get('return_5d')),
        'trend_20d': _safe_float(item.get('return_1m')),
        'rank': rank,
        'prev_rank': prev_rank,
        'rank_change': rank_change,
        'quadrant': item.get('quadrant'),
        'coverage_flag': _coverage_label(item.get('coverage_flag'), bool(item.get('unreliable'))),
    }


def get_sector_rankings() -> List[Dict[str, Any]]:
    return get_sector_rotation().get('sectors', [])


def get_sector_rotation() -> Dict[str, Any]:
    try:
        rows = _get_sector_results()
        if not rows:
            return dict(_EMPTY_ROTATION)

        ranked_rows = [row for row in rows if _safe_int(row.get('rank')) is not None]
        ranked_rows.sort(key=lambda row: _safe_int(row.get('rank')) or 10 ** 6)
        prev_map: Dict[str, Optional[int]] = {}
        for index, row in enumerate(sorted(ranked_rows, key=lambda r: _safe_float(r.get('return_5d')) or float('-inf'), reverse=True), start=1):
            prev_map[str(row.get('name') or row.get('sector') or '')] = index

        sectors = [_format_sector_row(row, prev_map.get(str(row.get('name') or row.get('sector') or ''))) for row in ranked_rows]
        gainers = sorted(ranked_rows, key=lambda row: _safe_float(row.get('return_5d')) or float('-inf'), reverse=True)
        losers = sorted(ranked_rows, key=lambda row: _safe_float(row.get('return_5d')) or float('inf'))
        return {
            'sectors': sectors,
            'top_gainers': [str(row.get('name') or row.get('sector')) for row in gainers[:3] if row.get('name') or row.get('sector')],
            'weak_sectors': [str(row.get('name') or row.get('sector')) for row in losers[:3] if row.get('name') or row.get('sector')],
            'last_updated': _now_iso(),
        }
    except Exception as exc:
        logger.error('get_sector_rotation failed: %s', exc)
        return dict(_EMPTY_ROTATION)


def get_sector_detail(sector: str) -> Dict[str, Any]:
    sector_name = str(sector or '')
    for row in get_sector_rotation().get('sectors', []):
        if str(row.get('name')).lower() == sector_name.lower():
            detail = dict(row)
            detail['sector'] = detail.pop('name', sector_name)
            return detail
    return {'sector': sector_name}


def _leader_payload(row: Dict[str, Any], sector: str, leadership_rank: int) -> Dict[str, Any]:
    symbol = str(row.get('symbol') or '')
    return {
        'symbol': symbol,
        'sector': sector,
        'industry': sector,
        'sector_rank': _safe_int(row.get('sector_rank')),
        'momentum': _safe_float(row.get('momentum_score')),
        'rs': _safe_float(row.get('rs_score')),
        'breakout_status': 'NEW_HIGH' if row.get('near_52w_high') else 'BASE',
        'vol_expansion': _safe_float(row.get('vol_ratio')),
        'is_new_high': bool(row.get('near_52w_high')),
        'leadership_rank': leadership_rank,
    }


def get_sector_leaders(sector_name: Optional[str] = None) -> Any:
    if not sector_name:
        rotation = get_sector_rotation()
        first_sector = rotation.get('sectors', [{}])[0].get('name') if rotation.get('sectors') else ''
        return get_sector_leaders_by_sector(str(first_sector or ''))
    return get_sector_leaders_by_sector(str(sector_name))


def get_sector_leaders_by_sector(sector_name: str) -> Dict[str, Any]:
    payload = dict(_EMPTY_LEADERS)
    payload['sector'] = sector_name
    if not sector_name or v1_get_sector_leaders is None:
        return payload
    try:
        rows = v1_get_sector_leaders(sector_name, top_n=20) or []
        leaders = []
        emerging = []
        volume_rows = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            volume_rows.append(row)
            if row.get('is_leader'):
                leaders.append(row)
            elif row.get('is_emerging'):
                emerging.append(row)
        volume_rows.sort(key=lambda item: _safe_float(item.get('vol_ratio')) or float('-inf'), reverse=True)
        payload['leaders'] = [_leader_payload(row, sector_name, idx) for idx, row in enumerate(leaders[:5], start=1)]
        payload['emerging'] = [_leader_payload(row, sector_name, idx) for idx, row in enumerate(emerging[:5], start=1)]
        payload['volume_leaders'] = [_leader_payload(row, sector_name, idx) for idx, row in enumerate(volume_rows[:5], start=1)]
        return payload
    except Exception as exc:
        logger.error('get_sector_leaders_by_sector(%s) failed: %s', sector_name, exc)
        return payload


def _get_regime_label() -> str:
    if v1_detect_regime is None or v1_get_candles is None:
        return 'UNKNOWN'
    try:
        nifty_df = v1_get_candles('^NSEI', interval='1d', days=260)
        regime = v1_detect_regime(nifty_df) or {}
        return str(regime.get('label') or 'UNKNOWN')
    except Exception as exc:
        logger.error('regime detection failed: %s', exc)
        return 'UNKNOWN'


def get_market_breadth() -> Dict[str, Any]:
    try:
        breadth_data = v1_get_breadth_data() if v1_get_breadth_data is not None else {}
        breadth_data = breadth_data if isinstance(breadth_data, dict) else {}
        positive = _safe_int(breadth_data.get('positive_sectors'))
        total = _safe_int(breadth_data.get('total_sectors'))
        breadth_pct = round((float(positive) / float(total)) * 100.0, 1) if positive is not None and total else None
        institutional_score = _safe_int(breadth_data.get('breadth_score'))
        return {
            'market_regime': _get_regime_label(),
            'breadth_pct': breadth_pct,
            'stocks_above_50dma': positive,
            'vix': _safe_float(breadth_data.get('vix')),
            'vix_label': str(breadth_data.get('vix_label') or 'UNKNOWN'),
            'distribution_days': None,
            'accumulation_days': None,
            'institutional_score': institutional_score,
        }
    except Exception as exc:
        logger.error('get_market_breadth failed: %s', exc)
        return dict(_EMPTY_BREADTH)


def _score_to_color(score: Optional[float]) -> str:
    if score is None:
        return '#7C6EFA'
    if score >= 70:
        return '#00D4AA'
    if score >= 40:
        return '#FFB547'
    return '#FF4757'


def get_sector_heatmap() -> Dict[str, Any]:
    try:
        rotation = get_sector_rotation()
        cells = []
        for row in rotation.get('sectors', []):
            score = _safe_float(row.get('score'))
            cells.append({
                'sector': row.get('name'),
                'score': score,
                'change_1d': _safe_float(row.get('trend_1d')),
                'change_5d': _safe_float(row.get('trend_5d')),
                'change_20d': _safe_float(row.get('trend_20d')),
                'color': _score_to_color(score),
            })
        return {'cells': cells}
    except Exception as exc:
        logger.error('get_sector_heatmap failed: %s', exc)
        return dict(_EMPTY_HEATMAP)
