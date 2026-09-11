"""
tests/test_self_learning_agents.py

Unit tests for the multi-agent self-learning orchestrator
(self_learning_agents.py). All tests use FAKE engines -- no DB, no network,
no dependence on the real intraday/options ledgers -- so they are deterministic
and fast.

They verify:
  * normalization of each domain's heterogeneous output into the common schema
  * cross-domain ranking (the firewall's preference for out-of-sample evidence)
  * the coordinator verdict ladder (INSUFFICIENT_DATA / OBSERVING / LEARNING /
    MATURING / DEGRADED)
  * graceful degradation when one agent raises
  * the recommend-only FIREWALL: no engine mutation method is ever called
  * append-only ledger round-trip
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import self_learning_agents as sla


# ─── Fake engines ─────────────────────────────────────────────────────────────
class FakeIntradayEngine:
    """Stands in for learning_engine.py. Records which methods were called so a
    test can assert the agent never touched anything mutating."""

    def __init__(self, recs=None, trades=5):
        self._recs = recs if recs is not None else [
            {"key": "intraday.setup.disable.foo",
             "title": "Stop taking Foo entries", "severity": "WARN",
             "confidence": "MEDIUM", "sample_size": 9,
             "evidence_tier": "SUGGESTIVE", "status": "PROPOSED",
             "param": "whitelist:Foo", "current": "tradable",
             "suggested": "remove", "expected_impact": "avoid ~-2128 loss",
             "evidence": "9 trades, net -2128"},
        ]
        self._trades = trades
        self.calls = []

    def generate(self, persist=True):
        self.calls.append(("generate", persist))
        return list(self._recs)

    def list_recommendations(self, status="PROPOSED", path=None):
        self.calls.append(("list_recommendations", status))
        if status is None:
            return list(self._recs)
        return [r for r in self._recs if r.get("status") == status]

    def load_closed_trades(self, db_path=None):
        self.calls.append(("load_closed_trades", db_path))
        return [{}] * self._trades

    # a mutating method that MUST never be invoked by the agent/coordinator
    def set_status(self, *a, **k):  # pragma: no cover - guarded by test
        raise AssertionError("firewall breach: set_status called by automation")


class FakeOptionsEngine:
    """Stands in for options_learning.py."""

    def __init__(self, rows=None, forward_obs=0):
        self._rows = rows if rows is not None else [
            {"key": "wall_ratio", "title": "How wide is a wall?",
             "tier": "SUGGESTIVE", "trades": 3251, "observations": 14,
             "best_variant": "2.0", "best_delta": 54333.0,
             "param": "options_oi_scanner.WALL_RATIO", "current": "1.5",
             "forward_obs": forward_obs, "backtest_obs": 14,
             "capped_in_sample": True, "note": ""},
        ]
        self.calls = []

    def accumulate_from_paper(self, path=None, book=None):
        self.calls.append(("accumulate_from_paper", None))
        return {"trades": 0, "written": 0, "note": "no closed trades"}

    def summary(self, path=None):
        self.calls.append(("summary", None))
        return list(self._rows)

    def report(self, path=None):
        self.calls.append(("report", None))
        counts = {}
        for r in self._rows:
            counts[r["tier"]] = counts.get(r["tier"], 0) + 1
        return {
            "generated_at": "now", "hypotheses_tracked": len(self._rows),
            "tier_counts": counts,
            "robust": [r["key"] for r in self._rows if r["tier"] == "ROBUST"],
            "rows": list(self._rows),
        }


def _intraday(**kw):
    return sla.IntradayLearningAgent(engine=FakeIntradayEngine(**kw))


def _options(**kw):
    return sla.OptionsLearningAgent(engine=FakeOptionsEngine(**kw))


# ─── normalization ────────────────────────────────────────────────────────────
def test_intraday_normalization_schema():
    ag = _intraday()
    props = ag.proposals()
    assert len(props) == 1
    p = props[0]
    for field in ("agent", "domain", "key", "title", "param", "current",
                  "suggested", "evidence_tier", "severity", "confidence",
                  "sample_size", "forward", "in_sample_capped", "detail",
                  "status", "rank_score"):
        assert field in p, f"missing {field}"
    assert p["domain"] == "INTRADAY"
    assert p["forward"] is True          # realised paper book == prospective
    assert p["in_sample_capped"] is False
    assert p["severity"] == "WARN"
    assert p["sample_size"] == 9


def test_options_normalization_and_in_sample_cap():
    ag = _options(forward_obs=0)
    props = ag.proposals()
    assert len(props) == 1
    p = props[0]
    assert p["domain"] == "OPTIONS"
    assert p["in_sample_capped"] is True
    assert p["forward"] is False         # 0 forward obs
    # SUGGESTIVE + in-sample only stays informational, never WARN/CRIT
    assert p["severity"] == "INFO"
    assert p["suggested"] == "2.0"
    assert "in-sample only" in p["detail"]


def test_options_forward_obs_sets_forward_flag():
    ag = _options(forward_obs=3)
    p = ag.proposals()[0]
    assert p["forward"] is True


def test_options_repeated_positive_delta_is_warn():
    rows = [{"key": "k", "title": "t", "tier": "REPEATED", "trades": 10,
             "observations": 12, "best_variant": "2.0", "best_delta": 100.0,
             "param": "p", "current": "1", "forward_obs": 4,
             "backtest_obs": 8, "capped_in_sample": False}]
    ag = sla.OptionsLearningAgent(engine=FakeOptionsEngine(rows=rows))
    p = ag.proposals()[0]
    assert p["severity"] == "WARN"       # persists out-of-sample + positive edge


def test_options_skips_zero_observation_rows():
    rows = [{"key": "empty", "title": "t", "tier": "OBSERVED", "trades": 0,
             "observations": 0, "best_variant": None, "best_delta": None,
             "param": "p", "current": "1", "forward_obs": 0,
             "backtest_obs": 0, "capped_in_sample": False}]
    ag = sla.OptionsLearningAgent(engine=FakeOptionsEngine(rows=rows))
    assert ag.proposals() == []


# ─── ranking (firewall preference) ────────────────────────────────────────────
def test_ranking_prefers_forward_evidence_over_in_sample():
    """A realised (forward) intraday SUGGESTIVE proposal must outrank an
    in-sample-capped options SUGGESTIVE proposal of the same tier."""
    coord = sla.Coordinator(agents=[_intraday(), _options(forward_obs=0)])
    digest = coord.run(refresh=False, record=False)
    props = digest["proposals"]
    assert props[0]["domain"] == "INTRADAY"
    # every proposal carries a numeric rank_score, sorted descending
    scores = [p["rank_score"] for p in props]
    assert scores == sorted(scores, reverse=True)


def test_rank_score_weights_tier_highest():
    low = {"evidence_tier": "OBSERVED", "severity": "CRIT", "forward": True,
           "sample_size": 40, "in_sample_capped": False}
    high = {"evidence_tier": "ROBUST", "severity": "INFO", "forward": False,
            "sample_size": 0, "in_sample_capped": False}
    assert sla.SelfLearningAgent.rank_score(high) > sla.SelfLearningAgent.rank_score(low)


# ─── verdict ladder ───────────────────────────────────────────────────────────
def test_verdict_insufficient_data_when_no_proposals():
    coord = sla.Coordinator(agents=[_intraday(recs=[]),
                                    sla.OptionsLearningAgent(
                                        engine=FakeOptionsEngine(rows=[]))])
    d = coord.run(refresh=False, record=False)
    assert d["verdict"] == "INSUFFICIENT_DATA"


def test_verdict_learning_on_suggestive():
    coord = sla.Coordinator(agents=[_intraday()])
    d = coord.run(refresh=False, record=False)
    assert d["verdict"] == "LEARNING"


def test_verdict_maturing_on_repeated_or_robust():
    rows = [{"key": "k", "title": "t", "tier": "ROBUST", "trades": 10,
             "observations": 12, "best_variant": "2.0", "best_delta": 100.0,
             "param": "p", "current": "1", "forward_obs": 6,
             "backtest_obs": 6, "capped_in_sample": False}]
    coord = sla.Coordinator(agents=[sla.OptionsLearningAgent(
        engine=FakeOptionsEngine(rows=rows))])
    d = coord.run(refresh=False, record=False)
    assert d["verdict"] == "MATURING"


def test_verdict_observing_on_observed_only():
    recs = [{"key": "k", "title": "t", "severity": "INFO",
             "confidence": "LOW", "sample_size": 3, "evidence_tier": "OBSERVED",
             "status": "PROPOSED", "param": "p", "current": "c",
             "suggested": "s", "expected_impact": "", "evidence": ""}]
    coord = sla.Coordinator(agents=[_intraday(recs=recs)])
    d = coord.run(refresh=False, record=False)
    assert d["verdict"] == "OBSERVING"


# ─── graceful degradation ─────────────────────────────────────────────────────
class ExplodingAgent(sla.SelfLearningAgent):
    name = "boom"
    domain = "OPTIONS"

    def learn(self):
        raise RuntimeError("kaboom")

    def proposals(self):
        raise RuntimeError("kaboom")

    def status(self):
        raise RuntimeError("kaboom")


def test_one_agent_failure_degrades_only_that_agent():
    coord = sla.Coordinator(agents=[_intraday(), ExplodingAgent()])
    d = coord.run(refresh=True, record=False)
    assert d["verdict"] == "DEGRADED"
    blocks = {a["domain"]: a for a in d["agents"]}
    assert blocks["INTRADAY"]["ok"] is True
    assert blocks["OPTIONS"]["ok"] is False
    # the healthy agent's proposals still made it through
    assert any(p["domain"] == "INTRADAY" for p in d["proposals"])


# ─── firewall ─────────────────────────────────────────────────────────────────
def test_firewall_no_mutation_methods_called():
    fake_i = FakeIntradayEngine()
    fake_o = FakeOptionsEngine()
    coord = sla.Coordinator(agents=[
        sla.IntradayLearningAgent(engine=fake_i),
        sla.OptionsLearningAgent(engine=fake_o),
    ])
    coord.run(refresh=True, record=False)
    called_i = {c[0] for c in fake_i.calls}
    called_o = {c[0] for c in fake_o.calls}
    # only read/derive/accumulate methods -- never set_status/promote/etc.
    assert called_i <= {"generate", "list_recommendations", "load_closed_trades"}
    assert called_o <= {"accumulate_from_paper", "summary", "report"}
    assert "set_status" not in called_i


def test_digest_advertises_firewall():
    coord = sla.Coordinator(agents=[_intraday()])
    d = coord.run(refresh=False, record=False)
    assert "recommend-only" in d["firewall"]
    assert any("Firewall" in r for r in d["recommendations"])


# ─── ledger round-trip ────────────────────────────────────────────────────────
def test_ledger_append_and_read(tmp_path):
    path = str(tmp_path / "ledger.jsonl")
    d1 = {"at": "t1", "verdict": "LEARNING",
          "totals": {"proposals": 3}, "proposals": [], "meta": []}
    d2 = {"at": "t2", "verdict": "MATURING",
          "totals": {"proposals": 5}, "proposals": [], "meta": []}
    sla._append_ledger(d1, path=path)
    sla._append_ledger(d2, path=path)
    rows = sla._read_ledger(path=path)
    assert [r["verdict"] for r in rows] == ["LEARNING", "MATURING"]
    assert rows[-1]["totals"]["proposals"] == 5


def test_ledger_keep_caps_history(tmp_path):
    path = str(tmp_path / "ledger.jsonl")
    for i in range(10):
        sla._append_ledger({"at": f"t{i}", "verdict": "OBSERVING",
                            "totals": {"proposals": i}}, path=path, keep=3)
    rows = sla._read_ledger(path=path)
    assert len(rows) == 3
    assert rows[-1]["at"] == "t9"


def test_drift_meta_on_new_proposals(tmp_path, monkeypatch):
    path = str(tmp_path / "ledger.jsonl")
    monkeypatch.setattr(sla, "DIGEST_LEDGER", path)
    # seed a prior digest with fewer proposals
    sla._append_ledger({"at": "old", "verdict": "LEARNING",
                        "totals": {"proposals": 0}}, path=path)
    coord = sla.Coordinator(agents=[_intraday(), _options()])
    d = coord.run(refresh=False, record=False)
    assert any("new proposal" in m["text"] for m in d["meta"])
