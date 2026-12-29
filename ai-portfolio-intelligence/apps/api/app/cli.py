"""Command line entry point: ``portfolio-analyzer`` (or ``python -m app``)."""

from __future__ import annotations

import argparse
import atexit
import os
import shutil
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path
from secrets import token_urlsafe

DEFAULT_PORT = 8321


def configure_environment(*, demo: bool, data_dir: str | None = None, port: int = DEFAULT_PORT, token: str = "") -> Path:
    """Set the environment the application reads at import time. Call before importing it."""
    if demo:
        folder = Path(tempfile.mkdtemp(prefix="portfolio-analyzer-demo-"))
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
    else:
        from app.core.local_runtime import application_support_dir

        chosen = data_dir or os.environ.get("PORTFOLIO_DATA_DIR")
        folder = Path(chosen).expanduser() if chosen else application_support_dir()
    folder.mkdir(parents=True, exist_ok=True)
    os.environ.update(
        {
            "DEPLOYMENT_MODE": "desktop_local",
            "ENVIRONMENT": "desktop",
            "PORTFOLIO_DATA_DIR": str(folder),
            "PERSISTENCE_BACKEND": "sqlite",
            "DATABASE_URL": f"sqlite+pysqlite:///{folder / 'portfolio.db'}",
            "LOCAL_API_HOST": "127.0.0.1",
            "LOCAL_API_PORT": str(port),
            "LOCAL_SESSION_TOKEN": token or token_urlsafe(32),
        }
    )
    if demo:
        os.environ["BROKER_MODE"] = "mock_ibkr_readonly"
        os.environ["SCHEDULER_RUN_IN_API"] = "false"
    return folder


def _free_port(preferred: int, host: str) -> int:
    import socket

    for candidate in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if os.name != "nt":
                # As the server does: a port that was in use a moment ago is free again. (On
                # Windows the same option would share a port that is still in use.)
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, candidate))
            except OSError:
                continue
            return int(probe.getsockname()[1])
    raise SystemExit("No free port is available")


def _prepare_demo() -> None:
    """Build the fictional market while the browser is still opening."""
    from app.services.demo.accounts import ACCOUNTS, demo_history

    for account_id in ACCOUNTS:
        demo_history(account_id)


def serve(args: argparse.Namespace) -> int:
    token = os.environ.get("PORTFOLIO_ANALYZER_TOKEN") or token_urlsafe(32)
    if len(token) < 43:
        raise SystemExit("PORTFOLIO_ANALYZER_TOKEN must be at least 43 characters. Leave it unset to generate one.")
    in_container = os.environ.get("PORTFOLIO_IN_CONTAINER") == "1"
    bind = "0.0.0.0" if in_container else "127.0.0.1"
    port = args.port if in_container else _free_port(args.port, bind)
    folder = configure_environment(demo=args.demo, data_dir=args.data_dir, port=port, token=token)

    import uvicorn

    from app.standalone import StandaloneConfig, create_app, find_ui_dir

    ui_dir = find_ui_dir()
    if ui_dir is None:
        raise SystemExit("The web UI has not been built. Run `python start.py`, which builds it for you.")
    # Behind a published container port the browser may use another port number.
    public = os.environ.get("PORTFOLIO_PUBLIC_HOSTS", "")
    extra = tuple(name.strip().lower() for name in public.split(",") if name.strip())
    config = StandaloneConfig(port=port, token=token, demo=args.demo, ui_dir=ui_dir, extra_hosts=extra)
    app = create_app(config)

    shown = extra[0] if extra and in_container else f"127.0.0.1:{port}"
    url = f"http://{shown}/" if args.demo else f"http://{shown}/start?token={token}"
    print("\n  Portfolio Analyzer is running", "with fictional demo data." if args.demo else "on this computer only.")
    print(f"\n    {url}\n")
    if not args.demo:
        print(f"  Your data stays in {folder}")
    print("  Press Ctrl+C to stop.\n", flush=True)
    if args.demo:
        threading.Thread(target=_prepare_demo, daemon=True).start()
    if not args.no_browser and not in_container:
        threading.Timer(1.2, webbrowser.open, args=(url,)).start()
    # The token is in the start link, so request logging stays off.
    uvicorn.run(app, host=bind, port=port, log_level="warning", access_log=False)
    return 0


def report(args: argparse.Namespace) -> int:
    configure_environment(demo=True)
    from app.services.reports.html_report import write_report

    path = write_report(
        flex_files=[Path(name) for name in args.flex],
        output=Path(args.output),
        hide_amounts=args.hide_amounts,
        overwrite=args.force,
        benchmark=args.benchmark,
    )
    print(f"Report written to {path}")
    if args.open:
        webbrowser.open(path.resolve().as_uri())
    return 0


def mcp(args: argparse.Namespace) -> int:
    configure_environment(demo=args.demo, data_dir=args.data_dir)
    from app.mcp_server import run_stdio

    return run_stdio(hide_amounts=args.hide_amounts)


def restore(args: argparse.Namespace) -> int:
    configure_environment(demo=False, data_dir=args.data_dir)
    from app.core.desktop_bootstrap import bootstrap_desktop_persistence, restore_desktop_data

    source = Path(args.backup)
    if not source.is_file():
        raise SystemExit(f"File not found: {source}")
    passphrase = None
    if source.read_bytes()[:5] == b"PAEB1":
        import getpass

        passphrase = getpass.getpass("Passphrase: ")
    print("Close the app first: restoring replaces the data it is using.")
    if not args.yes and input("Replace the current data with this backup? [y/N] ").strip().lower() not in {"y", "yes"}:
        return 1
    try:
        safety = restore_desktop_data(source, passphrase=passphrase)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    bootstrap_desktop_persistence()
    print("Restored." + (f" The previous data was saved to {safety}" if safety else ""))
    return 0


def build_parser() -> argparse.ArgumentParser:
    from app.version import __version__

    parser = argparse.ArgumentParser(
        prog="portfolio-analyzer",
        description="Private, read-only analytics for Interactive Brokers portfolios.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.set_defaults(run=serve)
    _serve_options(parser)
    commands = parser.add_subparsers(title="commands", metavar="")

    server = commands.add_parser("serve", help="open the app in your browser (default)")
    _serve_options(server)
    server.set_defaults(run=serve)

    page = commands.add_parser("report", help="write a one-page HTML report from Flex files, fully offline")
    page.add_argument("flex", nargs="*", help="Activity Flex XML files; without one, the demo portfolio is used")
    page.add_argument("-o", "--output", default="portfolio-report.html")
    page.add_argument("--hide-amounts", action="store_true", help="show percentages only, so the page can be shared")
    page.add_argument("--benchmark", default="SPY")
    page.add_argument("--force", action="store_true", help="overwrite the output file")
    page.add_argument("--open", action="store_true", help="open the report in a browser")
    page.set_defaults(run=report)

    server = commands.add_parser("mcp", help="run the read-only MCP server for Claude, Cursor and other AI apps")
    server.add_argument("--demo", action="store_true", help="serve the fictional demo portfolio")
    server.add_argument("--data-dir", help="data folder (default: the same one the app uses)")
    server.add_argument("--hide-amounts", action="store_true", help="give the AI percentages, never money amounts")
    server.set_defaults(run=mcp)

    back = commands.add_parser("restore", help="replace your data with a backup made in Settings")
    back.add_argument("backup", help="a .zip or .zip.paeb1 file")
    back.add_argument("--data-dir", help="data folder (default: the same one the app uses)")
    back.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    back.set_defaults(run=restore)
    return parser


def _serve_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--demo", action="store_true", help="use a fictional portfolio; nothing is saved")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port to use (default {DEFAULT_PORT})")
    parser.add_argument("--data-dir", help="where to keep your data (default: your OS application-data folder)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
