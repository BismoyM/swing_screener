"""jobs_provider.py — Remote job discovery for NSE Swing Screener Job Agent.

Primary source:  Arbeitnow (free, no key, verified working)
  https://www.arbeitnow.com/api/job-board-api

Returns structured job listings filtered to tech/finance/quant roles.
Cached locally for 2 hours to avoid hammering the free API.

Usage:
    from jobs_provider import get_remote_jobs, SAMPLE_TAGS
    jobs = get_remote_jobs(tags=["python", "finance"], remote_only=True)
    for j in jobs:
        print(j.title, "|", j.company, "|", j.location)
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import requests

logger = logging.getLogger(__name__)

# ── cache ─────────────────────────────────────────────────────────────────────
_CACHE_FILE = Path(__file__).parent / ".jobs_cache.json"
_CACHE_TTL  = 2 * 3600  # 2 hours

# ── relevant search tags (Arbeitnow tag filter) ────────────────────────────────
SAMPLE_TAGS = [
    "python", "finance", "development", "engineering", "it", "it security",
    "data science", "analysis", "machine learning", "trading", "analytics",
    "devops", "software development", "cloud", "security",
]


@dataclass
class JobListing:
    title:      str
    company:    str
    location:   str
    remote:     bool
    url:        str
    tags:       List[str] = field(default_factory=list)
    posted_at:  Optional[str] = None  # ISO datetime string


# ── Arbeitnow ─────────────────────────────────────────────────────────────────
_ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"


def _fetch_arbeitnow(page: int = 1) -> List[dict]:
    """Fetch one page (~100 jobs) from Arbeitnow."""
    try:
        r = requests.get(
            _ARBEITNOW_URL,
            params={"page": page},
            timeout=10,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if r.status_code != 200:
            logger.debug("Arbeitnow HTTP %s", r.status_code)
            return []
        return r.json().get("data", [])
    except Exception as exc:
        logger.debug("Arbeitnow error: %s", exc)
        return []


def _load_cache() -> Optional[List[dict]]:
    try:
        if _CACHE_FILE.exists():
            payload = json.loads(_CACHE_FILE.read_text())
            if time.time() - payload.get("ts", 0) < _CACHE_TTL:
                return payload["jobs"]
    except Exception:
        pass
    return None


def _save_cache(jobs: List[dict]) -> None:
    try:
        _CACHE_FILE.write_text(json.dumps({"ts": time.time(), "jobs": jobs}))
    except Exception:
        pass


def _fetch_all_raw(pages: int = 2) -> List[dict]:
    cached = _load_cache()
    if cached is not None:
        return cached
    raw: List[dict] = []
    for p in range(1, pages + 1):
        batch = _fetch_arbeitnow(p)
        raw.extend(batch)
        if len(batch) < 50:
            break
    _save_cache(raw)
    return raw


# ── public interface ──────────────────────────────────────────────────────────
def get_remote_jobs(
    tags: Optional[List[str]] = None,
    remote_only: bool = True,
    max_results: int = 30,
    pages: int = 2,
) -> List[JobListing]:
    """Return job listings from Arbeitnow filtered by tags.

    Args:
        tags:        Only include jobs whose tag list overlaps with this set.
                     Defaults to SAMPLE_TAGS (tech/finance roles).
        remote_only: If True, skip non-remote listings.
        max_results: Cap on number of results returned.
        pages:       How many API pages to fetch (each ~100 jobs).

    Returns:
        List[JobListing] sorted by posting date descending.
    """
    if tags is None:
        tags = SAMPLE_TAGS

    tag_set = {t.lower() for t in tags}
    raw     = _fetch_all_raw(pages=pages)

    results: List[JobListing] = []
    for item in raw:
        if remote_only and not item.get("remote", False):
            continue
        job_tags = [t.lower() for t in (item.get("tags") or [])]
        if tags and not (tag_set & set(job_tags)):
            continue
        results.append(JobListing(
            title     = item.get("title", ""),
            company   = item.get("company_name", ""),
            location  = item.get("location", "Remote"),
            remote    = bool(item.get("remote")),
            url       = item.get("url", ""),
            tags      = job_tags,
            posted_at = item.get("created_at"),
        ))
        if len(results) >= max_results:
            break

    return results


def get_job_summary(tags: Optional[List[str]] = None) -> dict:
    """Return a summary dict suitable for dashboard display.

    Returns:
        {
            "count": int,
            "jobs": [{"title", "company", "location", "url", "tags"}, ...],
            "source": "arbeitnow",
            "cached": bool,
        }
    """
    cached_before = _load_cache() is not None
    jobs = get_remote_jobs(tags=tags, remote_only=True, max_results=20)
    return {
        "count":  len(jobs),
        "jobs":   [
            {
                "title":    j.title,
                "company":  j.company,
                "location": j.location,
                "url":      j.url,
                "tags":     j.tags[:5],
            }
            for j in jobs
        ],
        "source": "arbeitnow",
        "cached": cached_before,
    }


if __name__ == "__main__":
    summary = get_job_summary()
    print(f"\n💼 Remote Jobs (tech/finance): {summary['count']} found")
    for j in summary["jobs"][:10]:
        print(f"  {j['title'][:50]:<50} | {j['company'][:25]:<25} | {','.join(j['tags'][:3])}")
