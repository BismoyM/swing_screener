from starlette.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_alerts_exits():
    response = client.get('/api/v1/alerts/exits')
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_alerts_today():
    response = client.get('/api/v1/alerts/today')
    assert response.status_code == 200
    assert isinstance(response.json(), list)
