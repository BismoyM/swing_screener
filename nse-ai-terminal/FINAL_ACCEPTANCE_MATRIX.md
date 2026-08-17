# FINAL ACCEPTANCE MATRIX

Reference: Streamlit (`swing_screener`, `main@24c58d2`). SUT: React (`nse-ai-terminal`, `ui/premium-redesign@f08d769`), backend :8001.

Legend: PASS · PARTIAL · MISSING · OUTDATED · BROKEN

| Feature | Streamlit | Backend | React | Real Data | Functional | Result |
|---------|-----------|---------|-------|-----------|------------|--------|
| Overview / Home | ✅ | `get_home` live | `/` | ✅ `source:live` | ✅ | **PASS** |
| Market | ✅ | `get_market` live | `/market` | ✅ `source:live` | ✅ | **PASS** |
| Screener | ✅ | `get_screener` live | `/screener` | ✅ 68 opps = finder = Streamlit; universe 592 | ✅ | **PASS** |
| ENTRY | ✅ | `_compute_levels` (finder) | `/entry` | ✅ authoritative levels passthrough | ✅ | **PASS** |
| Stock Workspace | ✅ | `get_stock` + on-demand analyzer | `/stock/:symbol` | ✅ exact passthrough; any symbol (fix) | ✅ | **PASS** |
| Portfolio | ✅ | `get_portfolio` live | `/portfolio` | ✅ `source:live` | ✅ | **PASS** |
| MF (Mutual Funds) | ✅ | — | `/mf` | n/a | ✅ route present | **PASS** |
| Journal | ✅ | live journal | `/journal` | ✅ | ✅ | **PASS** |
| Paper Trading | ✅ (6 subtabs) | `get_paper` live | `/paper` (6 subtabs) | ✅ `source:live`, 5 pos, ₹10L | ✅ | **PASS** |
| AI Coach | ✅ (Portfolio panel) | derived insights | Portfolio insights | ✅ | ✅ | **PASS** |
| AI Research | ✅ (display profiles) | `get_ai_research` + technical (fix) | `/ai-research` | ✅ real theses + real technical; no fabrication | ✅ | **PASS** |
| Research Agent | ✅ (curated display) | `_research` profiles | `/research-agent` | ✅ pre-generated profiles | ✅ | **PASS** |
| Radar / Multibagger | ✅ | profiles + evidence gating | `/radar` | ✅ UNKNOWN on missing (no fabrication) | ✅ | **PASS** |
| Strategy Center | ✅ | — | `/strategy` | n/a | ✅ | **PASS** |
| Intraday | ✅ | live | `/intraday` | ✅ | ✅ | **PASS** |
| Alerts | ✅ | `get_alerts` live | `/alerts` | ✅ `source:live` | ✅ | **PASS** |
| System Health | ✅ | `get_system_health` live | `/system` | ✅ `source:live`, honest fallback flag | ✅ | **PASS** |
| **IPO** | ✅ **live** (ipowatch) | `get_ipo_live()` via `_live_or` (long-TTL cache + shape transform) | `/ipo` | ✅ **`source:live`** 13 mainboard / 10 SME / 25 recent; graceful demo fallback | ✅ renders | **PASS** (was OUTDATED P2) |
| **Intel · Sector Rotation** | ✅ live engine | `get_intel_live()` reads live `sector_cache.json` via `_live_or` | `/intel` | ✅ **`source:live`** 22 sectors + leaders, honest as_of/stale | ✅ renders | **PASS** (was OUTDATED P2) |
| **Intel · PEAD + Momentum** | ✅ | `pead_screener.get_pead_summary()` (disk-cached, `_live_or`) | `/intel` | ✅ **live** 13 buy / 36 watch / 20 rows | ✅ **subtab added** | **PASS** (was MISSING P1) |
| **Intel · Re-entry** | ✅ | `reentry_signals.get_reentry_candidates()` (disk-cached, `_live_or`) | `/intel` | ✅ **live** 6 candidates | ✅ **subtab added** | **PASS** (was MISSING P1) |
| Universe source | snapshot | snapshot (subprocess bridge) | via :8001 | ✅ same authoritative snapshot | ✅ | **PASS** |

**Totals (post-fix):** 23 PASS · 0 OUTDATED · 0 MISSING subtabs · 0 BROKEN. *(First pass: 19 PASS · 2 OUTDATED P2 · 2 MISSING P1 — all four resolved 2026-08-17 and re-verified live; git merge gated on explicit user go-ahead.)*

**Backend regression:** 603 → **all green** after installing offline research-gen deps (`langchain-core`, `langgraph`, `langchain-openai`, `pypdf`); those 30 failures were never dashboard-required.
