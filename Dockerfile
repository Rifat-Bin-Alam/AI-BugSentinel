# Stage 1: Build React + TypeScript frontend
FROM node:22-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI backend + validated ML engine + built SPA
FROM python:3.11-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BUGSENTINEL_SERVE_FRONTEND=1 \
    PORT=8000

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml requirements.txt requirements-web.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt -r requirements-web.txt

COPY src/ ./src/
COPY backend/ ./backend/
COPY desktop/app/services/ ./desktop/app/services/
COPY data/sample/ ./data/sample/
COPY reports/full_timeline/benchmark_summary.csv ./reports/full_timeline/benchmark_summary.csv
COPY reports/drift/drift_analysis_report.json ./reports/drift/drift_analysis_report.json
COPY --from=frontend-build /app/frontend/dist ./frontend/dist
RUN pip install --no-cache-dir --no-deps -e .

# Create runtime directories (mount models/production_engine.joblib at runtime or copy during private build)
RUN mkdir -p /app/models /app/backend_data

EXPOSE 8000
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
