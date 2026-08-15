"""THROWAWAY spike: prove we can discover + download + extract BSE disclosure PDFs
from THIS environment. Not the real module. Not committed.

Chain per symbol:
  NSE symbol -> ISIN (EQUITY_L.csv) -> BSE scrip code (BSE search) -> announcements
  -> filter concall transcript / investor presentation -> download PDF -> pypdf extract.
"""
from __future__ import annotations
import csv
import io
import json
import re
import sys
import time
from datetime import datetime, timedelta

import requests

try:
    import pypdf
except Exception as e:  # pragma: no cover
    print("pypdf import failed:", e)
    sys.exit(1)

TEST_SYMBOLS = ["RELIANCE", "DIXON", "NETWEB"]  # large / mid / small
# Known BSE codes as fallback so the download chain can be tested even if search is gated.
KNOWN_BSE = {"RELIANCE": "500325", "DIXON": "540699", "NETWEB": "543960", "TCS": "532540"}

BSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.bseindia.com/",
    "Origin": "https://www.bseindia.com",
}

DOC_PATTERNS = re.compile(
    r"(transcript|investor\s*presentation|earnings\s*call|con\.?\s*call|"
    r"analyst\s*meet|institutional\s*investor|audio|concall)",
    re.I,
)


def load_isin_map(path="EQUITY_L.csv"):
    m = {}
    with open(path, newline="") as f:
        for row in csv.reader(f):
            if len(row) >= 7 and row[0].strip().upper() in TEST_SYMBOLS:
                m[row[0].strip().upper()] = row[6].strip()
    return m


def make_session():
    s = requests.Session()
    s.headers.update(BSE_HEADERS)
    try:
        s.get("https://www.bseindia.com/", timeout=12)  # prime cookies
    except Exception as e:
        print("  [prime] warning:", e)
    return s


def resolve_scrip(session, symbol, isin):
    """Try BSE search by ISIN then by symbol. Returns (code, how) or (None, reason)."""
    for query in (isin, symbol):
        url = f"https://api.bseindia.com/BseIndiaAPI/api/PeerSmartSearch/w?Type=SS&text={query}"
        try:
            r = session.get(url, timeout=12)
        except Exception as e:
            print(f"  [resolve {query}] error: {e}")
            continue
        print(f"  [resolve {query}] HTTP {r.status_code} len={len(r.text)} ct={r.headers.get('content-type','')[:40]}")
        if r.status_code == 200 and r.text:
            codes = re.findall(r"scripcode=(\d{6})", r.text) or re.findall(r"\b(5\d{5})\b", r.text)
            if codes:
                return codes[0], f"search:{query}"
    return None, "search-failed"


def fetch_announcements(session, code):
    to_dt = datetime.now().strftime("%Y%m%d")
    from_dt = (datetime.now() - timedelta(days=730)).strftime("%Y%m%d")
    url = (
        "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w?"
        f"pageno=1&strCat=-1&strPrevDate={from_dt}&strScrip={code}"
        f"&strSearch=P&strToDate={to_dt}&strType=C"
    )
    try:
        r = session.get(url, timeout=15)
    except Exception as e:
        return None, f"error:{e}"
    print(f"  [ann {code}] HTTP {r.status_code} len={len(r.text)} ct={r.headers.get('content-type','')[:40]}")
    if r.status_code != 200:
        return None, f"http:{r.status_code}"
    try:
        data = r.json()
    except Exception:
        return None, "non-json (likely gated HTML)"
    return data.get("Table", []), "ok"


def try_download(session, attach):
    for base in (
        "https://www.bseindia.com/xml-data/corpfiling/AttachLive/",
        "https://www.bseindia.com/xml-data/corpfiling/AttachHis/",
    ):
        url = base + attach
        try:
            r = session.get(url, timeout=25)
        except Exception as e:
            print(f"    [dl] {base[-15:]} error {e}")
            continue
        ct = r.headers.get("content-type", "")
        if r.status_code == 200 and (r.content[:4] == b"%PDF" or "pdf" in ct.lower()):
            return r.content, url
        print(f"    [dl] {url[-40:]} HTTP {r.status_code} ct={ct[:30]} first4={r.content[:4]!r}")
    return None, None


def extract_pdf(content):
    reader = pypdf.PdfReader(io.BytesIO(content))
    n = len(reader.pages)
    txt = ""
    for i, pg in enumerate(reader.pages[:3]):
        txt += (pg.extract_text() or "")
        if len(txt) > 400:
            break
    return n, txt.strip()[:300]


def main():
    isin_map = load_isin_map()
    print("ISIN map:", isin_map)
    session = make_session()
    results = {}
    for sym in TEST_SYMBOLS:
        print(f"\n===== {sym} =====")
        isin = isin_map.get(sym, "")
        code, how = resolve_scrip(session, sym, isin)
        if not code:
            code = KNOWN_BSE.get(sym)
            how = "known-fallback"
        print(f"  scrip_code={code} ({how})")
        res = {"code": code, "resolve": how, "docs": [], "downloaded": None}
        if not code:
            results[sym] = res
            continue
        anns, status = fetch_announcements(session, code)
        if anns is None:
            print(f"  announcements: {status}")
            results[sym] = res | {"ann_status": status}
            continue
        matches = []
        for a in anns:
            blob = f"{a.get('NEWSSUB','')} {a.get('HEADLINE','')} {a.get('CATEGORYNAME','')} {a.get('SUBCATNAME','')}"
            if DOC_PATTERNS.search(blob) and a.get("ATTACHMENTNAME"):
                matches.append(a)
        print(f"  total announcements={len(anns)}  matched concall/IR={len(matches)}")
        for a in matches[:5]:
            print(f"    - {a.get('NEWS_DT','')[:10]} | {a.get('CATEGORYNAME','')}/{a.get('SUBCATNAME','')} | "
                  f"{(a.get('NEWSSUB','') or a.get('HEADLINE',''))[:70]} | {a.get('ATTACHMENTNAME','')}")
        res["docs"] = [
            {"date": a.get("NEWS_DT", "")[:10], "title": (a.get("NEWSSUB") or a.get("HEADLINE") or "")[:80],
             "cat": f"{a.get('CATEGORYNAME','')}/{a.get('SUBCATNAME','')}", "attach": a.get("ATTACHMENTNAME")}
            for a in matches
        ]
        for a in matches[:3]:
            content, url = try_download(session, a.get("ATTACHMENTNAME"))
            if content:
                try:
                    pages, preview = extract_pdf(content)
                    print(f"  DOWNLOADED {a.get('ATTACHMENTNAME')} bytes={len(content)} pages={pages}")
                    print(f"    preview: {preview[:150]!r}")
                    res["downloaded"] = {"attach": a.get("ATTACHMENTNAME"), "bytes": len(content),
                                          "pages": pages, "url": url}
                    break
                except Exception as e:
                    print(f"  extract failed: {e}")
        results[sym] = res
        time.sleep(1)

    print("\n\n========== SPIKE VERDICT ==========")
    ok_docs = 0
    for sym, r in results.items():
        got = r.get("downloaded")
        ok_docs += 1 if got else 0
        print(f"{sym}: code={r.get('code')} resolve={r.get('resolve')} "
              f"matched={len(r.get('docs', []))} downloaded={'YES ' + str(got['pages']) + 'p' if got else 'no'}")
    print(f"\nSymbols with a real downloaded+extracted PDF: {ok_docs}/{len(results)}")
    print("PASS" if ok_docs >= 2 else "FAIL (need >=2-3 real docs)")


if __name__ == "__main__":
    main()
