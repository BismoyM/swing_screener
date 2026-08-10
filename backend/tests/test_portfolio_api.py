import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_portfolio_trades():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/portfolio/trades")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


@pytest.mark.asyncio
async def test_portfolio_capital():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/portfolio/capital")
    assert r.status_code == 200
    data = r.json()
    assert "total_capital" in data
    assert "deployed_pct" in data


@pytest.mark.asyncio
async def test_portfolio_summary():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/portfolio")
    assert r.status_code == 200
    data = r.json()
    assert "open_trades_count" in data
