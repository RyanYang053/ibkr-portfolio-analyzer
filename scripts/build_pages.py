#!/usr/bin/env python3
"""Build the online demo: the real UI with recorded answers of the demo portfolio.

    python scripts/build_pages.py --output _site --base-path /ibkr-portfolio-analyzer

The result is a folder of static files for GitHub Pages. It contains fictional data only
and has nothing to connect to.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "ai-portfolio-intelligence"
API = PROJECT / "apps" / "api"
WEB = PROJECT / "apps" / "web"
PERIODS = ("1m", "3m", "6m", "ytd", "1y", "3y", "all")


def file_name(path: str) -> str:
    """Must match ``demoFile`` in apps/web/lib/api.ts."""
    return re.sub(r"[^A-Za-z0-9]+", "-", path.removeprefix("/")) + ".json"


def chinese(text: str) -> str:
    source = (WEB / "lib" / "i18n" / "zh.ts").read_text(encoding="utf-8")
    found = re.search(re.escape(json.dumps(text, ensure_ascii=False)) + r': ("(?:[^"\\]|\\.)*")', source)
    if found is None:
        raise SystemExit(f"No Chinese translation for: {text}")
    return json.loads(found.group(1))


def record(folder: Path) -> int:
    sys.path.insert(0, str(API))
    from app.cli import configure_environment

    token = "x" * 48
    configure_environment(demo=True, token=token)
    from fastapi.testclient import TestClient

    from app.core.desktop_bootstrap import bootstrap_desktop_persistence
    from app.main import app

    bootstrap_desktop_persistence()
    client = TestClient(app, base_url="http://127.0.0.1:8321", client=("127.0.0.1", 50000), headers={"X-Local-Session": token})
    folder.mkdir(parents=True)

    def save(path: str, method: str = "GET", target: str | None = None, **options) -> dict | list:
        response = client.request(method, path, **options)
        if response.status_code != 200:
            raise SystemExit(f"{method} {path} answered {response.status_code}: {response.text[:300]}")
        (folder / file_name(target or path)).write_text(response.text, encoding="utf-8")
        return response.json()

    def query(path: str, **values: object) -> str:
        return f"{path}?{urlencode({name: value for name, value in values.items() if value is not None})}"

    for path in ("/broker/status", "/broker/flex/status", "/ai/status", "/version"):
        save(path)
    accounts = [row["id"] for row in save("/broker/accounts")]
    watched = [row["symbol"] for row in save("/watchlist")]
    save(query("/portfolio/quotes", symbols=",".join(watched)))
    for account in ["all", *accounts]:
        for name in ("summary", "price-trends", "income", "advanced-risk", "tax-report", "trades", "rebalance-plan"):
            save(query(f"/portfolio/{name}", account_id=account))
        for period in PERIODS:
            save(query("/portfolio/performance/report", account_id=account, period=period))
        positions = save(query("/portfolio/positions", account_id=account))
        trades = json.loads((folder / file_name(query("/portfolio/trades", account_id=account))).read_text("utf-8"))
        symbols = {row["symbol"] for row in positions} | {row["symbol"] for row in trades["closed_trades"]} | set(watched)
        for symbol in sorted(symbols):
            save(query("/portfolio/security", symbol=symbol, account_id=account))
        for row in positions:
            if row["con_id"]:
                save(query("/portfolio/security", symbol=row["symbol"], account_id=account, con_id=row["con_id"]))
    for question in json.loads((WEB / "lib" / "suggestions.json").read_text(encoding="utf-8")):
        for text in (question, chinese(question)):
            save("/ai/chat?account_id=all", "POST", query("/ai/chat", q=text), json={"message": text})
    report = client.get("/portfolio/report.html?account_id=all")
    (folder / "portfolio-report.html").write_text(report.text, encoding="utf-8")
    return len(list(folder.iterdir()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=ROOT / "_site")
    parser.add_argument("--base-path", default="", help="path the site is served under, such as /ibkr-portfolio-analyzer")
    args = parser.parse_args()
    output: Path = args.output.resolve()
    if output.exists():
        raise SystemExit(f"{output} already exists. Choose another folder or delete it first.")

    environment = {
        **os.environ,
        "NEXT_PUBLIC_STATIC_DEMO": "1",
        "NEXT_PUBLIC_BASE_PATH": args.base_path.rstrip("/"),
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    npm = shutil.which("npm") or "npm"
    subprocess.run([npm, "run", "web:build"], cwd=PROJECT, env=environment, check=True)
    shutil.move(WEB / "out", output)
    (output / ".nojekyll").touch()
    print(f"{record(output / 'demo-api')} recorded answers in {output}")


if __name__ == "__main__":
    main()
