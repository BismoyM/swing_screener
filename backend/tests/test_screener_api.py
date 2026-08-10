from starlette.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_screener_opportunities():
    response = client.get('/api/v1/screener/opportunities')
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, dict)
    assert isinstance(data.get('opportunities'), list)


def test_screener_snapshot_age():
    response = client.get('/api/v1/screener/snapshot-age')
    assert response.status_code == 200
    data = response.json()
    assert 'age_minutes' in data
