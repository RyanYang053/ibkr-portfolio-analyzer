#!/usr/bin/env python3
"""Run the full Portfolio Analyzer UI in your browser with fictional demo data.

One command, no Rust toolchain, no IBKR account and no API keys:

    python ai-portfolio-intelligence/scripts/run_browser_demo.py

What it does:
  1. Builds the static web UI once (``apps/web/out``) if it is missing.
  2. Starts the FastAPI engine on 127.0.0.1 in demo mode (``BROKER_MODE=mock_ibkr_readonly``)
     with a throw-away data directory, so nothing touches your real portfolio files.
  3. Serves the UI on another 127.0.0.1 port and opens your browser.

Safety:
  * Demo mode only. The launcher refuses to run with any other broker mode.
  * Both servers bind to the loopback interface; nothing is reachable from your network.
  * The per-launch session token is handed to the first page load through a one-time
    bootstrap page (Host header checked), much like the Tauri shell injects it.
    Never use this launcher with real data.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from secrets import token_urlsafe

ROOT = Path(__file__).resolve().parents[1]
API_ROOT = ROOT / "apps" / "api"
WEB_ROOT = ROOT / "apps" / "web"
WEB_OUT = WEB_ROOT / "out"
DEMO_BROKER_MODE = "mock_ibkr_readonly"
BOOTSTRAP_PATH = "/__demo_bootstrap__"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_healthy(url: str, proc: subprocess.Popen, timeout: float = 90.0) -> None:
    started = time.time()
    while time.time() - started < timeout:
        if proc.poll() is not None:
            raise SystemExit(f"API exited early with code {proc.returncode}; see the log above.")
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise SystemExit(f"API did not become healthy at {url} within {timeout:.0f}s")


def build_static_ui(force: bool) -> None:
    if WEB_OUT.joinpath("index.html").exists() and not force:
        return
    npm = shutil.which("npm")
    if npm is None:
        raise SystemExit("npm was not found. Install Node.js 20+ (https://nodejs.org) and retry.")
    if not (ROOT / "node_modules").exists():
        print("Installing web dependencies (npm ci)…", flush=True)
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=ROOT, check=True)
    print("Building the static web UI (first run only, ~1-2 minutes)…", flush=True)
    env = os.environ.copy()
    env["NEXT_PUBLIC_DEPLOYMENT_MODE"] = "desktop_local"
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    subprocess.run([npm, "run", "web:build"], cwd=ROOT, env=env, check=True)
    if not WEB_OUT.joinpath("index.html").exists():
        raise SystemExit(f"Static build finished but {WEB_OUT / 'index.html'} is missing.")


def bootstrap_page(api_base: str, token: str) -> bytes:
    runtime = json.dumps({"apiBaseUrl": api_base, "sessionToken": token})
    # json.dumps output is safe inside a <script> block once "</" is escaped.
    runtime = runtime.replace("</", "<\\/")
    html = (
        "<!doctype html><html><head><meta charset='utf-8'><title>Starting demo…</title></head>"
        "<body style='font-family:system-ui;background:#0b1423;color:#e6edf7'>"
        "<p>Starting the Portfolio Analyzer demo…</p><script>"
        f"sessionStorage.setItem('__DESKTOP_RUNTIME__', JSON.stringify({runtime}));"
        "location.replace('/');"
        "</script></body></html>"
    )
    return html.encode("utf-8")


class DemoUIHandler(http.server.SimpleHTTPRequestHandler):
    bootstrap: bytes = b""
    expected_host: str = ""
    bootstrap_served = threading.Event()

    def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
        # Reject other Host headers (blocks DNS-rebinding pages from reading the UI server).
        if self.headers.get("Host", "") != self.expected_host:
            self.send_error(403, "Unexpected Host header")
            return
        if self.path.split("?", 1)[0] == BOOTSTRAP_PATH:
            # The session token is handed out once, to the first page load only.
            if self.bootstrap_served.is_set():
                self.send_error(410, "Demo session already started; restart the launcher for a new one")
                return
            self.bootstrap_served.set()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(self.bootstrap)))
            self.end_headers()
            self.wfile.write(self.bootstrap)
            return
        super().do_GET()

    def list_directory(self, path):  # type: ignore[override]
        self.send_error(404, "Not found")
        return None

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - stdlib signature
        return


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rebuild", action="store_true", help="rebuild the static UI even if apps/web/out exists")
    parser.add_argument("--no-browser", action="store_true", help="print the URL instead of opening a browser")
    parser.add_argument("--ui-port", type=int, default=0, help="UI port on 127.0.0.1 (default: random free port)")
    args = parser.parse_args()

    requested_mode = os.environ.get("BROKER_MODE", DEMO_BROKER_MODE)
    if requested_mode != DEMO_BROKER_MODE:
        raise SystemExit(
            f"run_browser_demo.py only runs with BROKER_MODE={DEMO_BROKER_MODE} (got {requested_mode!r}). "
            "Use the desktop app for real accounts."
        )

    build_static_ui(force=args.rebuild)

    host = "127.0.0.1"
    api_port = free_port()
    ui_port = args.ui_port or free_port()
    token = token_urlsafe(32)
    api_base = f"http://{host}:{api_port}"
    ui_origin = f"http://{host}:{ui_port}"
    data_dir = Path(tempfile.mkdtemp(prefix="portfolio-analyzer-demo-"))

    env = os.environ.copy()
    env.update(
        {
            "DEPLOYMENT_MODE": "desktop_local",
            "ENVIRONMENT": "desktop",
            "PERSISTENCE_BACKEND": "json",
            "PORTFOLIO_DATA_DIR": str(data_dir),
            "LOCAL_API_HOST": host,
            "LOCAL_API_PORT": str(api_port),
            "LOCAL_SESSION_TOKEN": token,
            "DISABLE_AUTH_ENFORCEMENT": "true",
            "API_BIND_HOST": host,
            "BROKER_MODE": DEMO_BROKER_MODE,
            "SCHEDULER_RUN_IN_API": "false",
            "CORS_ORIGINS": json.dumps([ui_origin]),
            "PYTHONPATH": str(API_ROOT),
        }
    )
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(api_port), "--log-level", "warning"],
        cwd=API_ROOT,
        env=env,
    )

    handler = functools.partial(DemoUIHandler, directory=str(WEB_OUT))
    DemoUIHandler.bootstrap = bootstrap_page(api_base, token)
    DemoUIHandler.expected_host = f"{host}:{ui_port}"
    ui_server = http.server.ThreadingHTTPServer((host, ui_port), handler)
    ui_thread = threading.Thread(target=ui_server.serve_forever, daemon=True)

    def _stop(*_: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)
    try:
        wait_healthy(f"{api_base}/health", api)
        ui_thread.start()
        url = f"{ui_origin}{BOOTSTRAP_PATH}"
        print("\nPortfolio Analyzer demo is running (fictional data, read-only, loopback only).")
        print(f"  Open: {url}")
        print("  Press Ctrl+C to stop.\n", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        while api.poll() is None:
            time.sleep(0.5)
        print(f"API exited with code {api.returncode}")
        return 1
    except KeyboardInterrupt:
        print("\nStopping demo…")
        return 0
    finally:
        ui_server.shutdown() if ui_thread.is_alive() else None
        ui_server.server_close()
        if api.poll() is None:
            api.terminate()
            try:
                api.wait(timeout=5)
            except subprocess.TimeoutExpired:
                api.kill()
        shutil.rmtree(data_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
