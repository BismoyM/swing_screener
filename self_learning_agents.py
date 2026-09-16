#!/usr/bin/env python3
"""self_learning_agents.py -- a MULTI-AGENT self-learning / self-improving layer
for the OPTIONS book and the INTRADAY book.

WHAT THIS ADDS
    The project already has two domain learners, each excellent in isolation but
    unaware of the other:

        learning_engine.py   -- learns from the realised INTRADAY paper book and
                                 proposes entry-gate / setup-whitelist changes.
        options_learning.py  -- accrues tiered evidence for OPTIONS hypotheses
                                 (wall ratio, confluence tolerance, ...).

    self_engine.py (loop 4) coordinates the platform's health loops but only ever
    reads the *intraday-equity* learner; the options learner is invisible to it.

    This module closes that gap with a small MULTI-AGENT design:

        IntradayLearningAgent  wraps learning_engine  (domain = INTRADAY)
        OptionsLearningAgent   wraps options_learning (domain = OPTIONS)
        Coordinator            runs every agent, NORMALISES their heterogeneous
                               outputs into one proposal schema, ranks them across
                               domains, forms a single verdict + cross-domain
                               reflection, and appends a digest to a ledger.

    Each agent has the SAME contract -- learn() / proposals() / status() -- so new
    domains (swing, overnight, ...) can be added by writing one more subclass; the
    Coordinator needs no change.

THE FIREWALL (inherited, non-negotiable)
    Both underlying engines are recommend-only: "no stored outcome is ever used
    to auto-optimise any model." This orchestrator preserves that exactly.

        * It NEVER mutates a trading gate, config constant, model or position.
        * learn() only re-derives the existing SHADOW ledgers (proposals) and
          folds realised paper outcomes into the out-of-sample evidence pool.
        * proposals() are ranked *suggestions* for a human; acting on one is an
          explicit, out-of-band human decision (set_status / promote).

    In-sample analysis is capped at SUGGESTIVE; REPEATED / ROBUST are earned only
    from prospective (paper / forward) evidence. The Coordinator surfaces that
    honesty rather than hiding it, so a small-sample pattern is never dressed up
    as proven.

CLI
    python3 self_learning_agents.py              # refresh + digest (records)
    python3 self_learning_agents.py --no-refresh # read current state only
    python3 self_learning_agents.py --status     # per-agent status
    python3 self_learning_agents.py --list       # ranked cross-domain proposals
    python3 self_learning_agents.py --json        # full digest as JSON
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger("self_learning_agents")

# Append-only digest ledger the coordinator reasons over across runs (drift,
# maturing evidence). Kept out of the repo, like the other shadow ledgers.
DIGEST_LEDGER = os.environ.get(
    "SELF_LEARNING_LEDGER",
    os.path.expanduser("~/self_learning_agents.jsonl"))
LEDGER_KEEP = int(os.environ.get("SELF_LEARNING_LEDGER_KEEP", "60"))

# Shared vocabulary (kept local so this module has no hard import-time coupling).
TIER_ORDER = {"OBSERVED": 0, "SUGGESTIVE": 1, "REPEATED": 2, "ROBUST": 3}
SEV_ORDER = {"INFO": 0, "WARN": 1, "CRIT": 2}
_TIER_NAMES = ("OBSERVED", "SUGGESTIVE", "REPEATED", "ROBUST")

FIREWALL = ("recommend-only -- nothing here mutates any gate, config, model or "
            "position; proposals are ranked suggestions a human accepts or "
            "rejects out-of-band")


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _tier_rank(tier: Optional[str]) -> int:
    return TIER_ORDER.get((tier or "OBSERVED").upper(), 0)


# ---------------------------------------------------------------------------
# agent base
# ---------------------------------------------------------------------------
class SelfLearningAgent:
    """One domain's self-learning specialist.

    Subclasses implement three verbs and nothing else:

        learn()      -- ingest the latest realised outcomes into the domain's own
                        recommend-only shadow ledger (the "self-improving" step).
        proposals()  -- return the domain's open suggestions, NORMALISED to the
                        common schema below.
        status()     -- a compact health/summary block for a dashboard.

    Every method is defensively wrapped by the Coordinator, so a failure in one
    domain degrades that agent only -- never the whole digest.
    """

    name: str = "agent"
    domain: str = "GENERIC"

    # normalized proposal schema (documentation only):
    #   agent, domain, key, title, param, current, suggested,
    #   evidence_tier, severity, confidence, sample_size, forward,
    #   in_sample_capped, detail, status, rank_score
    def learn(self) -> Dict[str, Any]:
        raise NotImplementedError

    def proposals(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def status(self) -> Dict[str, Any]:
        raise NotImplementedError

    # -- shared ranking so cross-domain ordering is consistent --------------
    @staticmethod
    def rank_score(p: Dict[str, Any]) -> float:
        """Order proposals so the strongest, most trustworthy float up.

        The firewall's values decide the weights: a higher evidence tier and
        genuinely prospective (forward / realised) evidence matter more than a
        big in-sample delta, which is exactly how overfitting is avoided.
        """
        tier_w = _tier_rank(p.get("evidence_tier")) * 100.0
        sev_w = SEV_ORDER.get((p.get("severity") or "INFO").upper(), 0) * 25.0
        fwd_w = 40.0 if p.get("forward") else 0.0
        n = min(int(p.get("sample_size") or 0), 40) * 0.5
        # in-sample-only evidence is nudged down so it never outranks a
        # same-tier proposal that has real prospective support
        cap_pen = -15.0 if p.get("in_sample_capped") else 0.0
        return round(tier_w + sev_w + fwd_w + n + cap_pen, 2)


# ---------------------------------------------------------------------------
# intraday agent  (wraps learning_engine.py)
# ---------------------------------------------------------------------------
class IntradayLearningAgent(SelfLearningAgent):
    name = "intraday"
    domain = "INTRADAY"

    def __init__(self, engine=None):
        if engine is None:
            import learning_engine as engine
        self.engine = engine

    def learn(self) -> Dict[str, Any]:
        """Re-derive shadow proposals from the latest realised intraday book."""
        recs = self.engine.generate(persist=True)
        return {"derived": len(recs)}

    def proposals(self) -> List[Dict[str, Any]]:
        rows = self.engine.list_recommendations("PROPOSED")
        return [self._norm(r) for r in rows]

    def status(self) -> Dict[str, Any]:
        try:
            n_trades = len(self.engine.load_closed_trades())
        except Exception:
            n_trades = None
        open_recs = self.engine.list_recommendations("PROPOSED")
        try:
            all_recs = self.engine.list_recommendations(None)
        except Exception:
            all_recs = open_recs
        tiers = {t: sum(1 for r in all_recs
                        if (r.get("evidence_tier") or "OBSERVED") == t)
                 for t in _TIER_NAMES}
        forward = [r.get("key") for r in all_recs
                   if r.get("status") == "FORWARD_TEST"]
        return {
            "agent": self.name, "domain": self.domain,
            "source": "intraday paper book (realised)",
            "sample": n_trades, "sample_label": "closed trades",
            "open_proposals": len(open_recs),
            "tiers": tiers, "forward_test": forward,
        }

    def _norm(self, r: Dict[str, Any]) -> Dict[str, Any]:
        impact = r.get("expected_impact") or ""
        ev = r.get("evidence") or ""
        detail = impact if not ev else ("%s -- %s" % (impact, ev) if impact else ev)
        p = {
            "agent": self.name, "domain": self.domain,
            "key": r.get("key"), "title": r.get("title"),
            "param": r.get("param"), "current": r.get("current"),
            "suggested": r.get("suggested"),
            "evidence_tier": (r.get("evidence_tier") or "OBSERVED").upper(),
            "severity": (r.get("severity") or "INFO").upper(),
            "confidence": (r.get("confidence") or "LOW").upper(),
            "sample_size": int(r.get("sample_size") or 0),
            # intraday proposals come from the realised paper book -> the
            # evidence is prospective (real money), so it counts as forward.
            "forward": True,
            "in_sample_capped": False,
            "detail": detail.strip(" -"),
            "status": r.get("status") or "PROPOSED",
        }
        p["rank_score"] = self.rank_score(p)
        return p


# ---------------------------------------------------------------------------
# options agent  (wraps options_learning.py)
# ---------------------------------------------------------------------------
class OptionsLearningAgent(SelfLearningAgent):
    name = "options"
    domain = "OPTIONS"

    def __init__(self, engine=None):
        if engine is None:
            import options_learning as engine
        self.engine = engine

    def learn(self) -> Dict[str, Any]:
        """Fold any newly-closed options paper trades into the forward (out-of-
        sample) evidence pool. This is the only source that can lift a
        hypothesis above SUGGESTIVE, and it is read-only against the book."""
        try:
            return self.engine.accumulate_from_paper() or {}
        except Exception as e:  # book may be empty / unavailable -- non-fatal
            return {"written": 0, "note": "%s: %s" % (type(e).__name__, e)}

    def proposals(self) -> List[Dict[str, Any]]:
        rows = self.engine.summary()
        # only surface hypotheses that actually carry evidence
        return [self._norm(r) for r in rows if (r.get("observations") or 0) > 0]

    def status(self) -> Dict[str, Any]:
        rep = self.engine.report()
        counts = rep.get("tier_counts") or {}
        tiers = {t: int(counts.get(t, 0)) for t in _TIER_NAMES}
        rows = rep.get("rows") or []
        forward_obs = sum(int(r.get("forward_obs") or 0) for r in rows)
        return {
            "agent": self.name, "domain": self.domain,
            "source": "options paper book + backtests (tiered evidence)",
            "sample": rep.get("hypotheses_tracked"),
            "sample_label": "hypotheses tracked",
            "open_proposals": sum(1 for r in rows
                                  if (r.get("observations") or 0) > 0),
            "tiers": tiers, "robust": rep.get("robust") or [],
            "forward_observations": forward_obs,
        }

    def _norm(self, r: Dict[str, Any]) -> Dict[str, Any]:
        tier = (r.get("tier") or "OBSERVED").upper()
        fwd = int(r.get("forward_obs") or 0) > 0
        best_v = r.get("best_variant")
        best_d = r.get("best_delta")
        # a hypothesis is only "louder" than informational once its edge persists
        # out-of-sample (REPEATED/ROBUST); until then it's a research question.
        severity = "WARN" if (_tier_rank(tier) >= TIER_ORDER["REPEATED"]
                              and (best_d or 0) > 0) else "INFO"
        obs = int(r.get("observations") or 0)
        fobs = int(r.get("forward_obs") or 0)
        confidence = ("HIGH" if fobs >= 5 else
                      "MEDIUM" if obs >= 10 else "LOW")
        bits = []
        if best_v is not None and best_d is not None:
            bits.append(f"best variant {best_v} ({best_d:+,.0f} vs current "
                        f"{r.get('current')})")
        if r.get("trades"):
            bits.append(f"{int(r['trades']):,} trades over {obs} observation(s)")
        if fobs == 0:
            bits.append("0 forward obs -- in-sample only")
        detail = "; ".join(bits) or (r.get("note") or "")
        p = {
            "agent": self.name, "domain": self.domain,
            "key": r.get("key"), "title": r.get("title"),
            "param": r.get("param"), "current": r.get("current"),
            "suggested": None if best_v is None else str(best_v),
            "evidence_tier": tier,
            "severity": severity,
            "confidence": confidence,
            "sample_size": obs,
            "forward": fwd,
            "in_sample_capped": bool(r.get("capped_in_sample")),
            "detail": detail,
            "status": "RESEARCH",
        }
        p["rank_score"] = self.rank_score(p)
        return p


# ---------------------------------------------------------------------------
# coordinator  (the multi-agent brain)
# ---------------------------------------------------------------------------
class Coordinator:
    """Runs every agent, normalises + ranks their proposals across domains, and
    forms one coherent verdict + reflection. Read-only / recommend-only."""

    def __init__(self, agents: Optional[List[SelfLearningAgent]] = None):
        self.agents = agents if agents is not None else _default_agents()

    # -- safe agent invocation ---------------------------------------------
    @staticmethod
    def _safe(fn: Callable[[], Any], default: Any) -> Any:
        try:
            return fn(), None
        except Exception as e:  # one domain must never break the digest
            log.warning("agent call failed: %s", e)
            return default, "%s: %s" % (type(e).__name__, e)

    def gather(self, refresh: bool = True) -> Dict[str, Any]:
        agent_blocks: List[Dict[str, Any]] = []
        all_props: List[Dict[str, Any]] = []
        for ag in self.agents:
            errors: Dict[str, str] = {}
            if refresh:
                res, err = self._safe(ag.learn, {})
                if err:
                    errors["learn"] = err
            else:
                res = {"skipped": True}
            status, err = self._safe(ag.status, {})
            if err:
                errors["status"] = err
            props, err = self._safe(ag.proposals, [])
            if err:
                errors["proposals"] = err
            props = props or []
            all_props.extend(props)
            agent_blocks.append({
                "agent": ag.name, "domain": ag.domain,
                "ok": not errors,
                "learn": res, "status": status,
                "proposal_count": len(props),
                "errors": errors or None,
            })
        all_props.sort(key=lambda p: -float(p.get("rank_score") or 0))
        return {"agents": agent_blocks, "proposals": all_props}

    # -- reflection ---------------------------------------------------------
    def _meta(self, agents: List[Dict], proposals: List[Dict],
              prev: List[Dict]) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []

        # 1. best evidence maturity reached across ALL domains
        best_tier = max((_tier_rank(p.get("evidence_tier")) for p in proposals),
                        default=-1)
        if best_tier >= TIER_ORDER["ROBUST"]:
            out.append({"severity": "INFO",
                        "text": "at least one hypothesis is ROBUST (persists "
                                "out-of-sample with a CI clear of zero) -- a "
                                "human may consider forward-testing a change."})
        elif best_tier == TIER_ORDER["SUGGESTIVE"]:
            out.append({"severity": "INFO",
                        "text": "strongest evidence is SUGGESTIVE -- enough "
                                "sample and a direction, but nothing yet proven "
                                "out-of-sample; keep accruing before any change."})

        # 2. options resting entirely on in-sample backtests
        opt = next((a for a in agents if a["domain"] == "OPTIONS"), None)
        if opt and (opt.get("status") or {}).get("forward_observations") == 0:
            out.append({"severity": "WARN",
                        "text": "options evidence is 100% in-sample (0 forward "
                                "observations); the options paper book is too "
                                "young to confirm any edge -- tiers are capped "
                                "at SUGGESTIVE by the firewall."})

        # 3. intraday realised-loss signals worth a human's eyes
        intr = next((a for a in agents if a["domain"] == "INTRADAY"), None)
        if intr:
            n = (intr.get("status") or {}).get("open_proposals") or 0
            if n:
                out.append({"severity": "WARN",
                            "text": "intraday learning flags %d realised-loss "
                                    "pattern(s) from the paper book to review "
                                    "(recommend-only)." % n})

        # 4. drift vs the previous digest
        if prev:
            prev_n = ((prev[-1].get("totals") or {}).get("proposals"))
            now_n = len(proposals)
            if isinstance(prev_n, int) and now_n > prev_n:
                out.append({"severity": "INFO",
                            "text": "agents surfaced %d new proposal(s) since "
                                    "the last digest (%d -> %d)."
                                    % (now_n - prev_n, prev_n, now_n)})

        # 5. any agent degraded
        for a in agents:
            if not a["ok"]:
                out.append({"severity": "CRIT",
                            "text": "%s agent degraded: %s"
                                    % (a["domain"], a.get("errors"))})
        return out

    def _verdict(self, agents: List[Dict], proposals: List[Dict]) -> str:
        if any(not a["ok"] for a in agents):
            return "DEGRADED"
        if not proposals:
            return "INSUFFICIENT_DATA"
        best_tier = max(_tier_rank(p.get("evidence_tier")) for p in proposals)
        if best_tier >= TIER_ORDER["REPEATED"]:
            return "MATURING"          # evidence graduating out-of-sample
        if best_tier == TIER_ORDER["SUGGESTIVE"]:
            return "LEARNING"          # actionable, sample-backed, not yet proven
        return "OBSERVING"             # still gathering small-sample signals

    def _recommendations(self, verdict: str, agents: List[Dict],
                         proposals: List[Dict], meta: List[Dict]) -> List[str]:
        recs: List[str] = []
        if verdict == "INSUFFICIENT_DATA":
            recs.append("No proposals yet -- let the paper books accrue closed "
                        "trades, then re-run: python3 self_learning_agents.py")
        top = proposals[:3]
        for p in top:
            recs.append("[%s/%s] %s -- review param '%s' (current %s -> %s); %s"
                        % (p["domain"], p["evidence_tier"], p["title"],
                           p.get("param"), p.get("current"),
                           p.get("suggested"), p.get("detail")))
        for m in meta:
            if m["severity"] in ("WARN", "CRIT"):
                recs.append(m["text"])
        recs.append("Firewall: nothing above is applied automatically. Promote "
                    "a proposal only by an explicit human decision "
                    "(learning_engine.set_status / options_learning review).")
        return recs

    # -- top-level ----------------------------------------------------------
    def run(self, refresh: bool = True, record: bool = True) -> Dict[str, Any]:
        prev = _read_ledger(path=DIGEST_LEDGER, n=10)
        g = self.gather(refresh=refresh)
        agents, proposals = g["agents"], g["proposals"]
        meta = self._meta(agents, proposals, prev)
        verdict = self._verdict(agents, proposals)
        by_domain: Dict[str, int] = {}
        for p in proposals:
            by_domain[p["domain"]] = by_domain.get(p["domain"], 0) + 1
        digest = {
            "at": _now_iso(),
            "verdict": verdict,
            "agents": agents,
            "proposals": proposals,
            "meta": meta,
            "recommendations": self._recommendations(verdict, agents,
                                                     proposals, meta),
            "totals": {"agents": len(agents), "proposals": len(proposals),
                       "by_domain": by_domain},
            "firewall": FIREWALL,
        }
        if record:
            _append_ledger(digest, path=DIGEST_LEDGER)
        return digest


def _default_agents() -> List[SelfLearningAgent]:
    agents: List[SelfLearningAgent] = []
    for cls in (IntradayLearningAgent, OptionsLearningAgent):
        try:
            agents.append(cls())
        except Exception as e:  # a missing engine disables only its agent
            log.warning("could not construct %s: %s", cls.__name__, e)
    return agents


# ---------------------------------------------------------------------------
# append-only ledger
# ---------------------------------------------------------------------------
def _slim(digest: Dict[str, Any]) -> Dict[str, Any]:
    """A compact row for the ledger -- enough for drift/meta, not the full body."""
    return {
        "at": digest.get("at"),
        "verdict": digest.get("verdict"),
        "totals": digest.get("totals"),
        "top": [{"domain": p["domain"], "key": p["key"],
                 "tier": p["evidence_tier"], "severity": p["severity"]}
                for p in (digest.get("proposals") or [])[:5]],
        "meta": [m["text"] for m in (digest.get("meta") or [])],
    }


def _read_ledger(path: str = DIGEST_LEDGER, n: int = 30) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    out: List[Dict[str, Any]] = []
    try:
        with open(path, "r") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    except OSError:
        return []
    return out[-n:]


def _append_ledger(digest: Dict[str, Any], path: str = DIGEST_LEDGER,
                   keep: int = LEDGER_KEEP) -> None:
    rows = _read_ledger(path, n=keep - 1)
    rows.append(_slim(digest))
    tmp = path + ".tmp"
    try:
        with open(tmp, "w") as fh:
            for r in rows[-keep:]:
                fh.write(json.dumps(r) + "\n")
        os.replace(tmp, path)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# presentation / CLI
# ---------------------------------------------------------------------------
def _print_digest(d: Dict[str, Any]) -> None:
    icon = {"MATURING": "^^", "LEARNING": "..", "OBSERVING": "· ",
            "INSUFFICIENT_DATA": "--", "DEGRADED": "XX"}
    print("multi-agent self-learning digest @ %s" % d["at"])
    print("=" * 68)
    print("  VERDICT: %s %s" % (icon.get(d["verdict"], "?"), d["verdict"]))
    t = d.get("totals") or {}
    print("  agents=%s  proposals=%s  by_domain=%s"
          % (t.get("agents"), t.get("proposals"), t.get("by_domain")))
    print("-" * 68)
    for a in d["agents"]:
        st = a.get("status") or {}
        tiers = st.get("tiers") or {}
        tstr = " ".join("%s=%d" % (k[:3], tiers.get(k, 0)) for k in _TIER_NAMES)
        flag = "OK" if a["ok"] else "XX"
        print("  [%s] %-8s %-34s  open=%s  [%s]"
              % (flag, a["domain"], (st.get("source") or "")[:34],
                 st.get("open_proposals"), tstr))
        if a.get("errors"):
            print("        errors: %s" % a["errors"])
    print("-" * 68)
    print("  top proposals (ranked across domains):")
    for p in (d.get("proposals") or [])[:6]:
        print("   %5.0f [%s/%s/%s] %s"
              % (p["rank_score"], p["domain"], p["evidence_tier"],
                 p["severity"], p["title"]))
        if p.get("detail"):
            print("         %s" % p["detail"])
    if d.get("meta"):
        print("-" * 68)
        print("  reflection:")
        for m in d["meta"]:
            print("      [%s] %s" % (m["severity"], m["text"]))
    print("-" * 68)
    print("  recommendations:")
    for r in d["recommendations"]:
        print("      - %s" % r)
    print("-" * 68)
    print("  firewall: %s" % d["firewall"])


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Multi-agent self-learning orchestrator (options + intraday)")
    ap.add_argument("--no-refresh", action="store_true",
                    help="read current state only; skip the learn() ingestion")
    ap.add_argument("--no-record", action="store_true",
                    help="do not append the digest to the ledger")
    ap.add_argument("--status", action="store_true",
                    help="print only the per-agent status blocks")
    ap.add_argument("--list", action="store_true",
                    help="print only the ranked cross-domain proposals")
    ap.add_argument("--json", action="store_true",
                    help="print the full digest as JSON")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    coord = Coordinator()
    digest = coord.run(refresh=not args.no_refresh, record=not args.no_record)

    if args.json:
        print(json.dumps(digest, indent=2, default=str))
        return 0
    if args.status:
        for a in digest["agents"]:
            print(json.dumps(a.get("status") or {}, indent=2, default=str))
        return 0
    if args.list:
        for p in digest["proposals"]:
            print("%6.0f  [%s/%s/%s]  %s"
                  % (p["rank_score"], p["domain"], p["evidence_tier"],
                     p["severity"], p["title"]))
            print("        param=%s current=%s -> %s"
                  % (p.get("param"), p.get("current"), p.get("suggested")))
            if p.get("detail"):
                print("        %s" % p["detail"])
        return 0

    _print_digest(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
