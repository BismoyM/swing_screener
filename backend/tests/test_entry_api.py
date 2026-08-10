from starlette.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_entry_report():
    response = client.get('/api/v1/entry/report')
    assert response.status_code == 200
    data = response.json()
    assert 'candidates' in data
