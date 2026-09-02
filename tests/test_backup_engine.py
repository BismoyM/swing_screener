"""
Tests for backup_engine — durable, verified, versioned state backups.

All offline: temp SQLite DBs + temp backup roots, no network, no real paths.
"""
from __future__ import annotations

import gzip
import os
import sqlite3
import time

import pytest

import backup_engine as be


# ── helpers ──────────────────────────────────────────────────────────────────
def _make_db(path: str, rows: int = 5) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE trades (id INTEGER PRIMARY KEY, pnl REAL)")
        conn.executemany(
            "INSERT INTO trades (id, pnl) VALUES (?, ?)",
            [(i, float(i) * 1.5) for i in range(rows)],
        )
        conn.commit()
    finally:
        conn.close()


def _targets(tmp_path):
    db1 = str(tmp_path / "intraday.db")
    db2 = str(tmp_path / "swing.db")
    _make_db(db1, rows=7)
    _make_db(db2, rows=3)
    return [(db1, "intraday"), (db2, "swing")]


# ── create + verify ──────────────────────────────────────────────────────────
def test_create_backup_writes_manifest_and_files(tmp_path):
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)

    assert os.path.isdir(d)
    assert os.path.exists(os.path.join(d, be.MANIFEST_NAME))
    assert os.path.exists(os.path.join(d, "intraday.db.gz"))
    assert os.path.exists(os.path.join(d, "swing.db.gz"))


def test_backup_captures_rowcounts_and_integrity(tmp_path):
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)

    import json
    manifest = json.load(open(os.path.join(d, be.MANIFEST_NAME)))
    by_label = {f["label"]: f for f in manifest["files"]}
    assert by_label["intraday"]["rowcounts"]["trades"] == 7
    assert by_label["swing"]["rowcounts"]["trades"] == 3
    assert by_label["intraday"]["integrity_ok"] is True


def test_verify_backup_ok(tmp_path):
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)
    ok, issues = be.verify_backup(d)
    assert ok, issues


def test_verify_detects_corruption(tmp_path):
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)

    # Corrupt one gz file after the checksum was recorded.
    victim = os.path.join(d, "intraday.db.gz")
    with open(victim, "ab") as fh:
        fh.write(b"garbage-bytes-tampering")

    ok, issues = be.verify_backup(d)
    assert not ok
    assert any("intraday" in i for i in issues)


def test_verify_missing_manifest(tmp_path):
    ok, issues = be.verify_backup(str(tmp_path))
    assert not ok
    assert any("manifest" in i for i in issues)


# ── state files ──────────────────────────────────────────────────────────────
def test_state_files_are_copied(tmp_path):
    targets = _targets(tmp_path)
    state = str(tmp_path / "watchlist.json")
    with open(state, "w") as fh:
        fh.write('{"a": 1}')
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[state], root=root)
    assert os.path.exists(os.path.join(d, "watchlist.json"))
    ok, issues = be.verify_backup(d)
    assert ok, issues


def test_missing_source_is_skipped(tmp_path):
    # A target that doesn't exist must be silently skipped, not fatal.
    targets = [(str(tmp_path / "nope.db"), "ghost")] + _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)
    assert not os.path.exists(os.path.join(d, "ghost.db.gz"))
    ok, _ = be.verify_backup(d)
    assert ok


# ── list / latest / prune ────────────────────────────────────────────────────
def test_list_and_prune(tmp_path):
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    dirs = []
    for _ in range(3):
        dirs.append(be.create_backup(targets=targets, state_files=[], root=root))
        time.sleep(1.05)  # timestamp granularity is seconds

    listed = be.list_backups(root=root)
    assert len(listed) == 3
    assert listed[0] == dirs[-1]  # newest first

    removed = be.prune_backups(keep=1, root=root)
    assert len(removed) == 2
    assert be.list_backups(root=root) == [dirs[-1]]
    assert be.latest_backup(root=root) == dirs[-1]


# ── restore ──────────────────────────────────────────────────────────────────
def test_restore_round_trip(tmp_path, monkeypatch):
    # keep the pre-restore safety snapshot inside tmp
    monkeypatch.setattr(be, "BACKUP_ROOT", str(tmp_path / "safety_root"))

    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)

    # Mutate the live DB after the backup.
    live = targets[0][0]
    conn = sqlite3.connect(live)
    conn.execute("DELETE FROM trades")
    conn.commit()
    conn.close()
    assert sqlite3.connect(live).execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0

    actions = be.restore(d, targets=targets, state_files=[])
    assert "_safety_snapshot" in actions

    # Original 7 rows are back.
    n = sqlite3.connect(live).execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    assert n == 7


def test_restore_dry_run_changes_nothing(tmp_path):
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)

    live = targets[0][0]
    conn = sqlite3.connect(live)
    conn.execute("DELETE FROM trades")
    conn.commit()
    conn.close()

    actions = be.restore(d, targets=targets, state_files=[], dry_run=True)
    assert all("would restore" in v for k, v in actions.items() if k != "_safety_snapshot")
    # still empty — dry run must not touch the live file
    n = sqlite3.connect(live).execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    assert n == 0


def test_restore_refuses_bad_backup(tmp_path):
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)
    # Corrupt it.
    with open(os.path.join(d, "intraday.db.gz"), "ab") as fh:
        fh.write(b"tamper")
    with pytest.raises(RuntimeError):
        be.restore(d, targets=targets, state_files=[])


def test_restore_only_one_label(tmp_path, monkeypatch):
    monkeypatch.setattr(be, "BACKUP_ROOT", str(tmp_path / "safety_root"))
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root)

    for live in (targets[0][0], targets[1][0]):
        conn = sqlite3.connect(live)
        conn.execute("DELETE FROM trades")
        conn.commit()
        conn.close()

    be.restore(d, targets=targets, state_files=[], only="intraday")
    n0 = sqlite3.connect(targets[0][0]).execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    n1 = sqlite3.connect(targets[1][0]).execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    assert n0 == 7        # restored
    assert n1 == 0        # untouched


# ── age helper ───────────────────────────────────────────────────────────────
def test_backup_age_minutes(tmp_path):
    assert be.backup_age_minutes(root=str(tmp_path / "empty")) is None
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    be.create_backup(targets=targets, state_files=[], root=root)
    age = be.backup_age_minutes(root=root)
    assert age is not None and age < 5


def test_uncompressed_mode(tmp_path):
    targets = _targets(tmp_path)
    root = str(tmp_path / "backups")
    d = be.create_backup(targets=targets, state_files=[], root=root, compress=False)
    assert os.path.exists(os.path.join(d, "intraday.db"))
    ok, issues = be.verify_backup(d)
    assert ok, issues
