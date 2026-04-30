# =============================================================================
# DM-Orchestrator — Dockerfile
# =============================================================================
# Multi-stage build para imagem de produção mínima.
#
# Build:
#   docker build -t dm-orchestrator:2.0.0 .
#
# Executar API:
#   docker run -p 8000:8000 --env-file .env dm-orchestrator:2.0.0
# =============================================================================

# ---- Stage 1: Build ----
FROM python:3.12-slim AS builder

WORKDIR /build

# Dependências do sistema
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc g++ build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copiar e instalar dependências
COPY pyproject.toml setup.py ./
COPY dm_orchestrator/ ./dm_orchestrator/

# Instalar com todas as extras
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir ".[all]" \
    && pip install --no-cache-dir uvicorn[standard]

# ---- Stage 2: Produção ----
FROM python:3.12-slim AS production

# Criar usuário não-root
RUN groupadd --gid 1000 dmorch && \
    useradd --uid 1000 --gid dmorch --shell /bin/bash --create-home dmorch

WORKDIR /app

# Copiar Python environment do builder
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copiar código da aplicação
COPY --chown=dmorch:dmorch dm_orchestrator/ ./dm_orchestrator/
COPY --chown=dmorch:dmorch setup.py pyproject.toml ./

# Diretório de dados persistentes
RUN mkdir -p /data && chown dmorch:dmorch /data

USER dmorch

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DM_DATA_DIR=/data \
    DM_LOG_JSON=true \
    DM_LOG_LEVEL=INFO \
    DM_API_HOST=0.0.0.0 \
    DM_API_PORT=8000

EXPOSE 8000

VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')"

CMD ["python", "-m", "uvicorn", "dm_orchestrator.api.server:app", \
     "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
