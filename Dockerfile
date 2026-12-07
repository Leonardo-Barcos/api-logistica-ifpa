# ---- Estágio 1: instala as dependências num ambiente virtual isolado ----
FROM python:3.11-alpine AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copiar só o requirements.txt primeiro faz o Docker reaproveitar esta camada
# enquanto as dependências não mudarem, mesmo que o código mude.
COPY requirements.txt .
RUN pip install -r requirements.txt \
    && pip uninstall -y pip setuptools


# ---- Estágio 2: imagem final, sem pip, cache ou arquivos de build ----
FROM python:3.11-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=5000 \
    WEB_CONCURRENCY=2 \
    DB_PATH=/app/data/logistica.db

# Processo roda sem privilégios de root. O código pertence ao root e o
# usuário "app" só pode escrever na pasta do banco.
RUN addgroup -S app && adduser -S -G app -H app

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY app ./app
RUN mkdir -p /app/data && chown app:app /app/data

USER app
EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD wget -qO- "http://127.0.0.1:${PORT}/api/v1/health" > /dev/null || exit 1

# O Render informa a porta pela variável PORT. "exec" faz o Uvicorn virar o
# PID 1 e receber o SIGTERM do deploy, encerrando as conexões com elegância.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers ${WEB_CONCURRENCY} --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
