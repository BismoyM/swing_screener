import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_portfolio_trades():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/v1/portfolio/trades")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


@pytest.mark.asyncio
async def test_portfolio_capital():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/v1/portfolio/capital")
    assert r.status_code == 200
    data = r.json()
    assert "capital" in data
    assert "max_positions" in data


@pytest.mark.asyncio
async def test_portfolio_holdings():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/v1/portfolio/holdings")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    if data:
        assert "symbol" in data[0]
        assert "current_price" in data[0]


@pytest.mark.asyncio
async def test_portfolio_drawdown():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/v1/portfolio/drawdown")
    assert r.status_code == 200
    data = r.json()
    assert "drawdown_pct" in data
    assert "effective_risk" in data


@pytest.mark.asyncio
async def test_portfolio_summary():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/v1/portfolio/summary")
    assert r.status_code == 200
    data = r.json()
    assert "live_pnl" in data
