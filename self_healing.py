#!/usr/bin/env python3
"""self_healing.py -- Loop 2 of the self-improving engine: a safe, idempotent
watchdog/supervisor.

It *detects* subsystem failures and *auto-remediates* only the ones that are
provably safe and idempotent:

  * the three dev servers (Streamlit :8501, FastAPI :8001, Vite :3000) --
    if a server stops serving HTTP it is restarted with the exact command it
    normally runs under, the correct working directory, and the right TLS cert
    baked into the environment (so the backend's outbound HTTPS keeps working
    behind the corporate proxy). Restarts are guarded by a per-server cooldown
    and verified with a follow-up HTTP probe -- no restart storms.
  * the nightly backup -- if the newest verified backup is too old (or absent)
    a fresh backup is created via ``backup_engine``.
  * backup disk pressure -- extra backups are pruned.

Anything it cannot safely fix on its own (e.g. a missing corporate TLS cert
that only a human can regenerate) is reported as a recommendation, never
force-applied. Nothing here ever touches trading logic or model parameters --
it is pure operations plumbing, consistent with the project's "no auto-optimise"
firewall.

stdlib-only (``certifi`` used opportunistically if importable).

CLI::

    python3 self_healing.py            # check + heal (default)
    python3 self_healing.py --check    # report only, no changes
    python3 self_healing.py --no-restart   # heal everything except server restarts
    python3 self_healing.py --status   # last run + restart history
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent

# --- tunables (all env-overridable) -----------------------------------------
STATE_FILE = Path(os.environ.get(
    "SELF_HEAL_STATE", str(Path.home() / ".swing_self_heal_state.json")))
COOLDOWN_MIN = float(os.environ.get("SELF_HEAL_COOLDOWN_MIN", "30"))
VERIFY_TIMEOUT = float(os.environ.get("SELF_HEAL_VERIFY_TIMEOUT", "25"))
PROBE_TIMEOUT = float(os.environ.get("SELF_HEAL_PROBE_TIMEOUT", "4"))
# Confirmation probes before a destructive restart. A busy server answers late,
# not never, so a slower probe repeated a few times separates "overloaded" from
# "dead" -- the distinction that decides whether we kill the process.
CONFIRM_ATTEMPTS = int(os.environ.get("SELF_HEAL_CONFIRM_ATTEMPTS", "3"))
CONFIRM_TIMEOUT = float(os.environ.get("SELF_HEAL_CONFIRM_TIMEOUT", "10"))
CONFIRM_GAP = float(os.environ.get("SELF_HEAL_CONFIRM_GAP", "3"))
BACKUP_MAX_AGE_MIN = float(os.environ.get(
    "SELF_HEAL_BACKUP_MAX_AGE_MIN", str(36 * 60)))
DISK_MIN_FREE_GB = float(os.environ.get("SELF_HEAL_DISK_MIN_GB", "2"))

# Interpreter that actually has streamlit + uvicorn installed on this machine
# (the venv deliberately does NOT). Overridable via SELF_HEAL_PY.
XCODE_PY = ("/Applications/Xcode.app/Contents/Developer/Library/Frameworks/"
            "Python3.framework/Versions/3.9/Resources/Python.app/Contents/"
            "MacOS/Python")

SEV_ORDER = {"INFO": 0, "WARN": 1, "CRIT": 2}


# --- small helpers ----------------------------------------------------------
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime] = None) -> str:
    return (dt or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(s: str) -> Optional[datetime]:
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except Exception:
        return None


def _python() -> str:
    env = os.environ.get("SELF_HEAL_PY")
    if env and Path(env).exists():
        return env
    if Path(XCODE_PY).exists():
        return XCODE_PY
    return shutil.which("python3") or sys.executable


def _node() -> Optional[str]:
    for c in (shutil.which("node"),
              str(Path.home() / ".local/bin/node"),
              "/usr/local/bin/node", "/opt/homebrew/bin/node"):
        if c and Path(c).exists():
            return c
    return None


def _resolve_cert() -> Optional[str]:
    """TLS bundle for spawned servers. Prefer an already-valid SSL_CERT_FILE,
    then the corporate MITM cert (required on this network for yfinance),
    then certifi as a best-effort fallback."""
    env = os.environ.get("SSL_CERT_FILE")
    if env and Path(env).exists():
        return env
    if Path("/tmp/company-certs.pem").exists():
        return "/tmp/company-certs.pem"
    try:
        import certifi
        return certifi.where()
    except Exception:
        return None


def _healthy_path_env() -> Dict[str, str]:
    env = os.environ.copy()
    parts = [str(Path.home() / ".local/bin"), "/usr/local/bin",
             "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    if env.get("PATH"):
        parts.append(env["PATH"])
    env["PATH"] = os.pathsep.join(dict.fromkeys(p for p in parts if p))
    cert = _resolve_cert()
    if cert:
        env["SSL_CERT_FILE"] = cert
        env["REQUESTS_CA_BUNDLE"] = cert
    return env


# --- data model -------------------------------------------------------------
@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    severity: str = "WARN"   # INFO / WARN / CRIT
    remedy: str = ""         # heal() key; "" => recommend-only, no auto-heal


@dataclass
class Action:
    name: str
    performed: bool
    ok: bool
    detail: str


@dataclass
class Server:
    name: str
    port: int
    health: str
    cwd: Path
    cmd: Optional[List[str]]
    log: Path


def _servers() -> List[Server]:
    node = _node()
    vite = ROOT / "nse-ai-terminal/frontend/node_modules/.bin/vite"
    fe_cmd = ([node, str(vite), "--host", "--port", "3000"]
              if node and vite.exists() else None)
    return [
        Server("dashboard", 8501, "http://127.0.0.1:8501/", ROOT,
               [_python(), "-m", "streamlit", "run", "dashboard.py",
                "--server.port", "8501", "--server.headless", "true",
                "--browser.gatherUsageStats", "false"],
               ROOT / "dashboard_server.log"),
        Server("backend", 8001, "http://127.0.0.1:8001/health",
               ROOT / "nse-ai-terminal/backend",
               [_python(), "-m", "uvicorn", "server:app",
                "--host", "127.0.0.1", "--port", "8001"],
               ROOT / "nse-ai-terminal/backend/backend_uvicorn.log"),
        Server("frontend", 3000, "http://127.0.0.1:3000/",
               ROOT / "nse-ai-terminal/frontend", fe_cmd,
               ROOT / "nse-ai-terminal/frontend/frontend_vite.log"),
    ]


# --- probes / spawn (module-level so tests can monkeypatch) ------------------
def _http_alive(url: str, timeout: float = PROBE_TIMEOUT) -> Tuple[bool, object]:
    """Any HTTP response (even 4xx/5xx) means the server is alive; only a
    connection error / timeout counts as down."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url),
                                    timeout=timeout) as r:
            return True, getattr(r, "status", 200)
    except urllib.error.HTTPError as e:
        return True, e.code
    except Exception as e:  # URLError, timeout, connection refused, ...
        return False, str(e)


def _port_listener_pids(port: int) -> List[int]:
    """PIDs listening on *port*. Empty on any failure -- never guesses."""
    try:
        out = subprocess.run(
            ["lsof", "-nP", "-iTCP:%d" % port, "-sTCP:LISTEN", "-t"],
            capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return []
    pids = []
    for line in out.split():
        try:
            pid = int(line.strip())
        except ValueError:
            continue
        if pid > 0 and pid != os.getpid():
            pids.append(pid)
    return pids


def _free_port(port: int) -> str:
    """Stop whatever is squatting on *port* so a restart can actually bind.

    Without this the healer was a no-op in the one situation it exists for: a
    process that holds the port but has stopped serving. Popen would spawn a
    replacement, the replacement would die with 'address already in use', and
    the log would record a restart that never happened -- while the broken
    process kept running. Observed for 54 hours straight.

    Only ever called after the health probe has already declared this server
    unhealthy, and only for the ports in the server table."""
    pids = _port_listener_pids(port)
    if not pids:
        return "port %d free" % port
    killed = []
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            killed.append(pid)
        except Exception:
            continue
    deadline = time.time() + 8
    while time.time() < deadline:
        time.sleep(0.5)
        if not _port_listener_pids(port):
            return "freed port %d (SIGTERM %s)" % (
                port, ",".join(str(p) for p in killed))
    for pid in _port_listener_pids(port):
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            continue
    time.sleep(1.0)
    still = _port_listener_pids(port)
    if still:
        return "port %d STILL held by %s" % (
            port, ",".join(str(p) for p in still))
    return "freed port %d (SIGKILL)" % port


def _spawn(cmd: List[str], cwd: Path, log_path: Path) -> int:
    """Launch a detached, session-leading process; return its pid."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logf = open(log_path, "a")
    logf.write("\n===== self_healing restart %s =====\n" % _iso())
    logf.flush()
    proc = subprocess.Popen(
        cmd, cwd=str(cwd), env=_healthy_path_env(),
        stdout=logf, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, start_new_session=True)
    return proc.pid


# --- state ------------------------------------------------------------------
def _load_state() -> dict:
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
    except Exception:
        s = {}
    s.setdefault("servers", {})
    s.setdefault("last_run", None)
    s.setdefault("history", [])
    return s


def _save_state(state: dict) -> None:
    state["history"] = state.get("history", [])[-50:]
    tmp = STATE_FILE.with_suffix(".tmp")
    try:
        with open(tmp, "w") as f:
            json.dump(state, f, indent=2)
        tmp.replace(STATE_FILE)
    except Exception:
        pass


# --- checks -----------------------------------------------------------------
def check() -> List[Check]:
    out: List[Check] = []

    for s in _servers():
        if s.cmd is None:
            out.append(Check(f"server:{s.name}", False,
                             "cannot resolve launcher (node/vite missing)",
                             "WARN", ""))
            continue
        alive, info = _http_alive(s.health)
        out.append(Check(
            f"server:{s.name}", alive,
            f"{s.health} -> {info}",
            "INFO" if alive else "CRIT",
            "" if alive else "restart_server"))

    # backup freshness
    try:
        import backup_engine
        age = backup_engine.backup_age_minutes()
        if age is None:
            out.append(Check("backup", False, "no backups found", "WARN",
                             "run_backup"))
        else:
            ok = age <= BACKUP_MAX_AGE_MIN
            out.append(Check("backup", ok,
                             f"latest backup {age/60:.1f}h old "
                             f"(limit {BACKUP_MAX_AGE_MIN/60:.0f}h)",
                             "INFO" if ok else "WARN",
                             "" if ok else "run_backup"))
    except Exception as e:
        out.append(Check("backup", False, f"backup_engine error: {e}",
                         "WARN", ""))

    # TLS cert availability (recommend-only: a human must regenerate the
    # corporate cert; we can only fall back for our own in-process use)
    cert = _resolve_cert()
    out.append(Check("ssl_cert", cert is not None,
                     f"using {cert}" if cert else "no usable TLS bundle",
                     "INFO" if cert else "WARN", ""))

    # backup disk headroom
    try:
        import backup_engine
        root = Path(backup_engine.BACKUP_ROOT)
        root.mkdir(parents=True, exist_ok=True)
        free_gb = shutil.disk_usage(str(root)).free / (1024 ** 3)
        ok = free_gb >= DISK_MIN_FREE_GB
        out.append(Check("backup_disk", ok,
                         f"{free_gb:.1f} GB free (min {DISK_MIN_FREE_GB:.0f})",
                         "INFO" if ok else "WARN",
                         "" if ok else "prune_backups"))
    except Exception as e:
        out.append(Check("backup_disk", True, f"skipped: {e}", "INFO", ""))

    return out


# --- remediations -----------------------------------------------------------
def restart_server(name: str, state: Optional[dict] = None) -> Action:
    srv = next((s for s in _servers() if s.name == name), None)
    if srv is None:
        return Action(f"restart:{name}", False, False, "unknown server")
    if srv.cmd is None:
        return Action(f"restart:{name}", False, False, "no launcher resolved")

    own_state = state is None
    state = state if state is not None else _load_state()

    # Confirm the server is really down before doing anything destructive.
    # check() probes once, and a single probe also fails when the server is
    # merely busy -- during startup warm-up, or while a handler blocks the
    # event loop. That was survivable when a restart was a no-op; now that
    # _free_port() actually kills the incumbent, one unlucky probe would take
    # down a perfectly healthy server. Require several failures, spaced out,
    # with a longer timeout than the routine check.
    alive, info = (False, "not probed")
    for attempt in range(CONFIRM_ATTEMPTS):
        alive, info = _http_alive(srv.health, timeout=CONFIRM_TIMEOUT)
        if alive:
            break
        if attempt < CONFIRM_ATTEMPTS - 1:
            time.sleep(CONFIRM_GAP)
    if alive:
        if own_state:
            _save_state(state)
        return Action(f"restart:{name}", False, True,
                      f"already serving ({info}) -- no restart needed")

    # cooldown guard against restart storms
    rec = state["servers"].get(name, {})
    last = _parse_iso(rec.get("last_restart", "") or "")
    if last is not None:
        elapsed = (_now() - last).total_seconds()
        if elapsed < COOLDOWN_MIN * 60:
            return Action(f"restart:{name}", False, False,
                          f"cooldown active ({elapsed/60:.0f}<"
                          f"{COOLDOWN_MIN:.0f} min since last restart)")

    # Clear the port first. The server has already failed its health probe, so
    # anything still listening is the broken instance -- and leaving it there
    # makes the spawn below fail on bind instead of healing anything.
    freed = _free_port(srv.port)

    try:
        pid = _spawn(srv.cmd, srv.cwd, srv.log)
    except Exception as e:
        return Action(f"restart:{name}", True, False, f"spawn failed: {e}")

    # verify it comes up
    ok = False
    deadline = time.time() + VERIFY_TIMEOUT
    while time.time() < deadline:
        time.sleep(1.5)
        alive, info = _http_alive(srv.health, timeout=3)
        if alive:
            ok = True
            break

    rec = state["servers"].setdefault(name, {})
    rec["last_restart"] = _iso()
    rec["restart_count"] = rec.get("restart_count", 0) + 1
    rec["last_result"] = "serving" if ok else "not_serving"
    if own_state:
        _save_state(state)

    if ok:
        detail = "pid %d -> serving (%s)" % (pid, freed)
    else:
        detail = "pid %d -> not serving after %.0fs (%s; see %s)" % (
            pid, VERIFY_TIMEOUT, freed, srv.log.name)
    return Action(f"restart:{name}", True, ok, detail)


def _run_backup() -> Action:
    try:
        import backup_engine
        d = backup_engine.create_backup()
        ok, issues = backup_engine.verify_backup(d)
        return Action("run_backup", True, ok,
                      f"created {Path(d).name}"
                      + ("" if ok else f" but verify failed: {issues}"))
    except Exception as e:
        return Action("run_backup", True, False, f"backup failed: {e}")


def _prune_backups() -> Action:
    try:
        import backup_engine
        removed = backup_engine.prune_backups(keep=7)
        return Action("prune_backups", True, True,
                      f"pruned {len(removed)} old backup(s)")
    except Exception as e:
        return Action("prune_backups", True, False, f"prune failed: {e}")


def heal(checks: List[Check], restart_servers: bool = True,
         state: Optional[dict] = None) -> List[Action]:
    own_state = state is None
    state = state if state is not None else _load_state()
    actions: List[Action] = []
    for c in checks:
        if c.ok or not c.remedy:
            continue
        if c.remedy == "restart_server":
            if not restart_servers:
                actions.append(Action(c.name, False, False,
                                      "restart skipped (--no-restart)"))
                continue
            actions.append(restart_server(c.name.split(":", 1)[1], state))
        elif c.remedy == "run_backup":
            actions.append(_run_backup())
        elif c.remedy == "prune_backups":
            actions.append(_prune_backups())
    if own_state:
        _save_state(state)
    return actions


# --- orchestration / CLI ----------------------------------------------------
def _worst(checks: List[Check]) -> str:
    sev = "INFO"
    for c in checks:
        if not c.ok and SEV_ORDER.get(c.severity, 1) > SEV_ORDER[sev]:
            sev = c.severity
    return sev


def run(do_heal: bool = True, restart_servers: bool = True) -> dict:
    state = _load_state()
    checks = check()
    actions: List[Action] = []
    if do_heal:
        actions = heal(checks, restart_servers=restart_servers, state=state)
        checks_after = check()
    else:
        checks_after = checks
    summary = {
        "at": _iso(),
        "worst_before": _worst(checks),
        "worst_after": _worst(checks_after),
        "checks": [asdict(c) for c in checks_after],
        "actions": [asdict(a) for a in actions],
    }
    state["last_run"] = summary["at"]
    state["history"].append({
        "at": summary["at"],
        "worst_before": summary["worst_before"],
        "worst_after": summary["worst_after"],
        "actions": [f"{a.name}:{'ok' if a.ok else 'FAIL'}" for a in actions
                    if a.performed],
    })
    _save_state(state)
    return summary


def _print_report(summary: dict) -> None:
    icon = {"INFO": "OK ", "WARN": "!! ", "CRIT": "XX "}
    print(f"self-healing @ {summary['at']}  "
          f"(before={summary['worst_before']} after={summary['worst_after']})")
    print("-" * 60)
    for c in summary["checks"]:
        mark = "OK " if c["ok"] else icon.get(c["severity"], "?? ")
        print(f"  {mark} {c['name']:<18} {c['detail']}")
    if summary["actions"]:
        print("  actions:")
        for a in summary["actions"]:
            if not a["performed"]:
                print(f"    - {a['name']}: skipped ({a['detail']})")
            else:
                print(f"    - {a['name']}: "
                      f"{'OK' if a['ok'] else 'FAILED'} -- {a['detail']}")


def _print_status() -> None:
    state = _load_state()
    print(f"last run : {state.get('last_run')}")
    servers = state.get("servers", {})
    if servers:
        print("restarts :")
        for name, rec in servers.items():
            print(f"  {name:<12} count={rec.get('restart_count', 0)} "
                  f"last={rec.get('last_restart')} "
                  f"result={rec.get('last_result')}")
    hist = state.get("history", [])[-10:]
    if hist:
        print("recent   :")
        for h in hist:
            acts = ", ".join(h.get("actions", [])) or "-"
            print(f"  {h['at']}  {h['worst_before']}->{h['worst_after']}"
                  f"  [{acts}]")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Self-healing supervisor")
    ap.add_argument("--check", action="store_true",
                    help="report only, make no changes")
    ap.add_argument("--no-restart", action="store_true",
                    help="heal everything except restarting servers")
    ap.add_argument("--status", action="store_true",
                    help="show last run + restart history and exit")
    args = ap.parse_args(argv)

    if args.status:
        _print_status()
        return 0

    summary = run(do_heal=not args.check,
                  restart_servers=not args.no_restart)
    _print_report(summary)
    return 0 if summary["worst_after"] != "CRIT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
