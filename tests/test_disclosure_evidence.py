"""Network-free tests for the disclosure evidence layer (research_disclosures.py
+ its research_tools wrappers + LangGraph agent wiring).

All HTTP is mocked. Covers: discovery, URL normalization, duplicate dedup, cache,
PDF extraction, page provenance, malformed PDF, missing document, date cutoff,
historical filtering, chunking, search, UNKNOWN preservation, grounding guard,
and LangGraph tool integration.
"""
import io
import json
import os

import pytest

import research_disclosures as rd
import research_tools as rt
import multibagger_research_agent as agent


# ── fixtures / helpers ───────────────────────────────────────────────────────
@pytest.fixture
def tmp_disc(tmp_path, monkeypatch):
    d = tmp_path / "disclosures"
    monkeypatch.setattr(rd, "_DISCLOSURE_DIR", str(d))
    monkeypatch.setattr(rd, "_DROP_DIR", str(d / "drop"))
    monkeypatch.setattr(rd, "_SCRIP_MAP_PATH", str(d / "_scrip_map.json"))
    monkeypatch.setattr(rd, "_isin_for_symbol", lambda s: "INE935N01020")
    monkeypatch.setattr(rd, "_session", None, raising=False)
    return d


def _row(sub, attach, dt):
    return {"NEWSSUB": sub, "HEADLINE": sub, "CATEGORYNAME": "Company Update",
            "SUBCATNAME": sub, "NEWS_DT": dt, "ATTACHMENTNAME": attach, "SLONGNAME": "Dixon Test"}


def _ann(rows):
    return {"Table": rows}


class _FakePage:
    def __init__(self, t):
        self._t = t

    def extract_text(self):
        return self._t


class _FakeReader:
    def __init__(self, texts):
        self.pages = [_FakePage(t) for t in texts]


# ── 1. document discovery + classification ──────────────────────────────────
def test_discovery_classifies_and_sorts(tmp_disc, monkeypatch):
    monkeypatch.setattr(rd, "_resolve_scrip_via_search", lambda q: "540699")
    monkeypatch.setattr(rd, "_http_json", lambda url: _ann([
        _row("Earnings Call Transcript", "t1.pdf", "2026-08-05T18:30:00"),
        _row("Investor Presentation", "p1.pdf", "2026-07-28T18:30:00"),
        _row("Analyst / Investor Meet", "a1.pdf", "2026-05-01T18:30:00"),
        _row("Board Meeting Outcome", "b1.pdf", "2026-04-01T18:30:00"),  # not disclosure -> dropped
    ]))
    docs = rd.discover_disclosures("DIXON")
    types = [d["document_type"] for d in docs]
    assert rd.CONCALL_TRANSCRIPT in types
    assert rd.INVESTOR_PRESENTATION in types
    assert rd.ANALYST_QA in types
    assert rd.OTHER_RELEVANT not in types           # board meeting filtered out
    assert docs[0]["publication_date"] == "2026-08-05"  # newest first
    assert all(d["symbol"] == "DIXON" and d["source"] == "BSE" for d in docs)


def test_type_filter(tmp_disc, monkeypatch):
    monkeypatch.setattr(rd, "_resolve_scrip_via_search", lambda q: "540699")
    monkeypatch.setattr(rd, "_http_json", lambda url: _ann([
        _row("Earnings Call Transcript", "t1.pdf", "2026-08-05T18:30:00"),
        _row("Investor Presentation", "p1.pdf", "2026-07-28T18:30:00"),
    ]))
    only_t = rd.get_concall_transcripts("DIXON")
    only_p = rd.get_investor_presentations("DIXON")
    assert [d["document_type"] for d in only_t] == [rd.CONCALL_TRANSCRIPT]
    assert [d["document_type"] for d in only_p] == [rd.INVESTOR_PRESENTATION]


# ── 2. URL normalization ────────────────────────────────────────────────────
def test_url_normalization_and_docid():
    assert rd._normalise_attachment("https://www.bseindia.com/x/y/abc.pdf") == "abc.pdf"
    assert rd._normalise_attachment("abc.pdf") == "abc.pdf"
    assert rd._normalise_attachment("") is None
    assert rd._document_id_from_attachment("abc.pdf") == "abc"
    assert rd._document_id_from_attachment("https://h/uuid-123.PDF") == "uuid-123"


# ── 3. duplicate documents ──────────────────────────────────────────────────
def test_duplicate_documents_deduped(tmp_disc, monkeypatch):
    monkeypatch.setattr(rd, "_resolve_scrip_via_search", lambda q: "540699")
    monkeypatch.setattr(rd, "_http_json", lambda url: _ann([
        _row("Earnings Call Transcript", "same.pdf", "2026-08-05T18:30:00"),
        _row("Earnings Call Transcript", "same.pdf", "2026-08-05T18:30:00"),
    ]))
    docs = rd.discover_disclosures("DIXON")
    assert len(docs) == 1


# ── 4. cache: no re-download ─────────────────────────────────────────────────
def test_download_cache_no_redownload(tmp_disc, monkeypatch):
    calls = {"n": 0}

    def fake_pdf(url):
        calls["n"] += 1
        return b"%PDF-1.4 fake"

    monkeypatch.setattr(rd, "_http_pdf_bytes", fake_pdf)
    doc = rd._mk_doc("DIXON", "Dixon", "t", rd.CONCALL_TRANSCRIPT, "2026-08-05",
                     "https://www.bseindia.com/x/AttachLive/t1.pdf", "BSE", "t1")
    b1 = rd.download_disclosure(doc)
    b2 = rd.download_disclosure(doc)
    assert b1 == b2 == b"%PDF-1.4 fake"
    assert calls["n"] == 1                            # second call served from cache
    # provenance recorded
    idx = rd._load_index("DIXON")
    assert idx["t1"]["content_hash"] and idx["t1"]["fetched_at"]


# ── 5 & 6. PDF extraction + page provenance / malformed ─────────────────────
def test_pdf_extraction_page_provenance(tmp_disc, monkeypatch):
    import pypdf
    monkeypatch.setattr(pypdf, "PdfReader",
                        lambda *a, **k: _FakeReader(["page one text", "page two text", "p3"]))
    doc = rd._mk_doc("DIXON", "Dixon", "t", rd.CONCALL_TRANSCRIPT, "2026-08-05",
                     "u", "BSE", "docA")
    pages = rd.extract_pages(doc, content=b"%PDF-1.4")
    assert [p["page_number"] for p in pages] == [1, 2, 3]   # 1-based, ordered
    assert pages[1]["text"] == "page two text"
    # cached
    assert os.path.exists(rd._pages_cache_path("DIXON", "docA"))


def test_malformed_pdf_returns_empty(tmp_disc, monkeypatch):
    import pypdf

    def boom(*a, **k):
        raise Exception("corrupt pdf")

    monkeypatch.setattr(pypdf, "PdfReader", boom)
    doc = rd._mk_doc("DIXON", "Dixon", "t", rd.CONCALL_TRANSCRIPT, "2026-08-05", "u", "BSE", "bad")
    assert rd.extract_pages(doc, content=b"not-a-pdf") == []


# ── 7. missing document ─────────────────────────────────────────────────────
def test_missing_document(tmp_disc, monkeypatch):
    monkeypatch.setattr(rd, "_http_pdf_bytes", lambda url: None)
    doc = rd._mk_doc("DIXON", "Dixon", "t", rd.CONCALL_TRANSCRIPT, "2026-08-05",
                     "https://www.bseindia.com/x/AttachLive/none.pdf", "BSE", "none")
    assert rd.download_disclosure(doc) is None
    assert rd.read_disclosure("does-not-exist", symbol="DIXON")["available"] is False


# ── 8 & 9. date cutoff + historical filtering ───────────────────────────────
def test_within_cutoff_rules():
    assert rd._within_cutoff("2026-08-05", None) is True         # no cutoff
    assert rd._within_cutoff("2021-01-01", "2021-01-01") is True  # boundary inclusive
    assert rd._within_cutoff("2021-02-01", "2021-01-01") is False  # after cutoff
    assert rd._within_cutoff("", "2021-01-01") is False          # unknown date excluded


def test_historical_filtering(tmp_disc, monkeypatch):
    monkeypatch.setattr(rd, "_resolve_scrip_via_search", lambda q: "540699")
    monkeypatch.setattr(rd, "_http_json", lambda url: _ann([
        _row("Earnings Call Transcript", "old.pdf", "2020-06-01T18:30:00"),
        _row("Earnings Call Transcript", "mid.pdf", "2021-02-15T18:30:00"),
        _row("Investor Presentation", "new.pdf", "2026-08-01T18:30:00"),
    ]))
    docs = rd.discover_disclosures("DIXON", max_publication_date="2021-01-01")
    ids = [d["document_id"] for d in docs]
    assert ids == ["old"]                     # only the pre-cutoff document survives


# ── 10. chunking preserves provenance, no truncation ────────────────────────
def test_chunking_preserves_provenance():
    pages = [{"page_number": i + 1, "text": "word " * 1500} for i in range(6)]
    chunks = rd.chunk_pages(pages, document_id="D1", title="Concall")
    assert len(chunks) >= 2
    assert all(c["document_id"] == "D1" for c in chunks)
    assert all(c["pages"] and c["page_start"] <= c["page_end"] for c in chunks)
    # overlap: next chunk starts on/before previous chunk's last page
    assert chunks[1]["page_start"] <= chunks[0]["page_end"]
    # no page lost
    covered = set()
    for c in chunks:
        covered.update(c["pages"])
    assert covered == {1, 2, 3, 4, 5, 6}


def test_chunking_empty():
    assert rd.chunk_pages([], document_id="D1") == []
    assert rd.chunk_pages([{"page_number": 1, "text": "   "}], document_id="D1") == []


# ── 11. search ──────────────────────────────────────────────────────────────
def test_search_returns_grounded_excerpt():
    chunks = [
        {"document_id": "D1", "title": "T", "page_start": 14, "page_end": 14,
         "text": "Management said we are commissioning a new greenfield plant to double capacity."},
        {"document_id": "D1", "title": "T", "page_start": 2, "page_end": 2,
         "text": "Thank you all for joining the call today."},
    ]
    hits = rd.search_chunks(chunks, ["capacity", "greenfield"], top=1)
    assert len(hits) == 1
    assert hits[0]["page_start"] == 14
    assert "capacity" in hits[0]["excerpt"].lower()


# ── 12. UNKNOWN preservation ─────────────────────────────────────────────────
def test_no_documents_keeps_unknown(tmp_disc, monkeypatch):
    monkeypatch.setattr(rd, "_resolve_scrip_via_search", lambda q: None)   # cannot resolve
    monkeypatch.setattr(rd, "_http_json", lambda url: {"Table": []})
    res = rd.get_disclosure_evidence("NOSUCH")
    assert res["available"] is False
    # agent: no evidence -> all TS answers remain UNKNOWN
    answers = agent._validate_answers(None, [])
    assert all(a.answer == "UNKNOWN" for a in answers)
    assert len(answers) == 5


# ── 13. hallucination / grounding guard ─────────────────────────────────────
def test_grounding_guard_downgrades_unsupported_yes():
    raw = agent._LLMAnswerSet(answers=[
        agent._LLMAnswer(question_id="expansion", answer="YES", evidence="", source="x", confidence="high"),
    ])
    ans = {a.question_id: a for a in agent._validate_answers(raw, [])}
    assert ans["expansion"].answer == "UNKNOWN"      # YES with no evidence text -> UNKNOWN


def test_grounding_lifts_disclosure_source_and_page():
    evidence_items = agent._to_evidence(rt.CAT_DISCLOSURE, {
        "available": True, "source": "BSE disclosures", "data": {"evidence": [
            {"theme": "expansion", "excerpt": "commissioning a new greenfield plant to double capacity",
             "document_id": "D1", "title": "Concall Transcript (2026-08-05)", "page": "14",
             "publication_date": "2026-08-05",
             "source": "BSE: Concall Transcript (2026-08-05) p.14"}]}})
    raw = agent._LLMAnswerSet(answers=[
        agent._LLMAnswer(question_id="expansion", answer="YES",
                         evidence="commissioning a new greenfield plant to double capacity",
                         source="commissioning a new greenfield plant", confidence="high"),
    ])
    ans = {a.question_id: a for a in agent._validate_answers(raw, evidence_items)}
    assert ans["expansion"].answer == "YES"
    assert "p.14" in ans["expansion"].source           # grounded to real BSE source
    assert ans["expansion"].source_page == "14"        # page citation lifted


# ── 14. LangGraph tool integration + PIT threading ──────────────────────────
def test_dispatch_and_to_evidence_disclosure(monkeypatch):
    captured = {}

    def fake_get(symbol, max_publication_date=None):
        captured["symbol"] = symbol
        captured["cutoff"] = max_publication_date
        return {"available": True, "source": "BSE disclosures", "data": {"evidence": [
            {"theme": "new_growth_engine", "excerpt": "We entered a new EMS vertical this year.",
             "document_id": "D1", "title": "Concall (2026-08-05)", "page": "9",
             "publication_date": "2026-08-05", "source": "BSE: Concall (2026-08-05) p.9"}]}}

    monkeypatch.setattr(rt, "get_disclosure_evidence", fake_get)
    result = agent._dispatch_tool(rt.CAT_DISCLOSURE, "DIXON", "2021-01-01")
    assert captured == {"symbol": "DIXON", "cutoff": "2021-01-01"}   # PIT threaded to tool
    ev = agent._to_evidence(rt.CAT_DISCLOSURE, result)
    assert ev[0]["page"] == "9"
    assert ev[0]["category"] == rt.CAT_DISCLOSURE
    assert "EMS" in ev[0]["statement"]


def test_research_one_threads_cutoff_and_flows_evidence(tmp_path, monkeypatch):
    # isolate profile cache
    monkeypatch.setattr(agent, "_PROFILE_DIR", str(tmp_path / "profiles"))
    monkeypatch.setattr(agent.langchain_nim, "available", lambda: False)  # NIM off -> UNKNOWN answers
    seen = {}

    def fake_get(symbol, max_publication_date=None):
        seen["cutoff"] = max_publication_date
        return {"available": True, "source": "BSE disclosures", "data": {"evidence": [
            {"theme": "expansion", "excerpt": "doubling capacity at the new plant",
             "document_id": "D1", "title": "Concall (2026-08-05)", "page": "14",
             "publication_date": "2026-08-05", "source": "BSE: Concall (2026-08-05) p.14"}]}}

    monkeypatch.setattr(rt, "get_disclosure_evidence", fake_get)
    profile = agent.research_one("DIXON", categories=[rt.CAT_DISCLOSURE], use_cache=False,
                                 persist=False, max_publication_date="2021-01-01")
    assert seen["cutoff"] == "2021-01-01"                     # cutoff enforced in tool
    disc = [e for e in profile["evidence"] if e["category"] == rt.CAT_DISCLOSURE]
    assert disc and disc[0]["page"] == "14"                   # evidence flows with provenance
    # NIM unavailable -> answers preserved as UNKNOWN (no fabrication)
    assert all(a["answer"] == "UNKNOWN" for a in profile["ts_answers"])


# ── drop-folder fallback ─────────────────────────────────────────────────────
def test_drop_folder_fallback(tmp_disc, monkeypatch):
    monkeypatch.setattr(rd, "_resolve_scrip_via_search", lambda q: None)   # BSE resolves nothing
    monkeypatch.setattr(rd, "_http_json", lambda url: {"Table": []})
    folder = os.path.join(rd._DROP_DIR, "DIXON")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "2024-05-10 Q4 concall transcript.pdf"), "wb") as f:
        f.write(b"%PDF-1.4 drop")
    docs = rd.discover_disclosures("DIXON")
    assert len(docs) == 1
    assert docs[0]["source"] == "MANUAL_DROP"
    assert docs[0]["publication_date"] == "2024-05-10"
    assert docs[0]["document_type"] == rd.CONCALL_TRANSCRIPT
    # honors PIT cutoff too
    assert rd.discover_disclosures("DIXON", max_publication_date="2020-01-01") == []


# ── retrieval precision: excerpt avoids boilerplate, scoring favours coverage ─
def test_excerpt_prefers_substantive_over_boilerplate():
    text = ("Ladies and gentlemen, good day and welcome to the Q1 FY27 Earnings "
            "Conference Call. The next question is from the line of Aditya. "
            "We have commenced manufacturing of highly complex telecom radios and "
            "plan to expand plant capacity with fresh capex. Thank you all for joining.")
    ex = rd._excerpt(text, rd.TS_THEME_QUERIES["expansion"])
    assert "capacity" in ex.lower() or "capex" in ex.lower()
    assert "ladies and gentlemen" not in ex.lower()   # boilerplate not selected
    assert "welcome to" not in ex.lower()


def test_score_chunk_rewards_distinct_coverage_over_keyword_spam():
    terms = rd.TS_THEME_QUERIES["expansion"]
    dense = "New capex expansion of plant capacity was announced with a rising order book."
    spam = ("capacity " * 40) + "and the moderator said thank you and good day"
    # 3+ distinct terms in a crisp sentence must beat one keyword repeated many times
    assert rd.score_chunk(dense, terms) >= rd.score_chunk(spam, terms)
    # a chunk with no theme term scores exactly zero (dropped by search)
    assert rd.score_chunk("The weather today is pleasant.", terms) == 0.0


def test_search_skips_boilerplate_and_returns_two_per_theme():
    chunks = [
        {"document_id": "D1", "title": "T", "page_start": 1, "page_end": 3,
         "text": ("Ladies and gentlemen, welcome to the earnings call. Moderator: the "
                  "next question is from the line of Rahul. We are expanding capacity "
                  "with new capex and a record order book this year.")},
        {"document_id": "D1", "title": "T", "page_start": 4, "page_end": 6,
         "text": "We commissioned a new plant to raise utilisation and capacity."},
    ]
    hits = rd.search_chunks(chunks, rd.TS_THEME_QUERIES["expansion"], top=2)
    assert len(hits) == 2
    # the operator boilerplate must not be the returned excerpt for page 1-3
    top = next(h for h in hits if h["page_start"] == 1)
    assert "ladies and gentlemen" not in top["excerpt"].lower()
    assert "capacity" in top["excerpt"].lower() or "capex" in top["excerpt"].lower()
