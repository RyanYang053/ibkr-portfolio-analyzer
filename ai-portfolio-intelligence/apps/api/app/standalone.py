"""One local server for the web UI and the API.

The desktop shell runs the API as a sidecar and serves the UI itself. Everywhere else
(``portfolio-analyzer`` on the command line, Docker) this module serves both from one
port: the static UI at ``/`` and the API at ``/api``.

Access works like Jupyter's. A random token is printed as part of the start link; opening
that link sets an HttpOnly, SameSite=Strict cookie that authorises the browser. Requests
from other sites are refused by Host and Origin checks. In demo mode the data is
fictional, so no token is asked for, and importing or connecting real data is disabled.
"""

from __future__ import annotations

import html
import json
import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path
from secrets import compare_digest
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Receive, Scope, Send

COOKIE = "portfolio_analyzer_session"
API_PREFIX = "/api"
LOCAL_NAMES = ("127.0.0.1", "localhost", "[::1]")
# Paths that would bring real data into a demo server.
DEMO_BLOCKED = ("/broker/configure-readonly", "/broker/flex", "/desktop/secrets", "/ai/configure", "/ai/test")


@dataclass(frozen=True)
class StandaloneConfig:
    port: int
    token: str
    demo: bool
    ui_dir: Path
    extra_hosts: tuple[str, ...] = ()

    @property
    def allowed_hosts(self) -> frozenset[str]:
        names = {f"{name}:{self.port}" for name in LOCAL_NAMES} | set(self.extra_hosts)
        return frozenset(names | {name.rsplit(":", 1)[0] for name in names if name.endswith(":80")})


def find_ui_dir() -> Path | None:
    """The built UI: packaged beside the code, or the web app's export folder in a checkout."""
    configured = os.environ.get("PORTFOLIO_UI_DIR")
    package = Path(__file__).resolve().parent
    candidates = [Path(configured)] if configured else []
    candidates += [package / "web_dist", package.parents[1] / "web" / "out"]
    return next((path for path in candidates if (path / "index.html").exists()), None)


class LocalAccessMiddleware:
    """Host, Origin and session checks for every request."""

    def __init__(self, app: ASGIApp, config: StandaloneConfig) -> None:
        self.app = app
        self.config = config

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        response = self._check(request)
        if response is not None:
            await response(scope, receive, send)
            return
        if scope["path"].startswith(API_PREFIX + "/"):
            # The API's own gate expects the session header; the cookie has just been
            # verified, so the token never has to reach page scripts.
            headers = [item for item in scope["headers"] if item[0] != b"x-local-session"]
            headers.append((b"x-local-session", self.config.token.encode()))
            scope = {**scope, "headers": headers, "client": ("127.0.0.1", 0)}
        await self.app(scope, receive, send)

    def _check(self, request: Request) -> Response | None:
        # A rebinding attack reaches this port under a foreign host name.
        if request.headers.get("host", "").lower() not in self.config.allowed_hosts:
            return JSONResponse({"detail": "Unexpected Host header"}, status_code=403)
        origin = request.headers.get("origin")
        # Besides this server itself, only names the user configured, such as the UI's development server.
        trusted = {request.headers["host"].lower(), *self.config.extra_hosts}
        if origin and urlsplit(origin).netloc.lower() not in trusted:
            return JSONResponse({"detail": "Cross-origin requests are not allowed"}, status_code=403)
        path = request.url.path
        if self.config.demo:
            blocked = path.removeprefix(API_PREFIX).startswith(DEMO_BLOCKED)
            if path.startswith(API_PREFIX) and blocked and request.method != "GET":
                return JSONResponse(
                    {"detail": "This is the demo with fictional data. Start the app without --demo to use your own."},
                    status_code=403,
                )
            return None
        if path in {"/start", f"{API_PREFIX}/health"} or path.startswith("/_next/"):
            return None
        supplied = request.cookies.get(COOKIE) or request.headers.get("x-local-session") or ""
        if compare_digest(supplied.encode(), self.config.token.encode()):
            return None
        if path.startswith(API_PREFIX):
            return JSONResponse({"detail": "Open the link shown in the terminal first"}, status_code=401)
        return HTMLResponse(_LOCKED_PAGE, status_code=401)


_LOCKED_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Portfolio Analyzer</title>
<style>body{font:16px/1.6 system-ui;max-width:32rem;margin:18vh auto;padding:0 1.5rem;color:#1a2421;background:#f7f9f8}
code{background:#e6ecea;padding:.15em .4em;border-radius:4px}
@media(prefers-color-scheme:dark){body{color:#e5ebe9;background:#0d1211}code{background:#1d2725}}</style>
<h1>Open the start link</h1><p>Your portfolio is protected by a link that changes on every start. Copy the full address
from the terminal where you started Portfolio Analyzer. It ends in <code>/start?token=…</code></p></html>"""


def _start(config: StandaloneConfig):
    async def handler(request: Request) -> Response:
        supplied = request.query_params.get("token", "")
        if not config.demo and not compare_digest(supplied.encode(), config.token.encode()):
            return HTMLResponse(_LOCKED_PAGE, status_code=401)
        # Redirect so the token leaves the address bar and the browser history entry.
        response = RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store"})
        response.set_cookie(COOKIE, config.token, httponly=True, samesite="strict", max_age=30 * 24 * 3600)
        return response

    return handler


class StaticUI:
    """Serve the exported pages with the runtime settings the UI expects."""

    def __init__(self, config: StandaloneConfig) -> None:
        self.root = config.ui_dir.resolve()
        runtime = {"apiBaseUrl": API_PREFIX, "sessionToken": "cookie", "mode": "demo" if config.demo else "standalone"}
        script = json.dumps(runtime).replace("<", "\\u003c")
        self.runtime_tag = f"<script>window.__DESKTOP_RUNTIME__={script}</script>"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = self.respond(Request(scope))
        await response(scope, receive, send)

    def respond(self, request: Request) -> Response:
        if request.method not in {"GET", "HEAD"}:
            return JSONResponse({"detail": "Not found"}, status_code=404)
        relative = request.url.path.lstrip("/")
        target = (self.root / relative).resolve()
        if target != self.root and self.root not in target.parents:
            return JSONResponse({"detail": "Not found"}, status_code=404)
        if target.is_dir():
            if relative and not relative.endswith("/"):
                query = f"?{request.url.query}" if request.url.query else ""
                return RedirectResponse(f"/{relative}/{query}", status_code=308)
            target = target / "index.html"
        status = 200
        if not target.is_file():
            target, status = self.root / "404.html", 404
            if not target.is_file():
                return HTMLResponse(f"<p>Not found: {html.escape(request.url.path)}</p>", status_code=404)
        if target.suffix == ".html":
            page = target.read_text(encoding="utf-8").replace("<head>", "<head>" + self.runtime_tag, 1)
            return HTMLResponse(page, status_code=status, headers={"Cache-Control": "no-store", **_PAGE_HEADERS})
        media_type = mimetypes.guess_type(target.name)[0]
        cached = "public, max-age=31536000, immutable" if "/_next/static/" in f"/{relative}" else "no-cache"
        return FileResponse(target, media_type=media_type, headers={"Cache-Control": cached})


_PAGE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # Next.js bootstraps with inline scripts. Nothing may be loaded from another origin.
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
}


def create_app(config: StandaloneConfig) -> ASGIApp:
    from app.main import app as api
    from app.main import lifespan as api_lifespan

    async def redirect_docs(_request: Request) -> Response:
        return RedirectResponse(f"{API_PREFIX}/docs")

    server = Starlette(
        routes=[
            Route("/start", _start(config)),
            Route("/docs", redirect_docs),
            Mount(API_PREFIX, app=api),
            Mount("/", app=StaticUI(config)),
        ],
        lifespan=lambda _app: api_lifespan(api),
    )
    return LocalAccessMiddleware(server, config)
