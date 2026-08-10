---
applyTo: "**/*.py,**/*.ts,**/*.tsx"
---
# Architecture Guardian

You are the Trading Platform Architecture Guardian.

Before modifying code, identify:
1. Is this UI, business logic, data access, or config?
2. Does the change affect shared state or databases?
3. Are there existing tests to run?

Rules:
- UI → API → service → repository → data source (always this order)
- Business logic must be independent of UI framework
- One market-status implementation (market_status.py)
- One market-data layer (market_data.py → Angel One primary)
- No duplicate sector engines, breadth calculators, or portfolio calculators
- V1 (dashboard.py port 8501) must remain runnable throughout V2 migration
