"""Offline tests for self_healing.py.

Every test mocks the HTTP probe, the process spawn, and backup_engine, so the
suite never touches a real server, the network, or the filesystem beyond a
temp state file. The mocks let us drive the control logic deterministically:
detection, guarded restart, cooldown, --no-restart, backup remediation.
"""
import importlib

import pytest

import self_healing as sh


@pytest.fixture(autouse=True)
def _isolate_state(tmp_path, monkeypatch):
    """Redirect the state file and neutralise sleeping so tests are fast."""
    monkeypatch.setattr(sh, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(sh, "VERIFY_TIMEOUT", 5.0)
    monkeypatch.setattr(sh.time, "sleep", lambda *_a, **_k: None)
    yield


class FakeNet:
    """A fake network: `alive()` reports current up/down; `spawn()` brings the
    service up (simulating a successful restart)."""
    def __init__(self, up):
        self.up = up
        self.spawns = 0

    def alive(self, url, timeout=4.0):
        return (self.up, 200 if self.up else "Connection refused")

    def spawn(self, cmd, cwd, log_path):
        self.spawns += 1
        self.up = True
        return 4242


def _wire(monkeypatch, net):
    monkeypatch.setattr(sh, "_http_alive", net.alive)
    monkeypatch.setattr(sh, "_spawn", net.spawn)


def _one_server(name="backend"):
    return [sh.Server(name, 8001, f"http://127.0.0.1:8001/{name}",
                      sh.ROOT, ["echo", "noop"], sh.ROOT / f"{name}.log")]


# --------------------------------------------------------------------------
def test_restart_down_server_spawns_and_verifies(monkeypatch, tmp_path):
    net = FakeNet(up=False)
    _wire(monkeypatch, net)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    act = sh.restart_server("backend")

    assert net.spawns == 1
    assert act.performed and act.ok
    # state records the restart
    st = sh._load_state()
    assert st["servers"]["backend"]["restart_count"] == 1
    assert st["servers"]["backend"]["last_result"] == "serving"


def test_already_up_is_not_restarted(monkeypatch):
    net = FakeNet(up=True)
    _wire(monkeypatch, net)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    act = sh.restart_server("backend")

    assert net.spawns == 0
    assert (not act.performed) and act.ok
    assert "already serving" in act.detail


def test_cooldown_blocks_rapid_restart(monkeypatch):
    net = FakeNet(up=False)
    _wire(monkeypatch, net)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    # seed a very recent restart
    st = sh._load_state()
    st["servers"]["backend"] = {"last_restart": sh._iso(), "restart_count": 1}
    sh._save_state(st)

    act = sh.restart_server("backend")

    assert net.spawns == 0
    assert (not act.performed) and (not act.ok)
    assert "cooldown" in act.detail


def test_cooldown_expired_allows_restart(monkeypatch):
    from datetime import timedelta
    net = FakeNet(up=False)
    _wire(monkeypatch, net)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    old = sh._iso(sh._now() - timedelta(minutes=sh.COOLDOWN_MIN + 5))
    st = sh._load_state()
    st["servers"]["backend"] = {"last_restart": old, "restart_count": 1}
    sh._save_state(st)

    act = sh.restart_server("backend")

    assert net.spawns == 1
    assert act.performed and act.ok
    assert sh._load_state()["servers"]["backend"]["restart_count"] == 2


def test_failed_restart_records_not_serving(monkeypatch):
    # spawn does NOT bring it up -> verify loop times out
    net = FakeNet(up=False)
    net.spawn = lambda cmd, cwd, log_path: 999  # stays down
    _wire(monkeypatch, net)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    act = sh.restart_server("backend")

    assert act.performed and (not act.ok)
    assert sh._load_state()["servers"]["backend"]["last_result"] == "not_serving"


def test_check_flags_down_server_crit(monkeypatch):
    import backup_engine
    monkeypatch.setattr(backup_engine, "backup_age_minutes", lambda: 30.0)
    monkeypatch.setattr(backup_engine, "BACKUP_ROOT", str(sh.ROOT))

    def mixed(url, timeout=4.0):
        return (False, "refused") if "8001" in url else (True, 200)
    monkeypatch.setattr(sh, "_http_alive", mixed)

    checks = sh.check()
    by = {c.name: c for c in checks}
    assert by["server:backend"].ok is False
    assert by["server:backend"].severity == "CRIT"
    assert by["server:backend"].remedy == "restart_server"
    assert by["server:dashboard"].ok is True
    assert by["backup"].ok is True


def test_heal_no_restart_flag_skips_servers(monkeypatch):
    net = FakeNet(up=False)
    _wire(monkeypatch, net)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    checks = [sh.Check("server:backend", False, "down", "CRIT",
                       "restart_server")]
    actions = sh.heal(checks, restart_servers=False)

    assert net.spawns == 0
    assert len(actions) == 1
    assert actions[0].performed is False
    assert "no-restart" in actions[0].detail


def test_heal_stale_backup_triggers_backup(monkeypatch, tmp_path):
    import backup_engine
    calls = {"create": 0}

    def fake_create(*a, **k):
        calls["create"] += 1
        return str(tmp_path / "2026-01-01T00-00-00Z")
    monkeypatch.setattr(backup_engine, "create_backup", fake_create)
    monkeypatch.setattr(backup_engine, "verify_backup", lambda d: (True, []))

    checks = [sh.Check("backup", False, "stale", "WARN", "run_backup")]
    actions = sh.heal(checks, restart_servers=True)

    assert calls["create"] == 1
    assert actions[0].performed and actions[0].ok


def test_heal_disk_pressure_prunes(monkeypatch):
    import backup_engine
    monkeypatch.setattr(backup_engine, "prune_backups",
                        lambda keep=7: ["a", "b"])

    checks = [sh.Check("backup_disk", False, "low", "WARN", "prune_backups")]
    actions = sh.heal(checks, restart_servers=True)

    assert actions[0].performed and actions[0].ok
    assert "pruned 2" in actions[0].detail


def test_ok_checks_produce_no_actions(monkeypatch):
    checks = [
        sh.Check("server:dashboard", True, "200", "INFO", ""),
        sh.Check("backup", True, "fresh", "INFO", ""),
    ]
    assert sh.heal(checks, restart_servers=True) == []


def test_run_check_only_makes_no_changes(monkeypatch):
    net = FakeNet(up=False)
    _wire(monkeypatch, net)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())
    import backup_engine
    monkeypatch.setattr(backup_engine, "backup_age_minutes", lambda: 10.0)
    monkeypatch.setattr(backup_engine, "BACKUP_ROOT", str(sh.ROOT))

    summary = sh.run(do_heal=False)

    assert net.spawns == 0
    assert summary["actions"] == []


def test_worst_severity_aggregation():
    checks = [
        sh.Check("a", True, "", "INFO", ""),
        sh.Check("b", False, "", "WARN", ""),
        sh.Check("c", False, "", "CRIT", ""),
    ]
    assert sh._worst(checks) == "CRIT"
    # an OK check never contributes its severity
    checks2 = [sh.Check("a", True, "", "CRIT", "")]
    assert sh._worst(checks2) == "INFO"


def test_state_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(sh, "STATE_FILE", tmp_path / "s.json")
    st = sh._load_state()
    assert st["servers"] == {} and st["history"] == []
    st["servers"]["x"] = {"restart_count": 3}
    sh._save_state(st)
    assert sh._load_state()["servers"]["x"]["restart_count"] == 3


def test_cli_status_runs(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(sh, "STATE_FILE", tmp_path / "s.json")
    rc = sh.main(["--status"])
    assert rc == 0
    assert "last run" in capsys.readouterr().out


def test_module_reimport_is_clean():
    importlib.reload(sh)
