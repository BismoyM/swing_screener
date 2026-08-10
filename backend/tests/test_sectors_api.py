import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_sectors_list():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/v1/sectors")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


@pytest.mark.asyncio
async def test_sector_leaders():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/v1/sectors/IT/leaders")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, dict)
    assert "leaders" in data


@pytest.mark.asyncio
async def test_sector_detail():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/v1/sectors/IT")
    assert r.status_code == 200
    data = r.json()
    assert "sector" in data
