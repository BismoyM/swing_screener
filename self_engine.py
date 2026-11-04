#!/usr/bin/env python3
"""
self_engine.py -- the coordinator / "brain" of the self-improving engine (loop 4).

It ties together the three specialised loops and reflects on their *combined*
state to form one coherent picture of system health:

    loop 1  backup_engine    -> durable self-backup (nightly)
    loop 2  self_healing     -> keep the three servers alive (watchdog)
    loop 3  learning_engine  -> learn from realised trade outcomes (shadow)

This module is STRICTLY read-only / recommend-only:
  * It NEVER restarts a server        -- loop 2's watchdog cron owns that.
  * It NEVER mutates a trading gate,  -- the "no auto-optimise" firewall:
    config value, or model               loop 3 only proposes; a human decides.
  * It only *reads* each loop's state, forms one verdict, appends a compact
    digest to an append-only ledger, and surfaces recommendations for a human.

"Learn from its own mistakes"
-----------------------------
The coordinator inspects loop 2's state file and its own past digests to judge
whether the engine's *own* actions are actually working:
  * a server that keeps being restarted  -> recurring crash, escalate for a
    root-cause fix (a restart loop must never silently mask a deeper failure);
  * a restart that FAILED                 -> manual intervention needed;
  * a backup that is stale across digests -> the nightly backup itself is broken.

Every dependency is injected with a real default so the whole thing is unit
-testable offline (no network, no real files).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

import backup_engine
import learning_engine
import self_healing

# --- tunables (env-overridable) ---------------------------------------------
DIGEST_LEDGER = os.environ.get(
    "SELF_ENGINE_LEDGER", str(os.path.join(os.path.expanduser("~"),
                                           "self_engine_digest.jsonl")))
LEDGER_KEEP = int(os.environ.get("SELF_ENGINE_LEDGER_KEEP", "500"))
# how many recent heal actions on one server before we escalate it as recurring
RESTART_ESCALATE_N = int(os.environ.get("SELF_ENGINE_RESTART_ESCALATE_N", "3"))
# reuse loop 2's freshness limit so backup health is judged identically
BACKUP_MAX_AGE_MIN = self_healing.BACKUP_MAX_AGE_MIN

SEV_ORDER = {"INFO": 0, "WARN": 1, "CRIT": 2}
_VERDICT_RANK = {"HEALTHY": 0, "DEGRADED": 1, "CRITICAL": 2}


# --- small helpers ----------------------------------------------------------
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime] = None) -> str:
    return (dt or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_heal_state() -> Dict:
    """Read loop 2's state file (restart history). {} if absent/unreadable."""
    try:
        with open(str(self_healing.STATE_FILE), "r") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# --- gatherers (one per loop; deps injected for testability) -----------------
def gather_backup(age_fn: Callable[[], Optional[float]] = backup_engine.backup_age_minutes,
                  latest_fn: Callable[[], Optional[str]] = backup_engine.latest_backup
                  ) -> Dict:
    age = age_fn()
    latest = latest_fn()
    if age is None:
        return {"ok": False, "age_min": None, "latest": latest,
                "detail": "no backup found"}
    ok = age <= BACKUP_MAX_AGE_MIN
    detail = "%.1fh old (limit %.0fh)" % (age / 60.0, BACKUP_MAX_AGE_MIN / 60.0)
    return {"ok": ok, "age_min": round(age, 1), "latest": latest,
            "detail": detail if ok else detail + " -- STALE"}


def gather_heal(check_fn: Callable[[], list] = self_healing.check,
                state_fn: Callable[[], Dict] = _load_heal_state) -> Dict:
    """Live read-only health probe (loop 2's check(), never run()/heal())."""
    checks = check_fn()
    slim = [{"name": c.name, "ok": c.ok, "severity": c.severity,
             "detail": c.detail} for c in checks]
    worst = "INFO"
    for c in slim:
        if not c["ok"] and SEV_ORDER.get(c["severity"], 0) > SEV_ORDER[worst]:
            worst = c["severity"]
    servers_down = [c["name"] for c in slim
                    if c["name"].startswith("server:") and not c["ok"]]
    state = state_fn() or {}
    restarts = {}
    for name, rec in (state.get("servers") or {}).items():
        restarts[name] = {
            "count": rec.get("restart_count", 0),
            "last_restart": rec.get("last_restart"),
            "last_result": rec.get("last_result"),
        }
    return {"worst": worst, "checks": slim,
            "servers_down": [s.split(":", 1)[-1] for s in servers_down],
            "restarts": restarts,
            "history": (state.get("history") or [])[-20:]}


def gather_learn(refresh: bool = False,
                 list_fn: Callable[..., List[Dict]] = learning_engine.list_recommendations,
                 generate_fn: Callable[..., list] = learning_engine.generate) -> Dict:
    """Read the shadow ledger (loop 3). refresh=True re-derives first.

    Surfaces the evidence tier (OBSERVED<SUGGESTIVE<REPEATED<ROBUST) so the
    digest never presents a small-sample pattern as stronger than it is, and
    lists which proposals a human has promoted to FORWARD_TEST."""
    if refresh:
        try:
            generate_fn()
        except Exception:  # never let a learning hiccup break the digest
            pass
    open_recs = list_fn("PROPOSED")
    top = [{"key": r.get("key"), "title": r.get("title"),
            "severity": r.get("severity"), "confidence": r.get("confidence"),
            "sample_size": r.get("sample_size"),
            "evidence_tier": r.get("evidence_tier") or "OBSERVED"}
           for r in open_recs[:5]]
    # whole-ledger view (any status) for tier + candidate breakdowns
    try:
        all_recs = list_fn(None)
    except Exception:
        all_recs = open_recs
    tier_names = ("OBSERVED", "SUGGESTIVE", "REPEATED", "ROBUST")
    tiers = {t: sum(1 for r in all_recs
                    if (r.get("evidence_tier") or "OBSERVED") == t)
             for t in tier_names}
    forward_test = [{"key": r.get("key"), "title": r.get("title"),
                     "evidence_tier": r.get("evidence_tier") or "OBSERVED"}
                    for r in all_recs if r.get("status") == "FORWARD_TEST"]
    return {"open_proposals": len(open_recs), "top": top,
            "tiers": tiers, "forward_test": forward_test}


# --- reflection: learn from the engine's OWN actions ------------------------
def _meta_insights(heal: Dict, prev_digests: List[Dict]) -> List[Dict]:
    """Judge whether the engine's own healing/backup is actually working."""
    out: List[Dict] = []

    # 1. a restart that outright FAILED -> manual intervention
    for name, rec in (heal.get("restarts") or {}).items():
        res = str(rec.get("last_result") or "")
        if "FAIL" in res.upper():
            out.append({"severity": "CRIT",
                        "text": "self-heal of %s last FAILED (%s) -- manual "
                                "intervention needed" % (name, res)})

    # 2. recurring restarts of the same server -> root-cause, don't band-aid
    churn: Dict[str, int] = {}
    for h in heal.get("history") or []:
        for act in h.get("actions") or []:
            nm = act.split(":", 1)[0]
            churn[nm] = churn.get(nm, 0) + 1
    for name, n in churn.items():
        if n >= RESTART_ESCALATE_N:
            out.append({"severity": "WARN",
                        "text": "self-heal restarted %s %dx recently -- "
                                "recurring crash; root-cause it (auto-heal is "
                                "only a band-aid)" % (name, n)})

    # 3. backup stale across consecutive digests -> the backup itself is broken
    prev_backup_ok = None
    if prev_digests:
        prev_backup_ok = ((prev_digests[-1].get("loops") or {})
                          .get("backup", {}) or {}).get("ok")
    # (current backup ok is evaluated by the caller via verdict; here we only
    #  flag the *streak* which needs history)
    out_backup_streak = prev_backup_ok is False
    if out_backup_streak:
        out.append({"severity": "WARN",
                    "text": "backup was stale on the previous digest too -- "
                            "verify the nightly backup cron is running"})

    return out


def _learn_drift(learn: Dict, prev_digests: List[Dict]) -> Optional[Dict]:
    if not prev_digests:
        return None
    prev = ((prev_digests[-1].get("loops") or {}).get("learn", {}) or {})
    prev_n = prev.get("open_proposals")
    now_n = learn.get("open_proposals", 0)
    if isinstance(prev_n, int) and now_n > prev_n:
        return {"severity": "INFO",
                "text": "learning surfaced %d new proposal(s) since the last "
                        "digest (%d -> %d)" % (now_n - prev_n, prev_n, now_n)}
    return None


# --- verdict + recommendations ----------------------------------------------
def _verdict(backup: Dict, heal: Dict, meta: List[Dict]) -> str:
    worst_meta = "INFO"
    for m in meta:
        if SEV_ORDER.get(m["severity"], 0) > SEV_ORDER[worst_meta]:
            worst_meta = m["severity"]
    if heal["worst"] == "CRIT" or backup["age_min"] is None or worst_meta == "CRIT":
        return "CRITICAL"
    if heal["worst"] == "WARN" or not backup["ok"] or worst_meta == "WARN":
        return "DEGRADED"
    return "HEALTHY"


def _recommendations(backup: Dict, heal: Dict, learn: Dict,
                     meta: List[Dict]) -> List[str]:
    recs: List[str] = []
    for name in heal.get("servers_down") or []:
        recs.append("Server '%s' is DOWN -- the watchdog will attempt a "
                    "restart within 15 min; escalate if it persists." % name)
    if backup["age_min"] is None:
        recs.append("No backup found -- run: python3 backup_engine.py")
    elif not backup["ok"]:
        recs.append("Latest backup is stale (%s) -- run: python3 "
                    "backup_engine.py" % backup["detail"])
    for m in meta:
        recs.append(m["text"])
    n = learn.get("open_proposals", 0)
    if n:
        recs.append("%d shadow trading proposal(s) await review "
                    "(recommend-only) -- python3 learning_engine.py --list; "
                    "decide with set_status(key, 'ACCEPTED'|'REJECTED')." % n)
    ft = learn.get("forward_test") or []
    if ft:
        tiers = ", ".join("%s [%s]" % (c.get("key"), c.get("evidence_tier"))
                          for c in ft)
        recs.append("%d hypothesis(es) in forward-test (recommend-only): %s -- "
                    "evidence accrues nightly; re-audit readiness: python3 "
                    "forward_test.py --audit." % (len(ft), tiers))
    if not recs:
        recs.append("All systems healthy -- no action required.")
    return recs


# --- ledger (append-only history the brain reasons over) --------------------
def _read_history(path: str = DIGEST_LEDGER, n: int = 30) -> List[Dict]:
    if not os.path.exists(path):
        return []
    out: List[Dict] = []
    try:
        with open(path, "r") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []
    return out[-n:]


def _slim_for_ledger(digest: Dict) -> Dict:
    """Store a compact record (drop the verbose per-check list)."""
    loops = digest.get("loops", {})
    return {
        "at": digest["at"],
        "verdict": digest["verdict"],
        "loops": {
            "backup": {"ok": loops.get("backup", {}).get("ok"),
                       "age_min": loops.get("backup", {}).get("age_min")},
            "heal": {"worst": loops.get("heal", {}).get("worst"),
                     "servers_down": loops.get("heal", {}).get("servers_down")},
            "learn": {"open_proposals": loops.get("learn", {}).get("open_proposals")},
        },
        "meta": [m["text"] for m in digest.get("meta", [])],
    }


def gather_apply() -> Dict:
    """Loop 5 state: what the act lane has changed, and what it is watching.

    Defensive by design -- the coordinator's digest must never fail because the
    newest loop is unavailable.
    """
    try:
        import apply_engine
        st = apply_engine.status()
        st["ok"] = True
        return st
    except Exception as exc:
        return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc),
                "autopilot_enabled": None, "active_count": 0,
                "actionable_now": 0, "blocked_count": 0, "changes_tracked": 0}


def record_digest(digest: Dict, path: str = DIGEST_LEDGER,
                  keep: int = LEDGER_KEEP) -> None:
    rec = _slim_for_ledger(digest)
    existing = _read_history(path, n=keep - 1) if os.path.exists(path) else []
    existing.append(rec)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w") as fh:
            for r in existing[-keep:]:
                fh.write(json.dumps(r) + "\n")
        os.replace(tmp, path)
    except OSError:
        pass


# --- top-level orchestration ------------------------------------------------
def build_digest(refresh_learning: bool = False,
                 history_path: str = DIGEST_LEDGER) -> Dict:
    prev = _read_history(history_path, n=10)
    backup = gather_backup()
    heal = gather_heal()
    learn = gather_learn(refresh=refresh_learning)
    act = gather_apply()

    meta = _meta_insights(heal, prev)
    drift = _learn_drift(learn, prev)
    if drift:
        meta.append(drift)

    verdict = _verdict(backup, heal, meta)
    recs = _recommendations(backup, heal, learn, meta)

    return {
        "at": _iso(),
        "verdict": verdict,
        "loops": {"backup": backup, "heal": heal, "learn": learn, "act": act},
        "meta": meta,
        "recommendations": recs,
    }


def run(refresh_learning: bool = False, record: bool = True) -> Dict:
    digest = build_digest(refresh_learning=refresh_learning)
    if record:
        record_digest(digest)
    return digest


# --- presentation -----------------------------------------------------------
def _print_digest(d: Dict) -> None:
    icon = {"HEALTHY": "OK ", "DEGRADED": "!! ", "CRITICAL": "XX "}
    print("self-engine digest @ %s" % d["at"])
    print("=" * 64)
    print("  VERDICT: %s %s" % (icon.get(d["verdict"], "?? "), d["verdict"]))
    print("-" * 64)

    b = d["loops"]["backup"]
    print("  backup   : %s  %s" % ("OK " if b["ok"] else "!! ", b["detail"]))

    h = d["loops"]["heal"]
    print("  servers  : worst=%s" % h["worst"])
    for c in h["checks"]:
        if c["name"].startswith("server:"):
            print("      %s %-10s %s" % ("OK " if c["ok"] else "XX ",
                                         c["name"].split(":", 1)[-1],
                                         c["detail"]))

    lr = d["loops"]["learn"]
    print("  learning : %d open proposal(s) [recommend-only]"
          % lr["open_proposals"])
    tiers = lr.get("tiers") or {}
    if tiers:
        print("      evidence tiers: " + "  ".join(
            "%s=%d" % (t, tiers.get(t, 0))
            for t in ("OBSERVED", "SUGGESTIVE", "REPEATED", "ROBUST")))
    for t in lr["top"]:
        print("      [%s] %s (n=%s, tier=%s)"
              % (t["severity"], t["title"], t["sample_size"],
                 t.get("evidence_tier", "OBSERVED")))
    for c in lr.get("forward_test") or []:
        print("      -> forward-test: %s [%s]"
              % (c.get("key"), c.get("evidence_tier")))

    ac = d["loops"].get("act") or {}
    if not ac.get("ok"):
        print("  acting   : unavailable (%s)" % ac.get("error", "unknown"))
    else:
        mode = "ON" if ac.get("autopilot_enabled") else "OFF (report-only)"
        print("  acting   : autopilot %s | %d override(s) active | %d actionable now"
              % (mode, ac.get("active_count", 0), ac.get("actionable_now", 0)))
        for param, value in sorted((ac.get("active_overrides") or {}).items()):
            print("      %-22s = %s" % (param, value))
        last = ac.get("last_change")
        if last:
            print("      last: %s %s=%s (%s)"
                  % (last.get("action"), last.get("param"),
                     last.get("value"), last.get("at")))
        sh = ac.get("shadow") or {}
        if sh.get("recorded"):
            print("      shadow   : %d declined recorded, %d scored, %d restore "
                  "candidate(s)" % (sh.get("recorded", 0), sh.get("scored", 0),
                                    sh.get("restore_proposals", 0)))

    if d["meta"]:
        print("-" * 64)
        print("  self-reflection (learn from own actions):")
        for m in d["meta"]:
            print("      [%s] %s" % (m["severity"], m["text"]))

    print("-" * 64)
    print("  recommendations:")
    for r in d["recommendations"]:
        print("      - %s" % r)


def notify_if_noteworthy(d: Dict, force: bool = False) -> Optional[str]:
    """Push a short brain report to Telegram, but only when it matters.

    The failure mode this exists to prevent is loop 3's: the analysis was
    correct, ran nightly for months, and nobody read it. A digest that is always
    sent gets muted, so this is deliberately quiet -- it speaks only when the
    brain changed something, undid something, or needs a human decision.
    Never raises: notification must not be able to break the digest.
    """
    try:
        act = (d.get("loops") or {}).get("act") or {}
        lines: List[str] = []

        for ch in act.get("recent_changes") or []:
            if ch.get("action") == "rollback":
                lines.append("reverted <b>%s</b> -- %.0f/trade vs %.0f baseline "
                             "over %d trades"
                             % (ch.get("param"), ch.get("after_avg_net") or 0,
                                ch.get("baseline_avg_net") or 0,
                                ch.get("trades") or 0))
            elif ch.get("action") == "apply":
                lines.append("applied <b>%s = %s</b>\n  %s"
                             % (ch.get("param"), ch.get("value"),
                                ch.get("reason") or ""))

        verdict = d.get("verdict")
        if verdict in ("DEGRADED", "CRITICAL"):
            lines.append("system verdict: <b>%s</b>" % verdict)

        if not lines and not force:
            return None

        active = act.get("active_overrides") or {}
        body = ["<b>Brain report</b> %s" % d.get("at", "")]
        body += lines or ["nothing changed."]
        if active:
            body.append("\nactive overrides: " + ", ".join(
                "%s=%s" % (k, v) for k, v in sorted(active.items())))
        if act.get("actionable_now"):
            body.append("%d proposal(s) now clear the bar." % act["actionable_now"])

        import notify
        return notify.send_telegram("\n".join(body))
    except Exception as exc:                      # never break the digest
        return "notify failed: %s" % exc


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Self-improving engine coordinator (read-only brain)")
    ap.add_argument("--json", action="store_true",
                    help="machine-readable JSON output")
    ap.add_argument("--no-record", action="store_true",
                    help="do not append this digest to the ledger")
    ap.add_argument("--refresh-learning", action="store_true",
                    help="re-derive shadow recommendations before reporting")
    ap.add_argument("--history", type=int, metavar="N", default=0,
                    help="print the last N digests from the ledger and exit")
    ap.add_argument("--notify", action="store_true",
                    help="send a Telegram report if anything is noteworthy")
    ap.add_argument("--notify-force", action="store_true",
                    help="send a Telegram report even if nothing changed")
    args = ap.parse_args(argv)

    if args.history:
        hist = _read_history(n=args.history)
        if args.json:
            print(json.dumps(hist, indent=2))
        elif not hist:
            print("No digest history yet.")
        else:
            for r in hist:
                dn = ",".join(r.get("loops", {}).get("heal", {})
                              .get("servers_down") or []) or "-"
                print("%s  %-9s down=%s  proposals=%s"
                      % (r.get("at"), r.get("verdict"), dn,
                         r.get("loops", {}).get("learn", {})
                         .get("open_proposals")))
        return 0

    digest = run(refresh_learning=args.refresh_learning,
                 record=not args.no_record)

    if args.json:
        print(json.dumps(digest, indent=2))
    else:
        _print_digest(digest)

    if args.notify or args.notify_force:
        sent = notify_if_noteworthy(digest, force=args.notify_force)
        if sent:
            print("  notify: %s" % sent)

    # exit code mirrors severity so cron/monitoring can alert on it
    return {"HEALTHY": 0, "DEGRADED": 1, "CRITICAL": 2}.get(digest["verdict"], 0)


if __name__ == "__main__":
    sys.exit(main())
