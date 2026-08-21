"""Tests for the proactive Angel One token refresh (Fix #5).

The token used to be re-minted only reactively (after a call already failed with
AG8001), so the day's first scans ran on an expired token and degraded to
PARTIAL. A scheduled pre-open refresh self-heals it first. These tests pin the
command/cron wiring and that the refresh never raises. Fully offline.
"""
import market_data as md


def test_run_angel_auth_probes_and_never_raises(monkeypatch, capsys):
    called = {}

    def fake_health(probe=True):
        called["probe"] = probe
        return {"angel": "HEALTHY", "price_source": "angel", "price_stale": False}

    monkeypatch.setattr(md, "data_health", fake_health)

    import automate
    automate.run_angel_auth()          # must not raise

    assert called["probe"] is True     # proactive live probe (self-heals stale token)
    out = capsys.readouterr().out
    assert "HEALTHY" in out and "price_source=angel" in out


def test_run_angel_auth_survives_health_failure(monkeypatch, capsys):
    def boom(probe=True):
        raise RuntimeError("SmartApi exploded")

    monkeypatch.setattr(md, "data_health", boom)

    import automate
    automate.run_angel_auth()          # a health failure must never crash cron

    assert "FAILED" in capsys.readouterr().out


def test_run_angel_auth_reports_unavailable(monkeypatch, capsys):
    monkeypatch.setattr(
        md, "data_health",
        lambda probe=True: {"angel": "UNAVAILABLE", "price_source": "yfinance"},
    )
    import automate
    automate.run_angel_auth()
    out = capsys.readouterr().out
    assert "UNAVAILABLE" in out and "price_source=yfinance" in out


# ── Scheduler / CLI registration ─────────────────────────────────────────────
def test_automate_registers_angel_auth_command():
    import automate
    assert automate._COMMANDS.get("angel_auth") is automate.run_angel_auth


def test_install_schedule_has_angel_auth_cron_line():
    import install_schedule as sched
    jobs = [j for j in sched.JOBS if j[1] == "angel_auth"]
    assert jobs, "expected an angel_auth cron job"
    line = sched._build_cron_line(jobs[0][0], "angel_auth")
    assert "automate.py angel_auth" in line
