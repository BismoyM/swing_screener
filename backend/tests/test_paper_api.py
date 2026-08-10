from starlette.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_paper_portfolio():
    response = client.get('/api/v1/paper/portfolio')
    assert response.status_code == 200
    data = response.json()
    assert 'positions' in data


def test_paper_positions():
    response = client.get('/api/v1/paper/positions')
    assert response.status_code == 200
    assert isinstance(response.json(), list)
