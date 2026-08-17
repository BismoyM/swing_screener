# Single-service image for the NSE AI Terminal dashboard.
#
# Stage 1 compiles the Vite/React frontend; stage 2 serves BOTH that static
# dashboard AND the FastAPI demo API from one uvicorn process on one port.
# Because the frontend calls the same origin ("/api"), there is no CORS to
# configure and only ONE service to deploy — ideal for sharing a link.
#
# Ships DEMO DATA ONLY (DEMO_MODE=true, NSE_LIVE=0): deterministic, self-
# contained, no broker login, no external services, no secrets required.
#
# Build:  docker build -t nse-terminal -f nse-ai-terminal/Dockerfile nse-ai-terminal
# Run:    docker run --rm -p 8001:8001 nse-terminal   # then open http://localhost:8001

# ---- stage 1: build the frontend ----
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
# No VITE_BACKEND_URL is set, so the production build defaults to same-origin "/api".
RUN npm run build

# ---- stage 2: backend + static dashboard ----
FROM python:3.11-slim AS app
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist ./static
# Safe defaults for a shared demo. Override at deploy time only if you truly
# intend to expose LIVE data (which would reveal your real portfolio/broker).
ENV DEMO_MODE=true \
    NSE_LIVE=0 \
    CORS_ORIGINS=* \
    FRONTEND_DIST=/app/static \
    PORT=8001
EXPOSE 8001
# Respect the platform-provided $PORT (Render/Railway/Fly set it); default 8001.
CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT:-8001}"]
