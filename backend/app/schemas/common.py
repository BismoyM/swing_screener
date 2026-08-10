from __future__ import annotations
from typing import Optional, Generic, TypeVar
from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class DataFreshness(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source: str
    timestamp: Optional[str] = None
    age_seconds: Optional[int] = None
    is_live: bool
    confidence: str  # HIGH / MEDIUM / LOW / UNAVAILABLE


class APIResponse(BaseModel, Generic[T]):
    model_config = ConfigDict(populate_by_name=True)

    success: bool
    data: Optional[T] = None
    error: Optional[str] = None
    freshness: Optional[DataFreshness] = None
