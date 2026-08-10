from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_entry_report_endpoint_returns_safe_shape(monkeypatch):
    def fake_report():
        return {
            'groups': {'entry_ready': [{'symbol': 'ABC'}]},
            'opportunities': [{'symbol': 'ABC'}],
            'overall_signal': 'GO',
            'new_slots': 2,
            'drawdown': {'size_multiplier': 1.0},
            'market': {'regime': 'BULL'},
        }

    monkeypatch.setattr('app.api.entry.get_entry_report', fake_report)
    response = client.get('/api/v1/entry/report')
    assert response.status_code == 200
    data = response.json()
    assert data['candidates'][0]['symbol'] == 'ABC'
    assert 'market_context' in data


def test_alerts_endpoints_return_lists(monkeypatch):
    monkeypatch.setattr('app.api.alerts.get_today_alerts', lambda: [{'symbol': 'XYZ'}])
    monkeypatch.setattr('app.api.alerts.get_exit_signals', lambda: [{'trade': {'symbol': 'XYZ'}, 'verdict': 'HOLD'}])
    assert client.get('/api/v1/alerts/today').json()[0]['symbol'] == 'XYZ'
    assert client.get('/api/v1/alerts/exits').json()[0]['trade']['symbol'] == 'XYZ'


def test_paper_portfolio_endpoint_returns_safe_defaults(monkeypatch):
    monkeypatch.setattr('app.api.paper.get_paper_portfolio', lambda: {'portfolio': {}, 'positions': [], 'recent_exits': []})
    response = client.get('/api/v1/paper/portfolio')
    assert response.status_code == 200
    assert response.json()['positions'] == []
