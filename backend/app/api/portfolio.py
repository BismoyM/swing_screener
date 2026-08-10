from fastapi import APIRouter
from typing import List
from app.services.portfolio_service import (
    get_open_trades,
    get_capital_allocation,
    get_holding_actions,
    get_portfolio_summary,
    get_holdings,
    get_drawdown_stats,
)
from app.schemas.portfolio import (
    OpenTrade,
    CapitalAllocation,
    HoldingAction,
    PortfolioSummary,
    Holding,
    DrawdownStats,
)

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


@router.get("/trades", response_model=List[OpenTrade])
async def open_trades():
    return [OpenTrade(**item) for item in get_open_trades()]


@router.get("/capital", response_model=CapitalAllocation)
async def capital_allocation():
    return CapitalAllocation(**get_capital_allocation())


@router.get("/holdings", response_model=List[Holding])
async def holdings():
    return [Holding(**item) for item in get_holdings()]


@router.get("/drawdown", response_model=DrawdownStats)
async def drawdown():
    return DrawdownStats(**get_drawdown_stats())


@router.get("/actions", response_model=List[HoldingAction])
async def holding_actions():
    raw = get_holding_actions()
    actions = []
    for item in raw:
        try:
            actions.append(HoldingAction(**{k: v for k, v in item.items() if k in HoldingAction.model_fields}))
        except Exception:
            pass
    return actions


@router.get("/summary", response_model=PortfolioSummary)
async def portfolio_summary():
    return PortfolioSummary(**get_portfolio_summary())
