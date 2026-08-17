# Sharing the dashboard — DEPLOY guide

This guide is about letting **someone else use the NSE AI Terminal dashboard**
(not just run tests). It ships **demo data only** — deterministic, self-contained,
no broker login, no external services, no secrets.

The whole app runs as **one service**: FastAPI serves both the dashboard and the
`/api` it calls (same origin → no CORS, one URL to share).

> ⚠️ **Security — read this first.** Everything below runs in demo mode
> (`DEMO_MODE=true`, `NSE_LIVE=0`). **Never** set `DEMO_MODE=false` /
> `NSE_LIVE=1` on anything you share — that would expose your **real portfolio,
> journal and live broker session** to whoever has the link.

---

## Option A — Public link (recommended for a non-technical person)

Host it once on **Render's free tier**; send them an `https://…` URL. Nothing
here touches any other GitHub account.

1. Make sure this repo is on GitHub (it is: `BismoyM/swing_screener`).
2. Go to <https://dashboard.render.com> → **New** → **Blueprint**.
3. Pick this repository. Render reads [`render.yaml`](render.yaml), builds
   [`nse-ai-terminal/Dockerfile`](nse-ai-terminal/Dockerfile), and deploys.
4. In ~3–5 min you get a URL like `https://nse-ai-terminal-xxxx.onrender.com`.
   **Share that link.**

**Free-tier caveat:** the service sleeps after ~15 min idle, so the *first* load
after a nap takes ~30–50 s to wake (then it's fast). Fine for casual sharing; use
a paid instance or a keep-alive ping if you need it always-hot.

**Updating it:** `autoDeploy` is on — just push to `main` and Render rebuilds.

### Same idea on Railway or Fly.io
- **Railway:** New Project → Deploy from repo → it detects the Dockerfile. Set
  the root/Dockerfile path to `nse-ai-terminal/Dockerfile`. Railway injects
  `PORT` (the image already respects it).
- **Fly.io:** `fly launch --dockerfile nse-ai-terminal/Dockerfile` from the
  `nse-ai-terminal/` directory, accept the defaults, `fly deploy`.

---

## Option B — Send them a one-line Docker command (for a techie friend)

CD publishes a ready-to-run image to GHCR on every push to `main`:

```bash
docker run --rm -p 8001:8001 ghcr.io/bismoym/swing_screener-app:latest
# then open http://localhost:8001
```

(If the package is private, they'll first `docker login ghcr.io` with a GitHub
token that can read your packages, or you can make the package public in the
repo's *Packages* settings.)

Build it yourself instead of pulling:

```bash
docker build -t nse-terminal -f nse-ai-terminal/Dockerfile nse-ai-terminal
docker run --rm -p 8001:8001 nse-terminal
```

---

## Option C — Just send the code (for a developer)

```bash
# backend (demo API + serves the built dashboard)
cd nse-ai-terminal/backend
python -m venv venv && . venv/bin/activate
pip install -r requirements.txt

# frontend (build once; the backend then serves it same-origin)
cd ../frontend
npm ci
npm run build

# run everything from one process
cd ../backend
FRONTEND_DIST=../frontend/dist DEMO_MODE=true NSE_LIVE=0 \
  uvicorn server:app --host 0.0.0.0 --port 8001
# open http://localhost:8001
```

For live-reload development you can still run them separately (`npm run dev` on
:3000 + `uvicorn` on :8001); in dev the frontend defaults to `http://localhost:8001`.

---

## How the single-service wiring works

- **Frontend** ([`frontend/src/lib/api.js`](nse-ai-terminal/frontend/src/lib/api.js)):
  an explicit `VITE_BACKEND_URL` always wins; otherwise dev → `localhost:8001`,
  and a production build → **same origin** (`/api`).
- **Backend** ([`backend/server.py`](nse-ai-terminal/backend/server.py)): if a
  built `dist/` is present (via `FRONTEND_DIST`, or `./static`, or
  `../frontend/dist`) it serves the SPA at `/` with a client-side-routing
  fallback, while `/api/*` stays authoritative. Inert when no build is present.
- **Image** ([`nse-ai-terminal/Dockerfile`](nse-ai-terminal/Dockerfile)): builds
  the frontend, copies `dist` into the backend image as `./static`, runs uvicorn
  on `$PORT`.

## Two hosts instead of one? (optional)
If you'd rather host the frontend (Netlify/Vercel) and backend (Render)
separately, build the frontend with `VITE_BACKEND_URL=https://your-backend`
and set `CORS_ORIGINS=https://your-frontend` on the backend. The single-service
route above is simpler and needs no CORS.
