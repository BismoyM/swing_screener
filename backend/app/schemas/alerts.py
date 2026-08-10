from __future__ import annotations
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class Alert(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: Optional[str] = None
    symbol: str
    alert_type: str
    message: str
    severity: str = "INFO"  # INFO / WARNING / CRITICAL
    timestamp: Optional[str] = None
    acknowledged: bool = False


class AlertResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    alerts: List[Alert] = []
    count: int = 0
    critical_count: int = 0
    warning_count: int = 0
