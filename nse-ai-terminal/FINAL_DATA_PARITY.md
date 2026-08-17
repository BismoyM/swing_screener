# FINAL DATA PARITY

Authoritative chain: **snapshot (`~/swing_screener_journal.db`) → opportunity_finder → live_bridge subprocess → :8001 → React.** React must display, never recompute.

## Deep field parity — WSTCSTPAPR (in-snapshot, score 100)

| Field | Backend (snapshot) | React `/api/stock` | Match |
|-------|--------------------|--------------------|-------|
| price / close | 611.3499… | 611.35 | ✅ |
| score | 100 | 100 | ✅ |
| setup_type | Momentum Swing | Momentum Swing | ✅ |
| rsi | 62.7 | 62.7 | ✅ |
| adx | 62.5 | 62.5 | ✅ |
| entry_zone_low | 573.61 | 573.61 | ✅ |
| stop | 552.16 | 552.16 | ✅ |
| target_1 | 645.0 | 645.0 | ✅ |
| rr_ratio | 4.2 | 4.2 | ✅ |

**9/9 exact. 0 mismatches.** Timestamp: scan `2026-08-16T16:26:52`.

## Screener universe parity

| Metric | Authoritative | React | Match |
|--------|---------------|-------|-------|
| Raw qualifiers (score≥40, latest scan) | 592 | `universe_size` 592 | ✅ |
| Sector-diversified display set | `get_top_opportunities_from_snapshot()` = 68 | 68 rows | ✅ |
| min_score | 40 | 40 | ✅ |
| Streamlit display set | same fn = 68 | 68 | ✅ |

## Search-any-stock parity (delivered fix)

| Symbol | Class | React result | Correct? |
|--------|-------|--------------|----------|
| WSTCSTPAPR | in-snapshot | full workspace, score 100 (passthrough) | ✅ |
| YESBANK | not in 592, fetchable | live-computed workspace, score 10, ₹22.67, PULLBACK, NBFC | ✅ |
| IRCTC | not in 592, fetchable | live-computed workspace, score 29 | ✅ |
| TATAMOTORS | defunct ticker (2026 demerger) | honest "no market data" | ✅ (no fabrication) |
| FAKESYM123 | invalid | honest "no market data" | ✅ (no fabrication) |

## AI Research parity (delivered fix)

| Symbol | Class | `available` | Payload | Correct? |
|--------|-------|-------------|---------|----------|
| MINDACORP | profiled | true | 5 real transformation theses | ✅ |
| YESBANK | un-profiled, fetchable | false | + real technical snapshot (score 10, ₹22.67, trade plan) | ✅ (real data, no fake thesis) |
| FAKESYM123 | invalid | false | honest empty; `technical: null` | ✅ (no fabrication) |

## Endpoint data-source markers

| Endpoint | source | Live? |
|----------|--------|-------|
| /home, /market, /screener, /portfolio, /paper-trading, /alerts, /system-health, /stock | `live` | ✅ |
| /ipo | (none) | ❌ static `dd.get_ipo()` — **P2** |
| /intel | (none, `as_of` only) | ❌ static `dd.get_intel()` — **P2**, and missing 2 subtabs — **P1** |

**Demo fallback (`_live_or`) is always labeled `source:"demo"` and surfaced in the UI. No hardcoded financial literals in the frontend. Data mismatches found: 0.**
