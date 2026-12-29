# Development

## Set up

```bash
python start.py --demo
```

That creates `.venv`, installs everything and starts the app. For tests and linting, add the development packages
(on Windows the folder is `.venv\Scripts`):

```bash
.venv/bin/pip install -r ai-portfolio-intelligence/apps/api/requirements-dev.txt
```

## Work on the UI with live reload

Keep the demo running and let it accept the development server:

```bash
PORTFOLIO_PUBLIC_HOSTS=localhost:3000 python start.py --demo
```

In a second terminal, start the UI and open http://localhost:3000:

```bash
npm --prefix ai-portfolio-intelligence run web:dev
```

## Checks

From `ai-portfolio-intelligence/apps/api`:

```bash
python -m pytest tests -q
```

```bash
ruff check app tests && mypy app --explicit-package-bases --follow-imports=skip
```

From `ai-portfolio-intelligence`:

```bash
npm run web:lint && npm run web:typecheck && npm run web:test && npm run web:build
```

In a real browser, after building the UI (needs [Playwright](https://playwright.dev)):

```bash
PYTHON=../../../../.venv/bin/python node apps/web/e2e/run.mjs
```

Tests do not use the network. After changing an API route, run `python scripts/export_openapi.py` in `apps/api`.

## Where things are

```text
start.py                         sets up and starts everything
scripts/                         builds the wheel and the online demo
ai-portfolio-intelligence/
  apps/api/app/
    cli.py  standalone.py        command line; the server that joins UI and API on one port
    mcp_server.py                read-only tools for AI apps
    api/routes/                  HTTP API; insights.py and portfolio.py feed the pages
    services/broker/             Flex reports, IB Gateway, demo
    services/portfolio/          returns, income, trades, taxes, rebalancing
    services/risk/               volatility, value at risk, factors, stress
    services/demo/               the fictional market and accounts
  apps/web/
    app/  components/pages/      routes and pages
    components/charts/           SVG charts without a chart library
    lib/i18n/zh.ts               Chinese texts; a test reports missing ones
  apps/desktop/                  optional desktop shell (Tauri)
```

```mermaid
flowchart LR
  F[Flex XML files] --> E
  W[Flex Web Service] --> E
  G[IB Gateway, read-only] --> E
  E[Engine, Python] --> D[(SQLite on your disk)]
  E --> U[Web UI on 127.0.0.1]
  E --> M[MCP server]
  E --> R[HTML report]
  Y[Yahoo Finance] -. prices .-> E
```

The API also has routes the UI does not use, such as decision packets, planning and monitoring. They are experimental.

## Rules that keep the project trustworthy

- No code that places, changes or cancels orders. `tests/test_no_trading_guardrails.py` checks it.
- No invented figures: return nothing and say why.
- Only fictional data in tests, issues and screenshots.
- A calculation change comes with a test that fails without it.

## Add a language

Copy `apps/web/lib/i18n/zh.ts`, translate the values, and add the language in `lib/app.tsx` and the Settings page.

## Desktop app

`apps/desktop` wraps the same UI and engine in a native window. It needs [Rust](https://rustup.rs) and PyInstaller:

```bash
python scripts/build-backend-sidecar.py && npm run desktop:build
```

Installers from CI are unsigned. [desktop-release.md](desktop-release.md) describes signing.

## Release

1. Set the version in `apps/api/app/version.py` and add a section to `CHANGELOG.md`.
2. Publish a GitHub release with the tag `v` and that version. The Release workflow attaches the installable package and a
   sample report, and publishes the container image.
