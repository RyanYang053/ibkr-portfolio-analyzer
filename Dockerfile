# The web UI is static, so Node.js is only needed while building.
FROM node:22-slim AS web
WORKDIR /src
COPY ai-portfolio-intelligence/package.json ai-portfolio-intelligence/package-lock.json ./
COPY ai-portfolio-intelligence/apps/web/package.json apps/web/
COPY ai-portfolio-intelligence/apps/desktop/package.json apps/desktop/
RUN npm ci --workspace apps/web --no-audit --no-fund
COPY ai-portfolio-intelligence/apps/web apps/web
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run web:build

FROM python:3.13-slim
LABEL org.opencontainers.image.source="https://github.com/RyanYang053/ibkr-portfolio-analyzer" \
      org.opencontainers.image.description="Private, read-only analytics for Interactive Brokers portfolios" \
      org.opencontainers.image.licenses="MIT"
WORKDIR /srv
COPY ai-portfolio-intelligence/apps/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && useradd --create-home --uid 1000 analyzer \
 && install -d -o analyzer -g analyzer /data
COPY ai-portfolio-intelligence/apps/api/app app
COPY --from=web /src/apps/web/out app/web_dist
USER analyzer
VOLUME /data
EXPOSE 8321
ENV PORTFOLIO_IN_CONTAINER=1 \
    PORTFOLIO_PUBLIC_HOSTS=localhost:8321,127.0.0.1:8321 \
    PORTFOLIO_DATA_DIR=/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
HEALTHCHECK --start-period=30s --interval=60s --timeout=5s \
  CMD ["python", "-c", "import urllib.error, urllib.request as r\ntry: r.urlopen(r.Request('http://127.0.0.1:8321/', headers={'Host': '127.0.0.1:8321'}), timeout=4)\nexcept urllib.error.HTTPError as e: raise SystemExit(e.code != 401)"]
ENTRYPOINT ["python", "-m", "app"]
