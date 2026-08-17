# GitHub Actions — CI/CD for the Swing Screener monorepo

This repo is a **monorepo** with three parts:

| Part | Path | Stack |
|------|------|-------|
| Screener | repo root | Python 3.9 (Streamlit, `daily_engine/`, `strategies/`, `tests/`) |
| Frontend | `nse-ai-terminal/frontend` | React + Vite |
| Backend  | `nse-ai-terminal/backend`  | FastAPI |

## Workflows

| File | Trigger | What it does | Secrets? |
|------|---------|--------------|:--:|
| `ci.yml` | push / PR / manual | 3 parallel jobs: Python syntax + tests, frontend build, backend syntax | ❌ none |
| `cd.yml` | push to `main` / tag `v*` / manual | Build frontend → **Docker image → GHCR**; on tags also a **GitHub Release** | ❌ only built-in `GITHUB_TOKEN` |
| `scheduled-tasks.yml` | weekly schedule + manual | Teaching demo for scheduled jobs + IST→UTC cron templates | ❌ demo job only |

Nothing here touches the enterprise account — everything runs on `github.com` / this repo only.

## CI — what each job proves

- **python-screener**: `compileall` (fast, no deps) + best-effort `pytest`
  (tests are `continue-on-error` because some import the gitignored
  `credentials.py`; add secrets or skip on CI, then make them blocking).
- **frontend**: `npm ci && npm run build`, uploads `dist/` as an artifact.
- **backend**: `compileall` of the FastAPI app.

## CD — how delivery works

On every push to `main` (and on version tags), `cd.yml` builds the frontend
into a Docker image and pushes it to the **GitHub Container Registry**:

```
ghcr.io/<your-user>/swing_screener-frontend:latest      # from main
ghcr.io/<your-user>/swing_screener-frontend:sha-abc123  # every commit
ghcr.io/<your-user>/swing_screener-frontend:1.2.3       # from tag v1.2.3
```

Cut a release + versioned image:

```bash
git tag v0.1.0 && git push origin v0.1.0
```

Pull/run the image anywhere:

```bash
docker run -p 8080:80 ghcr.io/<your-user>/swing_screener-frontend:latest
# open http://localhost:8080  (expects a backend at /api — see "next steps")
```

GHCR works on **private** repos (Pages does not, without GitHub Pro), which is
why we ship an image rather than deploy to Pages.

### Next steps (when you want full deploy)
1. Containerise the backend (`nse-ai-terminal/backend` + root `requirements.txt`),
   push a second image, and run both behind a reverse proxy that maps `/api`.
2. Move state off the ephemeral runner (cloud DB) if any job needs your `.db` files.
3. Add real deploy secrets (host token, etc.) under **Settings → Secrets → Actions**.

## Scheduling jobs (cron → Actions)

The Python automations still run from your Mac's crontab. If you move any to
Actions, remember:

1. **UTC only.** Actions cron ignores IST — subtract 5h30m (India has no DST).
2. **Not precise.** Scheduled runs drift 5–15+ min or skip under load (min ≈ 5 min).
   → keep `* 9-15` paper_monitor and `*/5`·`*/10`·`*/15` intraday jobs on cron.
3. **Ephemeral runners.** Local SQLite DBs don't exist on the runner.

| Good to move | IST | UTC cron |
|--------------|-----|----------|
| universe | Sat 07:00 | `30 1 * * 6` |
| weekly | Sat 09:00 | `30 3 * * 6` |
| health | Sun 09:30 | `0 4 * * 0` |
| morning | Mon–Fri 09:00 | `30 3 * * 1-5` |

## Adding secrets

Repo → **Settings → Secrets and variables → Actions → New repository secret**
(e.g. `ANGEL_API_KEY`, `ANGEL_CLIENT_ID`, `ANGEL_MPIN`, `ANGEL_TOTP_SECRET`,
`SMTP_USER`, `SMTP_PASS`). `credentials.py` stays gitignored — never commit it.
