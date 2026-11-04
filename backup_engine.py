#!/usr/bin/env python3
# ─────────────────────────────────────────────────────────────
# backup_engine.py — Durable, verified, versioned state backups
#
# Part of the self-healing / self-preservation layer.
#
# Backs up every irreplaceable piece of trading state:
#   • the paper-trade ledgers (intraday + swing)
#   • the journal / market DB (real trades live here)
#   • the outcome / forward-validation store
#   • key JSON state files (sector rotation history, IPO watchlist, …)
#
# Design principles
#   • CONSISTENT: uses SQLite's Online Backup API, so a snapshot is
#     transaction-consistent even while cron is actively writing.
#   • VERIFIED: every backup is integrity-checked (PRAGMA integrity_check
#     + row counts) and sha256-summed; a corrupt copy is never trusted.
#   • VERSIONED: one timestamped directory per run, with retention.
#   • REVERSIBLE: restore() always takes a pre-restore safety snapshot
#     of the current live files first, so a restore can itself be undone.
#   • SELF-CONTAINED: stdlib only. No project imports → no circular-import
#     risk, and it keeps working even if the app code is broken.
#
# Architecture tier: DATA (stdlib only; imported by nothing critical).
#
# CLI:
#   python3 backup_engine.py                 # create + verify + prune
#   python3 backup_engine.py --list          # list backups
#   python3 backup_engine.py --verify [DIR]  # verify latest (or DIR)
#   python3 backup_engine.py --restore DIR [--only LABEL] [--dry-run]
#   python3 backup_engine.py --status        # newest backup + age + health
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

HOME = os.path.expanduser("~")
REPO = os.path.dirname(os.path.abspath(__file__))

# Where backups live — OUTSIDE the repo so they are never committed.
BACKUP_ROOT = os.environ.get(
    "SWING_BACKUP_ROOT", os.path.join(HOME, "swing_screener_backups")
)

# How many timestamped backups to keep (older ones are pruned).
DEFAULT_KEEP = int(os.environ.get("SWING_BACKUP_KEEP", "14"))

# SQLite databases to back up. Only those that exist are used.
DB_TARGETS: List[Tuple[str, str]] = [
    (os.path.join(HOME, "intraday_paper_trading.db"), "intraday_paper_trading"),
    (os.path.join(HOME, "swing_paper_trading.db"), "swing_paper_trading"),
    (os.path.join(HOME, "swing_screener_journal.db"), "swing_screener_journal"),
    (os.path.join(REPO, "data", "outcomes", "outcome_store.db"), "outcome_store"),
    (os.path.join(HOME, "options_paper_trading.db"), "options_paper_trading"),
    (os.path.join(HOME, "options_learning.db"), "options_learning"),
    (os.path.join(HOME, "options_oi_history.db"), "options_oi_history"),
    (os.path.join(HOME, "regime_history.db"), "regime_history"),
    (os.path.join(HOME, "learning_shadow.db"), "learning_shadow"),
    (os.path.join(HOME, "forward_test.db"), "forward_test"),
]

# Small JSON / text state files worth snapshotting alongside the DBs.
STATE_FILES: List[str] = [
    os.path.join(REPO, "sector_rotation_history.json"),
    os.path.join(REPO, "watchlist_ipo.json"),
]

MANIFEST_NAME = "manifest.json"
_TS_FMT = "%Y-%m-%dT%H-%M-%SZ"


# ── helpers ──────────────────────────────────────────────────────────────────
def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _sha256(path: str, _chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(_chunk), b""):
            h.update(block)
    return h.hexdigest()


def _sqlite_consistent_snapshot(src_path: str, dst_path: str) -> None:
    """Copy a live SQLite DB to dst_path using the Online Backup API.

    This is safe to run while other processes (cron) are writing to src.

    The destination is then normalised to DELETE journal mode. The backup
    API faithfully reproduces the source's journal mode, but a freshly
    created WAL-mode file cannot be opened read-only (SQLite must write the
    -wal/-shm sidecars), which breaks downstream integrity/rowcount probes
    and read-only restores. Normalising to a single-file rollback-journal DB
    makes the artifact portable and openable read-only everywhere.
    """
    # Read-only source connection (immutable-ish); dest is a fresh file.
    src = sqlite3.connect("file:%s?mode=ro" % src_path, uri=True, timeout=30)
    try:
        dst = sqlite3.connect(dst_path, timeout=30)
        try:
            src.backup(dst)  # atomic page-by-page consistent copy
            dst.execute("PRAGMA journal_mode=DELETE")  # normalise WAL -> single file
            dst.commit()
        finally:
            dst.close()
    finally:
        src.close()


def _gzip_file(src_path: str, dst_path: str, _chunk: int = 1 << 20) -> None:
    with open(src_path, "rb") as fin, gzip.open(dst_path, "wb", compresslevel=6) as fout:
        shutil.copyfileobj(fin, fout, _chunk)


def _gunzip_file(src_path: str, dst_path: str, _chunk: int = 1 << 20) -> None:
    with gzip.open(src_path, "rb") as fin, open(dst_path, "wb") as fout:
        shutil.copyfileobj(fin, fout, _chunk)


def _db_table_rowcounts(db_path: str) -> Dict[str, int]:
    """Return {table: rowcount} for a SQLite file (best effort)."""
    counts: Dict[str, int] = {}
    conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=30)
    try:
        cur = conn.cursor()
        tables = [
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        for t in tables:
            try:
                counts[t] = cur.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
            except sqlite3.Error:
                counts[t] = -1
    finally:
        conn.close()
    return counts


def _integrity_ok(db_path: str) -> bool:
    conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=30)
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        return bool(row) and row[0] == "ok"
    except sqlite3.Error:
        return False
    finally:
        conn.close()


# ── public API ───────────────────────────────────────────────────────────────
def create_backup(
    targets: Optional[List[Tuple[str, str]]] = None,
    state_files: Optional[List[str]] = None,
    root: Optional[str] = None,
    compress: bool = True,
) -> str:
    """Create one timestamped, verified backup directory. Returns its path."""
    targets = DB_TARGETS if targets is None else targets
    state_files = STATE_FILES if state_files is None else state_files
    root = BACKUP_ROOT if root is None else root

    stamp = _utc_now().strftime(_TS_FMT)
    backup_dir = os.path.join(root, stamp)
    os.makedirs(backup_dir, exist_ok=True)

    manifest: Dict[str, object] = {
        "created_at": _utc_now().isoformat(),
        "root": root,
        "compress": compress,
        "files": [],
    }

    # 1) Databases — consistent snapshot, then optional gzip.
    for src_path, label in targets:
        if not os.path.exists(src_path):
            continue
        with tempfile.TemporaryDirectory() as td:
            snap = os.path.join(td, label + ".db")
            _sqlite_consistent_snapshot(src_path, snap)
            rowcounts = _db_table_rowcounts(snap)
            integrity = _integrity_ok(snap)
            if compress:
                out_name = label + ".db.gz"
                _gzip_file(snap, os.path.join(backup_dir, out_name))
            else:
                out_name = label + ".db"
                shutil.copy2(snap, os.path.join(backup_dir, out_name))
        out_path = os.path.join(backup_dir, out_name)
        manifest["files"].append(
            {
                "name": out_name,
                "label": label,
                "kind": "sqlite",
                "source": src_path,
                "compressed": compress,
                "bytes": os.path.getsize(out_path),
                "sha256": _sha256(out_path),
                "integrity_ok": integrity,
                "rowcounts": rowcounts,
            }
        )

    # 2) State files — plain copy (small).
    for src_path in state_files:
        if not os.path.exists(src_path):
            continue
        out_name = os.path.basename(src_path)
        out_path = os.path.join(backup_dir, out_name)
        shutil.copy2(src_path, out_path)
        manifest["files"].append(
            {
                "name": out_name,
                "label": out_name,
                "kind": "file",
                "source": src_path,
                "compressed": False,
                "bytes": os.path.getsize(out_path),
                "sha256": _sha256(out_path),
            }
        )

    with open(os.path.join(backup_dir, MANIFEST_NAME), "w") as fh:
        json.dump(manifest, fh, indent=2)

    return backup_dir


def verify_backup(backup_dir: str) -> Tuple[bool, List[str]]:
    """Re-check a backup: manifest present, checksums match, DBs pass
    integrity_check and are non-empty. Returns (ok, issues)."""
    issues: List[str] = []
    manifest_path = os.path.join(backup_dir, MANIFEST_NAME)
    if not os.path.exists(manifest_path):
        return False, ["manifest.json missing"]

    with open(manifest_path) as fh:
        manifest = json.load(fh)

    entries = manifest.get("files", [])
    if not entries:
        issues.append("manifest lists no files")

    for entry in entries:
        name = entry.get("name")
        path = os.path.join(backup_dir, name)
        if not os.path.exists(path):
            issues.append("%s: file missing" % name)
            continue
        if entry.get("sha256") and _sha256(path) != entry["sha256"]:
            issues.append("%s: checksum mismatch (corrupt)" % name)
            continue
        if entry.get("kind") == "sqlite":
            with tempfile.TemporaryDirectory() as td:
                probe = os.path.join(td, "probe.db")
                try:
                    if entry.get("compressed"):
                        _gunzip_file(path, probe)
                    else:
                        shutil.copy2(path, probe)
                except OSError as exc:
                    issues.append("%s: cannot decompress (%s)" % (name, exc))
                    continue
                if not _integrity_ok(probe):
                    issues.append("%s: integrity_check failed" % name)
                total = sum(v for v in _db_table_rowcounts(probe).values() if v > 0)
                if total <= 0:
                    issues.append("%s: no rows in any table" % name)

    return (len(issues) == 0), issues


def list_backups(root: Optional[str] = None) -> List[str]:
    """Return backup directories, newest first."""
    root = BACKUP_ROOT if root is None else root
    if not os.path.isdir(root):
        return []
    dirs = [
        os.path.join(root, d)
        for d in os.listdir(root)
        if os.path.isdir(os.path.join(root, d))
        and os.path.exists(os.path.join(root, d, MANIFEST_NAME))
    ]
    return sorted(dirs, reverse=True)


def latest_backup(root: Optional[str] = None) -> Optional[str]:
    backups = list_backups(root)
    return backups[0] if backups else None


def prune_backups(keep: int = DEFAULT_KEEP, root: Optional[str] = None) -> List[str]:
    """Delete all but the newest `keep` backups. Returns removed dirs."""
    root = BACKUP_ROOT if root is None else root
    backups = list_backups(root)
    removed: List[str] = []
    for old in backups[keep:]:
        shutil.rmtree(old, ignore_errors=True)
        removed.append(old)
    return removed


def restore(
    backup_dir: str,
    targets: Optional[List[Tuple[str, str]]] = None,
    state_files: Optional[List[str]] = None,
    only: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, str]:
    """Restore files from a backup back to their live paths.

    Always takes a pre-restore safety snapshot of the CURRENT live files
    first (unless dry_run), so the restore itself is reversible.
    Returns {label: action}.
    """
    targets = DB_TARGETS if targets is None else targets
    state_files = STATE_FILES if state_files is None else state_files

    manifest_path = os.path.join(backup_dir, MANIFEST_NAME)
    if not os.path.exists(manifest_path):
        raise FileNotFoundError("No manifest in %s" % backup_dir)
    with open(manifest_path) as fh:
        manifest = json.load(fh)

    ok, issues = verify_backup(backup_dir)
    if not ok:
        raise RuntimeError("Refusing to restore from a bad backup: %s" % "; ".join(issues))

    label_to_live = {label: path for path, label in targets}
    for sf in state_files:
        label_to_live[os.path.basename(sf)] = sf

    actions: Dict[str, str] = {}

    # Pre-restore safety snapshot of current live state.
    if not dry_run:
        safety = create_backup(
            targets=targets,
            state_files=state_files,
            root=os.path.join(BACKUP_ROOT, "_pre_restore"),
        )
        actions["_safety_snapshot"] = safety

    for entry in manifest.get("files", []):
        label = entry.get("label")
        if only and label != only:
            continue
        live_path = label_to_live.get(label)
        if not live_path:
            actions[label] = "skipped (no live target)"
            continue
        src = os.path.join(backup_dir, entry["name"])
        if dry_run:
            actions[label] = "would restore -> %s" % live_path
            continue
        os.makedirs(os.path.dirname(live_path) or ".", exist_ok=True)
        if entry.get("compressed"):
            _gunzip_file(src, live_path)
        else:
            shutil.copy2(src, live_path)
        actions[label] = "restored -> %s" % live_path

    return actions


def backup_age_minutes(root: Optional[str] = None) -> Optional[float]:
    """Minutes since the newest backup, or None if there are none."""
    latest = latest_backup(root)
    if not latest:
        return None
    manifest_path = os.path.join(latest, MANIFEST_NAME)
    try:
        with open(manifest_path) as fh:
            created = json.load(fh)["created_at"]
        dt = datetime.fromisoformat(created)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (_utc_now() - dt).total_seconds() / 60.0
    except (OSError, ValueError, KeyError):
        return None


# ── CLI ──────────────────────────────────────────────────────────────────────
def _human_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%.1f%s" % (n, unit)
        n /= 1024.0
    return "%dB" % n


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Durable, verified state backups.")
    ap.add_argument("--list", action="store_true", help="list backups")
    ap.add_argument("--verify", nargs="?", const="__latest__", metavar="DIR",
                    help="verify latest (or DIR)")
    ap.add_argument("--restore", metavar="DIR", help="restore from DIR")
    ap.add_argument("--only", metavar="LABEL", help="restore only one label")
    ap.add_argument("--dry-run", action="store_true", help="show restore plan only")
    ap.add_argument("--keep", type=int, default=DEFAULT_KEEP, help="retention count")
    ap.add_argument("--no-compress", action="store_true", help="store DBs uncompressed")
    ap.add_argument("--status", action="store_true", help="show newest backup + health")
    args = ap.parse_args(argv)

    if args.list:
        for d in list_backups():
            print(d)
        return 0

    if args.status:
        latest = latest_backup()
        if not latest:
            print("No backups yet. Run: python3 backup_engine.py")
            return 0
        age = backup_age_minutes()
        ok, issues = verify_backup(latest)
        print("Latest backup : %s" % latest)
        print("Age           : %.0f min" % (age or 0))
        print("Health        : %s" % ("OK" if ok else "ISSUES: " + "; ".join(issues)))
        return 0 if ok else 1

    if args.verify is not None:
        target = latest_backup() if args.verify == "__latest__" else args.verify
        if not target:
            print("No backup to verify.")
            return 1
        ok, issues = verify_backup(target)
        print("VERIFY %s -> %s" % (target, "OK" if ok else "FAILED"))
        for i in issues:
            print("  - %s" % i)
        return 0 if ok else 1

    if args.restore:
        actions = restore(args.restore, only=args.only, dry_run=args.dry_run)
        for label, act in actions.items():
            print("  %-28s %s" % (label, act))
        return 0

    # Default: create + verify + prune.
    backup_dir = create_backup(compress=not args.no_compress)
    ok, issues = verify_backup(backup_dir)
    total = sum(
        e.get("bytes", 0)
        for e in json.load(open(os.path.join(backup_dir, MANIFEST_NAME)))["files"]
    )
    print("Backup created : %s" % backup_dir)
    print("Size           : %s" % _human_bytes(total))
    print("Verified       : %s" % ("OK" if ok else "FAILED — " + "; ".join(issues)))
    removed = prune_backups(keep=args.keep)
    if removed:
        print("Pruned         : %d old backup(s)" % len(removed))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
