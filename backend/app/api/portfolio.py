from fastapi import APIRouter
from typing import List, Dict, Any
from app.services.portfolio_service import get_open_trades, get_capital_allocation, get_holding_actions
from app.schemas.portfolio import OpenTrade, CapitalAllocation, HoldingAction

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


@router.get("/trades", response_model=List[OpenTrade])
async def open_trades():
    raw = get_open_trades()
    trades = []
    for i, item in enumerate(raw):
        try:
            item.setdefault("id", i + 1)
            item.setdefault("entry_price", 0.0)
            item.setdefault("stop_loss", 0.0)
            item.setdefault("shares", 0)
            trades.append(OpenTrade(**{k: v for k, v in item.items() if k in OpenTrade.model_fields}))
        except Exception:
            pass
    return trades


@router.get("/capital", response_model=CapitalAllocation)
async def capital_allocation():
    data = get_capital_allocation()
    return CapitalAllocation(
        total_capital=data.get("total_capital", 0.0),
        cash_available=data.get("cash_available", 0.0),
        deployed=data.get("deployed", 0.0),
        deployed_pct=data.get("deployed_pct", 0.0),
        max_risk_per_trade=data.get("max_risk_per_trade", 0.0),
        max_new_trades=data.get("max_new_trades", 0),
        open_risk_pct=data.get("open_risk_pct", 0.0),
    )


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


@router.get("", response_model=Dict[str, Any])
async def portfolio_summary():
    trades = get_open_trades()
    capital = get_capital_allocation()
    return {"open_trades_count": len(trades), "capital": capital}
