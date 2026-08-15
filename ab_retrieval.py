"""Controlled A/B: does the retrieval-precision change reduce TS-UNKNOWN when
genuine evidence exists — isolated from the two confounds that muddy the pilot?

Confounds removed:
  1. network-evidence variance  -> use ONLY disclosure evidence (offline, fixed).
  2. 8B synthesis non-determinism -> majority-vote consensus over K synth runs.

The ONLY variable is the retrieval method:
  OLD = raw keyword-frequency score, top-1 per theme, first-hit excerpt window.
  NEW = distinct-coverage+density score, top-2 per theme, boilerplate-aware
        sentence-window excerpt (current code, via rd.get_disclosure_evidence).

Same cached documents/chunks for both arms. LIVE NIM (temp 0 + retry).
"""
from __future__ import annotations
import re
from collections import Counter, defaultdict

import langchain_nim as ln
import multibagger_research_agent as agent
import research_disclosures as rd
import research_tools as rt

SYMS = ["RELIANCE", "TCS", "INFY", "DIXON", "POLYCAB", "PERSISTENT",
        "NETWEB", "KPITTECH", "LATENTVIEW"]  # URJA has no disclosure evidence -> trivially 5/5
THEMES = rd.TS_THEME_QUERIES
K = 5


def load_chunks(sym):
    docs = rd.discover_disclosures(sym)
    picks = rd.prioritise_documents(docs)[:2]
    chunks = []
    for d in picks:
        content = rd.download_disclosure(d, use_cache=True)
        if not content:
            continue
        pages = rd.extract_pages(d, content, use_cache=True)
        if not pages:
            continue
        title = "%s (%s)" % (d.get("document_type", "").replace("_", " ").title(),
                             d.get("publication_date", ""))
        for c in rd.chunk_pages(pages, document_id=d["document_id"], title=title):
            c["_doc"] = d
            chunks.append(c)
    return chunks


def _old_score(text, terms):
    low = (text or "").lower()
    return sum(low.count(t.lower()) for t in terms)


def _old_excerpt(text, terms, width=420):
    low = (text or "").lower()
    pos = -1
    for t in terms:
        p = low.find(t.lower())
        if p >= 0:
            pos = p
            break
    if pos < 0:
        return (text or "")[:width].strip()
    start = max(0, pos - width // 2)
    end = min(len(text), start + width)
    return re.sub(r"\s+", " ", text[start:end]).strip()


def _mk(theme, c, excerpt):
    d = c["_doc"]
    page = c["page_start"] if c["page_start"] == c["page_end"] else "%s-%s" % (c["page_start"], c["page_end"])
    return {"theme": theme, "excerpt": excerpt, "document_id": c["document_id"],
            "title": c["title"], "document_type": d.get("document_type", ""), "page": page,
            "publication_date": d.get("publication_date", ""),
            "source": "%s: %s p.%s" % (d.get("source", "BSE"), c["title"], page)}


def old_evidence(chunks):
    ev = []
    for theme, terms in THEMES.items():
        scored = sorted(((_old_score(c["text"], terms), c) for c in chunks if _old_score(c["text"], terms) > 0),
                        key=lambda x: x[0], reverse=True)
        for _s, c in scored[:1]:
            ev.append(_mk(theme, c, _old_excerpt(c["text"], terms)))
    return ev


def new_evidence(sym):
    return (rd.get_disclosure_evidence(sym).get("data") or {}).get("evidence", [])


def facts_and_ev(evlist):
    ev = agent._to_evidence(rt.CAT_DISCLOSURE,
                            {"available": True, "source": "BSE", "data": {"evidence": evlist}, "note": ""})
    return agent._facts_text(ev), ev


def consensus_unknown(facts, ev):
    votes = defaultdict(Counter)
    for _ in range(K):
        raw = None
        for _a in range(3):
            raw = ln.grounded_structured(facts=facts, instruction=agent._synthesis_instruction(),
                                         schema=agent._LLMAnswerSet, fast=True, timeout=90.0, temperature=0.0)
            if raw is not None:
                break
        for a in agent._validate_answers(raw, ev):
            votes[a.question_id][a.answer] += 1
    unk = 0
    for qid in agent._TS_IDS:
        top = votes[qid].most_common(1)[0][0] if votes[qid] else "UNKNOWN"
        if top == "UNKNOWN":
            unk += 1
    return unk


def main():
    old_tot = new_tot = 0
    print("company     OLD_unk  NEW_unk   (consensus of K=%d, disclosure-only, temp0)" % K)
    for sym in SYMS:
        chunks = load_chunks(sym)
        if not chunks:
            print("%-10s  no chunks" % sym)
            continue
        of, oe = facts_and_ev(old_evidence(chunks))
        nf, ne = facts_and_ev(new_evidence(sym))
        ou = consensus_unknown(of, oe)
        nu = consensus_unknown(nf, ne)
        old_tot += ou
        new_tot += nu
        flag = "  <-- improved" if nu < ou else ("  <-- worse" if nu > ou else "")
        print("%-10s   %d        %d%s" % (sym, ou, nu, flag))
    denom = len(SYMS) * 5
    print("\nTOTAL UNKNOWN (of %d):  OLD=%d (%.0f%%)   NEW=%d (%.0f%%)   drop=%d" % (
        denom, old_tot, old_tot / denom * 100, new_tot, new_tot / denom * 100, old_tot - new_tot))
    print("URJA (no evidence) stays 5/5 UNKNOWN in both arms (safety) -> add 5 to each for the full 10-co view.")


if __name__ == "__main__":
    main()
