import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_market_status():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/market/status")
    assert r.status_code == 200
    data = r.json()
    assert "status" in data
    assert "is_trading_hours" in data


@pytest.mark.asyncio
async def test_market_quote():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/market/quote/NIFTY")
    assert r.status_code == 200
    data = r.json()
    assert data["symbol"] == "NIFTY"
    assert "is_live" in data
