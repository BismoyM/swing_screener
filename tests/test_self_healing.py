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
    # Never let a unit test signal a real process. restart_server() clears the
    # port before spawning, and the fixture's port is a real one on this
    # machine -- without this stub the suite SIGTERMs whatever is actually
    # serving. (It did: the first run of these tests killed the live backend.)
    monkeypatch.setattr(sh, "_free_port", lambda port: "stubbed")


def _one_server(name="backend"):
    # Deliberately a port nothing binds, so a missing stub degrades to a no-op
    # rather than killing a real server.
    return [sh.Server(name, 59991, f"http://127.0.0.1:59991/{name}",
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


# --- port clearing --------------------------------------------------------
# Regression cover for the failure that made the healer useless in the one
# case it exists for: a process holding the port but no longer serving. The
# old code spawned a replacement without stopping it, the replacement died
# with "address already in use", and the log recorded a restart that never
# happened while the broken process kept running.

class FakePort:
    """A port that a set of pids hold until they are signalled."""
    def __init__(self, pids, ignores_sigterm=False):
        self.pids = list(pids)
        self.ignores_sigterm = ignores_sigterm
        self.signals = []

    def listeners(self, port):
        return list(self.pids)

    def kill(self, pid, sig):
        self.signals.append((pid, sig))
        import signal as _s
        if sig == _s.SIGKILL or not self.ignores_sigterm:
            if pid in self.pids:
                self.pids.remove(pid)


def _wire_port(monkeypatch, fake):
    monkeypatch.setattr(sh, "_port_listener_pids", fake.listeners)
    monkeypatch.setattr(sh.os, "kill", fake.kill)


def test_free_port_noop_when_nothing_listening(monkeypatch):
    fake = FakePort([])
    _wire_port(monkeypatch, fake)
    assert "free" in sh._free_port(59991)
    assert fake.signals == []


def test_free_port_sigterms_squatter(monkeypatch):
    import signal as _s
    fake = FakePort([777])
    _wire_port(monkeypatch, fake)
    detail = sh._free_port(59991)
    assert fake.signals == [(777, _s.SIGTERM)]
    assert "freed" in detail and "777" in detail


def test_free_port_escalates_to_sigkill(monkeypatch):
    import signal as _s
    fake = FakePort([888], ignores_sigterm=True)
    _wire_port(monkeypatch, fake)
    detail = sh._free_port(59991)
    sigs = [s for _, s in fake.signals]
    assert _s.SIGTERM in sigs and _s.SIGKILL in sigs
    assert "freed" in detail


def test_restart_clears_squatted_port_before_spawning(monkeypatch):
    """The actual bug: a dead-but-bound process must be cleared, in that order."""
    order = []
    fake = FakePort([999])
    monkeypatch.setattr(sh, "_port_listener_pids", fake.listeners)
    monkeypatch.setattr(sh.os, "kill",
                        lambda pid, sig: (order.append("kill"), fake.kill(pid, sig))[1])

    net = FakeNet(up=False)
    monkeypatch.setattr(sh, "_http_alive", net.alive)
    monkeypatch.setattr(sh, "_spawn",
                        lambda *a, **k: (order.append("spawn"), net.spawn(*a, **k))[1])
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    act = sh.restart_server("backend")

    assert order == ["kill", "spawn"], "port must be cleared before the spawn"
    assert act.performed and act.ok
    assert "freed port" in act.detail


def test_healthy_server_is_never_killed(monkeypatch):
    """A busy-but-alive server must survive: no signal, no spawn."""
    fake = FakePort([1234])
    _wire_port(monkeypatch, fake)
    net = FakeNet(up=True)
    _wire(monkeypatch, net)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    act = sh.restart_server("backend")

    assert fake.signals == [], "a serving process must never be signalled"
    assert net.spawns == 0
    assert not act.performed and act.ok


def test_transient_probe_failure_does_not_kill(monkeypatch):
    """One failed probe is not proof of death -- a server that answers on a
    later confirmation attempt must be left alone."""
    calls = {"n": 0}

    def flaky(url, timeout=4.0):
        calls["n"] += 1
        return (False, "timed out") if calls["n"] == 1 else (True, 200)

    fake = FakePort([4321])
    _wire_port(monkeypatch, fake)
    monkeypatch.setattr(sh, "_http_alive", flaky)
    spawned = []
    monkeypatch.setattr(sh, "_spawn", lambda *a, **k: spawned.append(1) or 1)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    act = sh.restart_server("backend")

    assert calls["n"] >= 2, "must re-probe before concluding the server is dead"
    assert fake.signals == [] and spawned == []
    assert not act.performed and act.ok


def test_persistent_failure_still_restarts(monkeypatch):
    """Confirmation must not become a way to never restart anything."""
    fake = FakePort([5555])
    _wire_port(monkeypatch, fake)
    net = FakeNet(up=False)
    monkeypatch.setattr(sh, "_http_alive", net.alive)
    monkeypatch.setattr(sh, "_spawn", net.spawn)
    monkeypatch.setattr(sh, "_servers", lambda: _one_server())

    act = sh.restart_server("backend")

    assert net.spawns == 1 and act.performed and act.ok
