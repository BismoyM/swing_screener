"""
Offline tests for self_engine.py (loop 4 -- the coordinator / brain).

Every dependency (server probe, backup age, learning ledger, heal-state file)
is faked, so these run with no network and no real filesystem state beyond a
pytest tmp_path. They assert the read-only / recommend-only contract: the
coordinator forms a verdict, reflects on the engine's own actions, and records
a compact digest -- but never heals or mutates anything.
"""

import json
from collections import namedtuple

import pytest

import self_engine as se

FakeCheck = namedtuple("FakeCheck", "name ok severity detail")


def _checks_all_ok():
    return [
        FakeCheck("server:dashboard", True, "INFO", "http://x:8501/ -> 200"),
        FakeCheck("server:backend", True, "INFO", "http://x:8001/health -> 200"),
        FakeCheck("server:frontend", True, "INFO", "http://x:3000/ -> 200"),
        FakeCheck("backup", True, "INFO", "0.5h old"),
    ]


# --------------------------------------------------------------------------
# gather_backup
# --------------------------------------------------------------------------
def test_gather_backup_fresh():
    b = se.gather_backup(age_fn=lambda: 60.0, latest_fn=lambda: "/b/x")
    assert b["ok"] is True
    assert b["age_min"] == 60.0
    assert "STALE" not in b["detail"]


def test_gather_backup_stale():
    stale = se.BACKUP_MAX_AGE_MIN + 120  # 2h past the limit
    b = se.gather_backup(age_fn=lambda: stale, latest_fn=lambda: "/b/x")
    assert b["ok"] is False
    assert "STALE" in b["detail"]


def test_gather_backup_missing():
    b = se.gather_backup(age_fn=lambda: None, latest_fn=lambda: None)
    assert b["ok"] is False
    assert b["age_min"] is None
    assert "no backup" in b["detail"]


# --------------------------------------------------------------------------
# gather_heal
# --------------------------------------------------------------------------
def test_gather_heal_all_ok():
    h = se.gather_heal(check_fn=_checks_all_ok, state_fn=dict)
    assert h["worst"] == "INFO"
    assert h["servers_down"] == []


def test_gather_heal_server_down_is_crit():
    def _checks():
        c = _checks_all_ok()
        c[1] = FakeCheck("server:backend", False, "CRIT", "connrefused")
        return c

    h = se.gather_heal(check_fn=_checks, state_fn=dict)
    assert h["worst"] == "CRIT"
    assert h["servers_down"] == ["backend"]


def test_gather_heal_parses_restart_state():
    state = {"servers": {"backend": {"restart_count": 4,
                                     "last_restart": "t", "last_result": "ok"}},
             "history": [{"at": "t", "actions": ["backend:ok"]}]}
    h = se.gather_heal(check_fn=_checks_all_ok, state_fn=lambda: state)
    assert h["restarts"]["backend"]["count"] == 4
    assert h["restarts"]["backend"]["last_result"] == "ok"


# --------------------------------------------------------------------------
# gather_learn
# --------------------------------------------------------------------------
def test_gather_learn_counts_and_caps_top():
    recs = [{"key": "k%d" % i, "title": "t%d" % i, "severity": "WARN",
             "confidence": "HIGH", "sample_size": i} for i in range(7)]
    lr = se.gather_learn(refresh=False, list_fn=lambda status: recs)
    assert lr["open_proposals"] == 7
    assert len(lr["top"]) == 5


def test_gather_learn_refresh_calls_generate():
    called = {"n": 0}

    def _gen():
        called["n"] += 1
        return []

    se.gather_learn(refresh=True, list_fn=lambda status: [],
                    generate_fn=_gen)
    assert called["n"] == 1


def test_gather_learn_refresh_swallows_errors():
    def _boom():
        raise RuntimeError("db locked")

    # must not propagate -- a learning hiccup can't break the digest
    lr = se.gather_learn(refresh=True, list_fn=lambda status: [],
                         generate_fn=_boom)
    assert lr["open_proposals"] == 0


# --------------------------------------------------------------------------
# _meta_insights  (learn from the engine's OWN actions)
# --------------------------------------------------------------------------
def test_meta_flags_failed_restart_as_crit():
    heal = {"restarts": {"backend": {"last_result": "FAIL: verify timeout"}},
            "history": []}
    ins = se._meta_insights(heal, prev_digests=[])
    assert any(m["severity"] == "CRIT" and "backend" in m["text"] for m in ins)


def test_meta_flags_recurring_restarts():
    hist = [{"actions": ["dashboard:ok"]} for _ in range(se.RESTART_ESCALATE_N)]
    heal = {"restarts": {}, "history": hist}
    ins = se._meta_insights(heal, prev_digests=[])
    assert any(m["severity"] == "WARN" and "recurring" in m["text"] for m in ins)


def test_meta_flags_backup_stale_streak():
    prev = [{"loops": {"backup": {"ok": False}}}]
    ins = se._meta_insights({"restarts": {}, "history": []}, prev_digests=prev)
    assert any("previous digest" in m["text"] for m in ins)


# --------------------------------------------------------------------------
# _learn_drift
# --------------------------------------------------------------------------
def test_learn_drift_detects_rise():
    prev = [{"loops": {"learn": {"open_proposals": 3}}}]
    d = se._learn_drift({"open_proposals": 5}, prev)
    assert d is not None and d["severity"] == "INFO"


def test_learn_drift_none_when_no_history():
    assert se._learn_drift({"open_proposals": 5}, []) is None


# --------------------------------------------------------------------------
# _verdict
# --------------------------------------------------------------------------
def test_verdict_critical_on_server_down():
    v = se._verdict({"ok": True, "age_min": 10}, {"worst": "CRIT"}, [])
    assert v == "CRITICAL"


def test_verdict_critical_on_missing_backup():
    v = se._verdict({"ok": False, "age_min": None}, {"worst": "INFO"}, [])
    assert v == "CRITICAL"


def test_verdict_degraded_on_stale_backup():
    v = se._verdict({"ok": False, "age_min": 9999}, {"worst": "INFO"}, [])
    assert v == "DEGRADED"


def test_verdict_healthy():
    v = se._verdict({"ok": True, "age_min": 10}, {"worst": "INFO"}, [])
    assert v == "HEALTHY"


# --------------------------------------------------------------------------
# _recommendations
# --------------------------------------------------------------------------
def test_recommendations_server_down():
    recs = se._recommendations({"ok": True, "age_min": 10, "detail": "x"},
                               {"servers_down": ["frontend"]},
                               {"open_proposals": 0}, [])
    assert any("frontend" in r and "DOWN" in r for r in recs)


def test_recommendations_healthy_is_noop():
    recs = se._recommendations({"ok": True, "age_min": 10, "detail": "x"},
                               {"servers_down": []},
                               {"open_proposals": 0}, [])
    assert recs == ["All systems healthy -- no action required."]


# --------------------------------------------------------------------------
# ledger round-trip + prune
# --------------------------------------------------------------------------
def test_ledger_roundtrip_is_slim(tmp_path):
    path = str(tmp_path / "digest.jsonl")
    digest = {
        "at": "2026-01-01T00:00:00Z", "verdict": "DEGRADED",
        "loops": {"backup": {"ok": False, "age_min": 9999, "detail": "d"},
                  "heal": {"worst": "WARN", "servers_down": ["x"],
                           "checks": [{"name": "server:x"}]},
                  "learn": {"open_proposals": 4, "top": []}},
        "meta": [{"severity": "WARN", "text": "hi"}],
        "recommendations": ["do a thing"],
    }
    se.record_digest(digest, path=path, keep=10)
    hist = se._read_history(path, n=10)
    assert len(hist) == 1
    assert hist[0]["verdict"] == "DEGRADED"
    # slim record must NOT carry the verbose per-check list
    assert "checks" not in hist[0]["loops"]["heal"]
    assert hist[0]["meta"] == ["hi"]


def test_ledger_prune_keeps_recent(tmp_path):
    path = str(tmp_path / "digest.jsonl")
    for i in range(5):
        se.record_digest({"at": "t%d" % i, "verdict": "HEALTHY",
                          "loops": {}, "meta": []}, path=path, keep=3)
    hist = se._read_history(path, n=99)
    assert len(hist) == 3
    assert [r["at"] for r in hist] == ["t2", "t3", "t4"]


# --------------------------------------------------------------------------
# build_digest end-to-end (all loops faked)
# --------------------------------------------------------------------------
def test_build_digest_healthy(monkeypatch, tmp_path):
    monkeypatch.setattr(se, "gather_backup",
                        lambda: {"ok": True, "age_min": 30,
                                 "latest": "/b", "detail": "0.5h old"})
    monkeypatch.setattr(se, "gather_heal",
                        lambda: {"worst": "INFO", "checks": [],
                                 "servers_down": [], "restarts": {},
                                 "history": []})
    monkeypatch.setattr(se, "gather_learn",
                        lambda refresh=False: {"open_proposals": 0, "top": []})
    d = se.build_digest(history_path=str(tmp_path / "h.jsonl"))
    assert d["verdict"] == "HEALTHY"
    assert d["recommendations"] == ["All systems healthy -- no action required."]


def test_build_digest_critical_server_down(monkeypatch, tmp_path):
    monkeypatch.setattr(se, "gather_backup",
                        lambda: {"ok": True, "age_min": 30,
                                 "latest": "/b", "detail": "0.5h old"})
    monkeypatch.setattr(se, "gather_heal",
                        lambda: {"worst": "CRIT", "checks": [],
                                 "servers_down": ["backend"], "restarts": {},
                                 "history": []})
    monkeypatch.setattr(se, "gather_learn",
                        lambda refresh=False: {"open_proposals": 2,
                                               "top": []})
    d = se.build_digest(history_path=str(tmp_path / "h.jsonl"))
    assert d["verdict"] == "CRITICAL"
    assert any("backend" in r for r in d["recommendations"])


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def test_main_json_exit_code_mirrors_verdict(monkeypatch, capsys):
    monkeypatch.setattr(se, "build_digest",
                        lambda **k: {"at": "t", "verdict": "DEGRADED",
                                     "loops": {"backup": {}, "heal": {},
                                               "learn": {}},
                                     "meta": [], "recommendations": []})
    rc = se.main(["--json", "--no-record"])
    assert rc == 1
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == "DEGRADED"


def test_main_history(monkeypatch, capsys):
    monkeypatch.setattr(se, "_read_history",
                        lambda n=30: [{"at": "t0", "verdict": "HEALTHY",
                                       "loops": {"heal": {"servers_down": []},
                                                 "learn": {"open_proposals": 1}}}])
    rc = se.main(["--history", "5"])
    assert rc == 0
    assert "HEALTHY" in capsys.readouterr().out
