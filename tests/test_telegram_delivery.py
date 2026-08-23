"""Tests for full-report Telegram mirroring.

Covers the chunked long-message sender (Telegram's 4096-char cap) and the
Multibagger Radar -> Telegram digest builder. Fully offline: the network POST is
monkeypatched, so no real Telegram traffic is generated.
"""
import notify
import tab_multibagger_radar as radar_ui


# ── chunked sender ────────────────────────────────────────────────────────────

def test_split_telegram_respects_limit_and_keeps_all_lines():
    lines = ["line-{} ".format(i) + "x" * 50 for i in range(400)]
    text  = "\n".join(lines)
    chunks = notify._split_telegram(text, limit=1000)
    assert len(chunks) > 1
    assert all(len(c) <= 1000 for c in chunks)
    joined = "\n".join(chunks)
    for ln in lines:
        assert ln in joined


def test_split_telegram_hard_wraps_overlong_single_line():
    text = "y" * 9000
    chunks = notify._split_telegram(text, limit=3800)
    assert all(len(c) <= 3800 for c in chunks)
    assert "".join(chunks) == text


def test_send_telegram_long_aggregates_status(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "_telegram_enabled", lambda: True)
    monkeypatch.setattr(notify, "_post_telegram",
                        lambda text, parse_mode=None: sent.append(text) or True)
    assert notify.send_telegram_long("a\nb\nc") == "sent"
    assert sent  # at least one chunk was sent


def test_send_telegram_long_reports_failure(monkeypatch):
    monkeypatch.setattr(notify, "_telegram_enabled", lambda: True)
    monkeypatch.setattr(notify, "_post_telegram", lambda text, parse_mode=None: False)
    assert notify.send_telegram_long("hello") == "failed"


def test_send_telegram_long_disabled(monkeypatch):
    monkeypatch.setattr(notify, "_telegram_enabled", lambda: False)
    assert notify.send_telegram_long("hello") == "disabled"


# ── radar digest ──────────────────────────────────────────────────────────────

def _row(symbol, section, ts=4, score=80, asym="HIGH", incomplete=False,
         sector="Capital-Goods", theme="Govt Capex", cyc="STRUCTURAL",
         cls="ACCELERATING", tier_rank=3, risks=None):
    return {
        "symbol": symbol,
        "company_name": symbol + " Ltd",
        "sector": sector,
        "primary_theme": theme,
        "multibagger_radar_score": score,
        "radar_classification": cls,
        "multibagger_section": section,
        "multibagger_tier_rank": tier_rank,
        "transformation_count": ts,
        "scale_asymmetry": asym,
        "cyclicality": cyc,
        "data_incomplete": incomplete,
        "top_risks": risks or [],
    }


def test_format_radar_telegram_includes_shortlist_and_watchlist():
    rows = [
        _row("DIACABS", "MULTIBAGGER_SHORTLIST", score=82, tier_rank=3),
        _row("JAYNECOIND", "MULTIBAGGER_SHORTLIST", score=78, tier_rank=3),
        _row("SHANTIGOLD", "TRANSFORMATION_WATCHLIST", score=70, tier_rank=2),
        _row("CHENNPETRO", "TRANSFORMATION_WATCHLIST", score=68, cyc="CYCLICAL"),
        _row("SYRMA", "MULTIBAGGER_SHORTLIST", incomplete=True),
    ]
    msg = radar_ui.format_radar_telegram(rows)
    assert isinstance(msg, str)
    assert "DIACABS" in msg and "JAYNECOIND" in msg
    assert "SHANTIGOLD" in msg and "CHENNPETRO" in msg
    assert "MULTIBAGGER SHORTLIST" in msg
    assert "TRANSFORMATION WATCHLIST" in msg
    assert "RESEARCH ONLY" in msg
    assert "SYRMA" in msg              # incomplete row flagged, not ranked
    assert "Cyclical" in msg          # CHENNPETRO cyclical tag


def test_format_radar_telegram_handles_empty():
    assert "No qualifying" in radar_ui.format_radar_telegram([])
