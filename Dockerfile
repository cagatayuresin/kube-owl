# ---------------------------------------------------------------- builder --
# Compiles/installs the pinned Python dependencies into an isolated prefix.
FROM python:3.11-slim-bookworm AS builder

# Build tools needed by packages without prebuilt wheels.
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ---------------------------------------------------------------- runtime --
FROM python:3.11-slim-bookworm

LABEL org.opencontainers.image.title="KubeOwl" \
      org.opencontainers.image.description="AI-powered Kubernetes operations assistant with multi-agent RAG" \
      org.opencontainers.image.source="https://github.com/cagatayuresin/kube-owl" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.authors="Çağatay ÜRESİN <cagatayuresin@gmail.com>"

WORKDIR /app

COPY --from=builder /install /usr/local

# Copy only what the application needs at runtime — never the whole context
# (keeps .env, .git, and local data out of the image).
COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY runbooks/ ./runbooks/

# Run as a dedicated non-root user.
RUN useradd --uid 1000 --create-home appuser \
    && mkdir -p data/chromadb data/uploads \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# curl-free healthcheck: the runtime Python is always available.
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=5)"]

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
