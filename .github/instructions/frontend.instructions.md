---
applyTo: "frontend/**/*.ts,frontend/**/*.tsx"
---
# Frontend Architecture Guardian

## V2 Tech Stack
- Next.js 14 (App Router) + TypeScript + Tailwind CSS
- SWR for data fetching (refreshInterval: 30s for market data)
- FastAPI backend on port 8000 (API rewrite in next.config.js)

## Design Tokens (match V1 dark theme exactly):
--bg-primary: #0D0D1A
--bg-secondary: #13131F
--gain: #00D4AA  (green)
--loss: #FF4757  (red)
--warn: #FFB547  (amber)
--accent: #7C6EFA (purple)
font-mono: JetBrains Mono / Fira Code

## Component rules:
- Every price display must show source + age (FreshnessIndicator)
- StatusBadge must reflect actual market status from API — never hardcode "LIVE"
- LoadingSkeleton for any data not yet loaded
- EmptyState when no data available
- ErrorState with retry for API failures
- Every number that can be null/undefined must show "—" not 0

## Data flow:
hooks/use*.ts (SWR) → lib/api.ts → FastAPI → Python services → existing modules

## TypeScript rules:
- All API responses typed via lib/types.ts matching backend Pydantic schemas
- No `any` type
- Optional chaining for all API data (data?.price ?? '—')
