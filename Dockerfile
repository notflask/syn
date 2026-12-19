FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SYN_HOME=/data \
    SYN_HOST=0.0.0.0 \
    SYN_PORT=8765

RUN groupadd --gid 1000 syn \
    && useradd --uid 1000 --gid 1000 --home-dir /app --shell /usr/sbin/nologin syn \
    && mkdir -p /app /data \
    && chown -R syn:syn /app /data

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY db ./db

RUN pip install --no-cache-dir . \
    && chown -R syn:syn /app

USER syn

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=3)"]

ENTRYPOINT ["python", "-m", "syn.dashboard"]
CMD ["serve"]
