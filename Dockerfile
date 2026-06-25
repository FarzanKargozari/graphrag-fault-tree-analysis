# syntax=docker/dockerfile:1
# =============================================================================
# Phase 7 dashboard — FastAPI backend + built React frontend.
# Slim runtime: NO torch/transformers/opencv/pymupdf (those are OCR-only and
# not in the dashboard's import chain). Data is mounted at runtime, not copied.
# =============================================================================

# ---- Stage 1: build the React frontend → /app/frontend/dist ----
FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# ---- Stage 2: Python runtime ----
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Runtime-only Python deps (slim — see requirements-dashboard.txt)
COPY requirements-dashboard.txt ./
RUN pip install --no-cache-dir -r requirements-dashboard.txt

# App source. Run from source via PYTHONPATH so deps.py's ROOT (parents[3])
# resolves to /app — keeping data/ and frontend/dist path math correct.
COPY src/ /app/src/

# Built frontend from stage 1
COPY --from=frontend /app/frontend/dist /app/frontend/dist

# Fail the build loudly if the slim deps miss anything the dashboard imports.
RUN python -c "import gfta.dashboard.app; print('dashboard import OK')"

EXPOSE 8050
CMD ["python", "-m", "gfta.dashboard", "--host", "0.0.0.0", "--port", "8050"]
