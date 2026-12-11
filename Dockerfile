FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    REPORADAR_DB_PATH=/data/graph.rl

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md ./
COPY reporadar ./reporadar
RUN pip install --no-cache-dir '.[mcp]' \
    && mkdir -p /data \
    && useradd --system --uid 10001 --create-home reporadar \
    && chown -R reporadar:reporadar /app /data

USER 10001:10001
EXPOSE 8765
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=3)"
CMD ["reporadar-mcp", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8765", "--db", "/data/graph.rl"]
