# langchain_tools.py — deterministic "facts" tools for the LangChain layer
#
# Architecture tier: SERVICE (deterministic; no LLM, no trading logic)
#
# These are the "existing Python facts" that the LangChain/NIM layer is allowed
# to reason over. Every function here is PURE and DETERMINISTIC: it parses text
# or reads local git state and returns plain data. No function calls an LLM,
# touches a score, or mutates any state. They are exposed as LangChain tools via
# build_tools() so the orchestration layer (and, later, agents) can use them,
# but they are equally usable as plain Python.

from __future__ import annotations

import re
import subprocess
from typing import Dict, List, Optional

# ── pytest output parsing ────────────────────────────────────────────────────

# Matches the pytest summary line, e.g.:
#   "426 passed, 1 warning in 78.19s"
#   "3 failed, 420 passed, 2 errors in 12.0s"
_COUNT_RE = re.compile(r"(\d+)\s+(passed|failed|error|errors|skipped|xfailed|xpassed|warning|warnings)")
_DURATION_RE = re.compile(r"in\s+([\d.]+)s")
# Matches FAILED/ERROR test node ids in the short test summary info, e.g.:
#   "FAILED tests/test_foo.py::test_bar - AssertionError: ..."
_FAILED_NODE_RE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+)(?:\s+-\s+(.*))?$", re.MULTILINE)


def parse_pytest_summary(output: str) -> Dict[str, object]:
    """
    Parse pytest console output into a deterministic summary dict:
      {passed, failed, errors, skipped, warnings, duration_s, total, ok}
    Missing counts default to 0. `ok` is True when failed == errors == 0 and at
    least one test ran. Never raises on malformed input.
    """
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0,
              "xfailed": 0, "xpassed": 0, "warnings": 0}
    text = output or ""
    for num, kind in _COUNT_RE.findall(text):
        n = int(num)
        if kind in ("error", "errors"):
            counts["errors"] += n
        elif kind in ("warning", "warnings"):
            counts["warnings"] = n            # take the reported total, don't sum
        else:
            counts[kind] = counts.get(kind, 0) + n
    dur_match = _DURATION_RE.findall(text)
    duration = float(dur_match[-1]) if dur_match else None
    total = counts["passed"] + counts["failed"] + counts["errors"] + \
        counts["skipped"] + counts["xfailed"] + counts["xpassed"]
    return {
        "passed": counts["passed"],
        "failed": counts["failed"],
        "errors": counts["errors"],
        "skipped": counts["skipped"],
        "warnings": counts["warnings"],
        "duration_s": duration,
        "total": total,
        "ok": counts["failed"] == 0 and counts["errors"] == 0 and total > 0,
    }


def extract_failures(output: str, max_failures: int = 20) -> List[Dict[str, str]]:
    """
    Extract failing/erroring test node ids (and the one-line reason, if present)
    from the pytest "short test summary info" section. Returns a list of
    {"node": ..., "reason": ...}. Never raises.
    """
    out: List[Dict[str, str]] = []
    for node, reason in _FAILED_NODE_RE.findall(output or ""):
        out.append({"node": node.strip(), "reason": (reason or "").strip()})
        if len(out) >= max_failures:
            break
    return out


def extract_error_types(output: str, max_types: int = 10) -> List[str]:
    """
    Collect distinct Python exception/assertion type names that appear in the
    output (e.g. AssertionError, KeyError, ImportError). Deterministic, deduped,
    order-preserving. Purely descriptive — no interpretation.
    """
    seen: List[str] = []
    for m in re.finditer(r"\b([A-Z][A-Za-z0-9_]*(?:Error|Exception|Warning))\b", output or ""):
        name = m.group(1)
        if name not in seen:
            seen.append(name)
        if len(seen) >= max_types:
            break
    return seen


# ── local git facts (read-only) ──────────────────────────────────────────────

def _git(args: List[str]) -> str:
    try:
        res = subprocess.run(
            ["git", "--no-pager", *args],
            capture_output=True, text=True, timeout=10,
        )
        return res.stdout.strip()
    except Exception:
        return ""


def git_recent_commits(n: int = 5) -> List[Dict[str, str]]:
    """Return the last `n` commits as [{"hash": short, "subject": ...}]. Read-only."""
    raw = _git(["log", "--oneline", "-n", str(max(1, int(n)))])
    commits: List[Dict[str, str]] = []
    for line in raw.splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2:
            commits.append({"hash": parts[0], "subject": parts[1]})
    return commits


def git_changed_files() -> List[str]:
    """Return working-tree changed/untracked file paths (git status --porcelain). Read-only."""
    raw = _git(["status", "--porcelain"])
    files: List[str] = []
    for line in raw.splitlines():
        # format: "XY <path>" (or with rename "XY old -> new")
        path = line[3:].strip() if len(line) > 3 else line.strip()
        if "->" in path:
            path = path.split("->", 1)[1].strip()
        if path:
            files.append(path)
    return files


# ── LangChain tool wrappers ──────────────────────────────────────────────────

def build_tools() -> list:
    """
    Wrap the deterministic functions above as LangChain StructuredTools so the
    orchestration/agent layer can expose them to a model. Returns [] if
    langchain-core is not importable (keeps the module import-safe without the
    optional dependency).
    """
    try:
        from langchain_core.tools import StructuredTool
    except Exception:
        return []

    return [
        StructuredTool.from_function(
            func=parse_pytest_summary,
            name="parse_pytest_summary",
            description="Parse raw pytest console output into pass/fail/error/skip counts and duration.",
        ),
        StructuredTool.from_function(
            func=extract_failures,
            name="extract_failures",
            description="Extract failing/erroring test node ids and one-line reasons from pytest output.",
        ),
        StructuredTool.from_function(
            func=extract_error_types,
            name="extract_error_types",
            description="List distinct Python exception/error type names present in pytest output.",
        ),
        StructuredTool.from_function(
            func=git_recent_commits,
            name="git_recent_commits",
            description="Return the most recent git commits (short hash + subject) from the local repo.",
        ),
        StructuredTool.from_function(
            func=git_changed_files,
            name="git_changed_files",
            description="Return the list of changed/untracked files in the local working tree.",
        ),
    ]
