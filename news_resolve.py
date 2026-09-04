"""Map a news headline to the NSE symbols it is actually about.

This is the hard half of news-driven stock picking. Everything downstream is
only as good as this: a headline attributed to the wrong ticker becomes a buy
idea for a company the article never mentioned.

Three rules, in descending confidence:

1. An explicit ticker reference -- "NSE:ANANTRAJ", "(NSE: TCS)", "BSE:500325".
   Unambiguous, so it wins outright.
2. The registered company name, matched on word boundaries with the corporate
   suffix stripped ("Anant Raj Limited" -> "anant raj").
3. Nothing. An unresolved headline is dropped rather than guessed at.

The longest name wins. That is the whole defence against the failure this was
written for: a Google News query for "RELIANCE NSE" returns

    "Anil Ambani's Reliance Power Shares Jump After Q1 Net Profit Surges 45%"

which is about RPOWER, not RELIANCE. Both companies start with "Reliance", but
only one registered name -- "Reliance Power" -- appears in that text, and it is
longer than any competing match. Matching on the bare first word instead would
file Anil Ambani's company under Mukesh Ambani's ticker.

Short and dictionary-word names are the other trap. "BSE Limited" is a real
NSE-listed company, so the token "BSE" appears in a great many headlines that
have nothing to do with the exchange operator's own stock. Those names are held
to a stricter standard (see AMBIGUOUS_NAMES) and need a ticker-style or
possessive-style cue rather than a bare mention.

Data tier: pure text processing over the equity master. No network, no DB, and
no dependency on anything above it.
"""

from __future__ import annotations

import csv
import os
import re
from typing import Dict, List, Optional, Sequence, Tuple

EQUITY_CSV = "EQUITY_L.csv"

# Corporate suffixes carry no identifying information and appear inconsistently
# in prose ("Infosys Ltd" / "Infosys Limited" / "Infosys").
_SUFFIXES = (
    "limited", "ltd", "ltd.", "plc", "corporation", "corp", "corp.",
    "company", "co", "co.", "incorporated", "inc", "inc.",
)

# Names that are ordinary English words, exchange names, or so short that a bare
# mention proves nothing. These require an explicit ticker cue to resolve.
AMBIGUOUS_NAMES = {
    "bse", "nse", "mrf", "abb", "3m", "ge", "ion", "best", "century",
    "india", "indian", "national", "gujarat", "kerala", "delhi", "mumbai",
    "power", "energy", "finance", "capital", "bank", "steel", "cement",
    "motors", "industries", "technologies", "chemicals", "pharma", "textiles",
    "one", "first", "new", "the", "and", "for", "sun", "orient", "eagle",
}

# Below this length a name is treated as ambiguous regardless of the list above.
MIN_NAME_LEN = 4

CONF_TICKER = 1.0    # explicit NSE:SYM
CONF_NAME = 0.8      # full registered name on word boundaries
CONF_WEAK = 0.5      # ambiguous name rescued by a possessive/ticker-ish cue

_cache: Optional[Dict[str, str]] = None


def _strip_suffix(name: str) -> str:
    """'Anant Raj Limited' -> 'anant raj'."""
    n = (name or "").strip().lower()
    n = re.sub(r"[^a-z0-9&\s\.\-]", " ", n)
    changed = True
    while changed:
        changed = False
        for suf in _SUFFIXES:
            if n.endswith(" " + suf):
                n = n[: -(len(suf) + 1)].strip()
                changed = True
    return re.sub(r"\s+", " ", n).strip()


def load_names(path: str = EQUITY_CSV) -> Dict[str, str]:
    """{normalised company name: SYMBOL}. Cached; missing file yields {}."""
    global _cache
    if _cache is not None and path == EQUITY_CSV:
        return _cache
    out: Dict[str, str] = {}
    if not os.path.exists(path):
        if path == EQUITY_CSV:
            _cache = out
        return out
    try:
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                sym = (row.get("SYMBOL") or "").strip().upper()
                raw = (row.get("NAME OF COMPANY") or "").strip()
                if not sym or not raw:
                    continue
                norm = _strip_suffix(raw)
                if not norm:
                    continue
                # first listing wins; the master is already unique per symbol
                out.setdefault(norm, sym)
    except Exception:
        return {}
    if path == EQUITY_CSV:
        _cache = out
    return out


def valid_symbols(path: str = EQUITY_CSV) -> set:
    return set(load_names(path).values())


_TICKER_RE = re.compile(
    r"(?:NSE|BSE|NSEI)\s*[:\-]\s*([A-Z][A-Z0-9&\-]{1,19})", re.IGNORECASE)


def _ticker_hits(text: str, allowed: set) -> List[str]:
    hits = []
    for m in _TICKER_RE.finditer(text or ""):
        sym = m.group(1).upper()
        if sym in allowed:
            hits.append(sym)
    return hits


def _is_ambiguous(norm_name: str) -> bool:
    return len(norm_name) < MIN_NAME_LEN or norm_name in AMBIGUOUS_NAMES


# An ambiguous name is about the *company* when it is immediately followed by a
# word that only ever attaches to a listed entity. "BSE shares rally" is about
# BSE Ltd; "listed on BSE" and "BSE Sensex" are not. The cue must directly
# follow the name -- that adjacency is what separates the two.
_COMPANY_CUES = (
    "shares", "share", "stock", "stocks", "ltd", "limited",
    "q1", "q2", "q3", "q4", "results", "earnings", "board",
)
_CUE_RE = "(?:" + "|".join(_COMPANY_CUES) + ")"


def resolve(text: str, names: Optional[Dict[str, str]] = None,
            path: str = EQUITY_CSV) -> List[Tuple[str, float, str]]:
    """Symbols this text is about, best first.

    Returns (symbol, confidence, matched_on). Empty when nothing resolves --
    which is the correct answer far more often than any single guess."""
    if not text:
        return []
    table = names if names is not None else load_names(path)
    if not table:
        return []
    allowed = set(table.values())
    hay = " " + re.sub(r"\s+", " ", text.lower()) + " "

    found: Dict[str, Tuple[float, str]] = {}

    for sym in _ticker_hits(text, allowed):
        found[sym] = (CONF_TICKER, "ticker")

    # Longest name first so "reliance power" is tested before any shorter
    # competing name and claims the headline before it can be misfiled.
    for norm in sorted(table, key=len, reverse=True):
        sym = table[norm]
        if sym in found:
            continue
        bound = r"(?<![a-z0-9])" + re.escape(norm) + r"(?![a-z0-9])"
        if _is_ambiguous(norm):
            # needs a cue directly after the name to count
            if re.search(bound + r"['\u2019]?s?\s+" + _CUE_RE + r"(?![a-z0-9])", hay):
                found[sym] = (CONF_WEAK, "weak:%s" % norm)
            continue
        if re.search(bound, hay):
            found[sym] = (CONF_NAME, "name:%s" % norm)

    out = [(s, c, m) for s, (c, m) in found.items()]
    out.sort(key=lambda t: (-t[1], t[0]))
    return out


def best_symbol(text: str, names: Optional[Dict[str, str]] = None,
                path: str = EQUITY_CSV) -> Optional[str]:
    """Single most likely symbol, or None. None is a legitimate answer."""
    hits = resolve(text, names, path)
    return hits[0][0] if hits else None
