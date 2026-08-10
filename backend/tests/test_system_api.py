from starlette.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_system_health():
    response = client.get('/api/v1/system/health')
    assert response.status_code == 200
    data = response.json()
    assert 'overall' in data
    assert 'checks' in data


def test_system_info():
    response = client.get('/api/v1/system/info')
    assert response.status_code == 200
    data = response.json()
    assert 'version' in data
