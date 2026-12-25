FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package*.json ./
ENV ONNXRUNTIME_NODE_INSTALL=skip
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ENV VITE_REPOMIND_CLOUD=1
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
RUN useradd --create-home --uid 10001 repomind
WORKDIR /app
COPY backend/requirements-cloud.txt /tmp/requirements-cloud.txt
RUN pip install --no-cache-dir -r /tmp/requirements-cloud.txt
COPY backend/app ./backend/app
COPY samples/RepoMind-Integration-Demo.zip ./samples/RepoMind-Integration-Demo.zip
COPY --from=frontend-build /build/frontend/dist ./frontend/dist
USER 10001
WORKDIR /app/backend
EXPOSE 8000
CMD ["sh","-c","exec python -m uvicorn app.cloud_main:create_app --factory --host 0.0.0.0 --port \"$PORT\" --workers 1 --limit-concurrency 16 --timeout-keep-alive 5 --no-access-log --no-proxy-headers"]
