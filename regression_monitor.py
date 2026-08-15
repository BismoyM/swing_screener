# regression_monitor.py — LangChain/NIM regression root-cause assistant
#
# Architecture tier: SERVICE / TOOLING (does NOT touch trading logic)
#
#   pytest output (facts)
#         -> langchain_tools (deterministic parse + local git facts)
#         -> langchain_nim (grounded structured chain over NIM)
#         -> RootCauseReport (advisory only)
#
# The AI produces an ADVISORY hypothesis about *test* failures. It never runs,
# changes, or reads any trading score, threshold, or decision. If NIM is
# unavailable the deterministic report is still produced — the AI is pure
# gravy on top of facts the Python code already computed.
#
# Usage:
#   python3 -m pytest tests/ -q | python3 regression_monitor.py
#   python3 regression_monitor.py path/to/pytest_output.txt
#   python3 regression_monitor.py --no-ai path/to/output.txt

from __future__ import annotations

import argparse
import sys
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

import langchain_nim
import langchain_tools


class RootCauseReport(BaseModel):
    """Structured, grounded hypothesis about a regression failure."""
    headline: str = Field(description="One sentence describing the failure state, using only the given facts.")
    likely_causes: List[str] = Field(default_factory=list,
                                      description="Plausible root causes, each tied to a specific fact (failing test, error type, or changed file).")
    suspect_areas: List[str] = Field(default_factory=list,
                                     description="Files, modules or test ids most implicated, taken from the facts.")
    suggested_checks: List[str] = Field(default_factory=list,
                                        description="Concrete diagnostic steps to confirm the cause. No code changes, just checks.")
    confidence: str = Field(default="low",
                            description="low, medium, or high — how well the facts support the hypothesis.")


def gather_facts(pytest_output: str) -> Dict[str, object]:
    """Collect deterministic facts from pytest output + local git state."""
    return {
        "summary": langchain_tools.parse_pytest_summary(pytest_output),
        "failures": langchain_tools.extract_failures(pytest_output),
        "error_types": langchain_tools.extract_error_types(pytest_output),
        "recent_commits": langchain_tools.git_recent_commits(5),
        "changed_files": langchain_tools.git_changed_files(),
    }


def format_facts(facts: Dict[str, object]) -> str:
    """Render facts into a compact, unambiguous text block for the model."""
    s = facts["summary"]
    lines: List[str] = []
    dur = ("%.1fs" % s["duration_s"]) if s.get("duration_s") is not None else "n/a"
    lines.append(
        "TEST SUMMARY: %d passed, %d failed, %d errors, %d skipped, %d warnings; "
        "duration %s; total %d; ok=%s"
        % (s["passed"], s["failed"], s["errors"], s["skipped"], s["warnings"],
           dur, s["total"], s["ok"])
    )
    failures = facts["failures"]
    if failures:
        lines.append("FAILING TESTS:")
        for f in failures:
            reason = (" — " + f["reason"]) if f.get("reason") else ""
            lines.append("  - %s%s" % (f["node"], reason))
    if facts["error_types"]:
        lines.append("ERROR TYPES SEEN: " + ", ".join(facts["error_types"]))
    if facts["recent_commits"]:
        lines.append("RECENT COMMITS:")
        for c in facts["recent_commits"]:
            lines.append("  - %s %s" % (c["hash"], c["subject"]))
    if facts["changed_files"]:
        lines.append("CHANGED FILES (working tree):")
        for p in facts["changed_files"][:40]:
            lines.append("  - " + p)
    return "\n".join(lines)


def deterministic_report(facts: Dict[str, object]) -> str:
    """Always-available plain-text report (no AI)."""
    s = facts["summary"]
    status = "PASS" if s["ok"] else ("FAIL" if (s["failed"] or s["errors"]) else "UNKNOWN")
    header = "REGRESSION STATUS: %s" % status
    return header + "\n" + format_facts(facts)


def _instruction() -> str:
    return (
        "The test regression above may contain failures. Using ONLY the facts, "
        "propose the most likely root cause(s). Tie each cause to a specific "
        "failing test id, error type, or recently changed file from the facts. "
        "If the run fully passed, say there is nothing to diagnose. Suggest "
        "concrete diagnostic checks (not code fixes). Do not invent file names, "
        "tests, or error types that are not in the facts."
    )


def analyze(pytest_output: str, use_ai: bool = True, fast: bool = False) -> Dict[str, object]:
    """
    Produce the regression report. Always returns the deterministic report;
    attaches an AI root-cause hypothesis when there are failures AND NIM is
    available. Fully fail-safe.
    """
    facts = gather_facts(pytest_output)
    det = deterministic_report(facts)
    ai_analysis: Optional[Dict[str, object]] = None
    ai_used = False

    s = facts["summary"]
    has_problem = bool(s["failed"] or s["errors"])
    if use_ai and has_problem and langchain_nim.available():
        report = langchain_nim.grounded_structured(
            facts=format_facts(facts),
            instruction=_instruction(),
            schema=RootCauseReport,
            fast=fast,
        )
        if report is not None:
            ai_analysis = report.model_dump()
            ai_used = True

    return {
        "facts": facts,
        "deterministic_report": det,
        "ai_analysis": ai_analysis,
        "ai_used": ai_used,
    }


def render(result: Dict[str, object]) -> str:
    """Human-readable rendering of analyze()'s result."""
    out = [result["deterministic_report"]]
    ai = result.get("ai_analysis")
    if ai:
        out.append("\n── AI ROOT-CAUSE (advisory, grounded in the facts above) ──")
        out.append("Headline:   " + str(ai.get("headline", "")))
        out.append("Confidence: " + str(ai.get("confidence", "")))
        if ai.get("likely_causes"):
            out.append("Likely causes:")
            out += ["  - " + str(c) for c in ai["likely_causes"]]
        if ai.get("suspect_areas"):
            out.append("Suspect areas:")
            out += ["  - " + str(c) for c in ai["suspect_areas"]]
        if ai.get("suggested_checks"):
            out.append("Suggested checks:")
            out += ["  - " + str(c) for c in ai["suggested_checks"]]
    elif result["facts"]["summary"]["ok"]:
        out.append("\n(no AI analysis — regression is green)")
    else:
        out.append("\n(no AI analysis — NIM unavailable; deterministic report only)")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="LangChain/NIM regression root-cause assistant.")
    parser.add_argument("path", nargs="?", help="File with pytest output (default: read stdin)")
    parser.add_argument("--no-ai", action="store_true", help="Deterministic report only, skip NIM")
    parser.add_argument("--fast", action="store_true", help="Use the fast 8B model instead of 70B")
    args = parser.parse_args()

    if args.path:
        with open(args.path, "r", encoding="utf-8", errors="replace") as fh:
            output = fh.read()
    else:
        output = sys.stdin.read()

    result = analyze(output, use_ai=not args.no_ai, fast=args.fast)
    print(render(result))
    return 0 if result["facts"]["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
