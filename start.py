#!/usr/bin/env python3
"""Set up and start Portfolio Analyzer. This is the only command you need:

    python start.py --demo     try it with a fictional portfolio
    python start.py            use your own portfolio

The first run creates a private virtual environment in .venv, installs the Python
packages and builds the web UI (Node.js 20 or newer). Later runs start in seconds.
Every other argument is passed to the app; ``python start.py --help`` lists them.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT / "ai-portfolio-intelligence"
API = PROJECT / "apps" / "api"
WEB = PROJECT / "apps" / "web"
VENV = ROOT / ".venv"
MINIMUM_PYTHON = (3, 12)
MINIMUM_NODE = 20


def say(message: str) -> None:
    # Not to standard output: in ``mcp`` mode that carries the protocol.
    print(f"  {message}", file=sys.stderr, flush=True)


def digest(paths: list[Path]) -> str:
    """Fingerprint of files, used to notice when a step has to be repeated."""
    value = hashlib.sha256()
    for path in sorted(paths):
        value.update(path.relative_to(ROOT).as_posix().encode())
        value.update(path.read_bytes())
    return value.hexdigest()


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_python_packages() -> None:
    requirements = API / "requirements.txt"
    stamp = VENV / "requirements.sha256"
    wanted = digest([requirements])
    if venv_python().exists() and stamp.exists() and stamp.read_text() == wanted:
        return
    if not venv_python().exists():
        say("Creating a virtual environment in .venv ...")
        venv.create(VENV, with_pip=True)
    say("Installing Python packages (about a minute the first time) ...")
    pip = [venv_python(), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", requirements]
    subprocess.run(pip, check=True, stdout=sys.stderr)
    stamp.write_text(wanted)


def node_major(node: str) -> int:
    text = subprocess.run([node, "--version"], capture_output=True, text=True, check=False).stdout.strip()
    try:
        return int(text.lstrip("v").split(".")[0])
    except ValueError:
        return 0


def ui_sources() -> list[Path]:
    folders = [WEB / name for name in ("app", "components", "lib", "public")]
    files = [path for folder in folders for path in folder.rglob("*") if path.is_file()]
    files += [path for path in WEB.iterdir() if path.is_file() and path.suffix != ".tsbuildinfo"]
    return [*files, PROJECT / "package-lock.json"]


def ensure_ui() -> None:
    output = WEB / "out"
    stamp = output / ".source.sha256"
    wanted = digest(ui_sources())
    if stamp.exists() and stamp.read_text() == wanted:
        return
    npm, node = shutil.which("npm"), shutil.which("node")
    if npm is None or node is None or node_major(node) < MINIMUM_NODE:
        raise SystemExit(
            f"  Node.js {MINIMUM_NODE} or newer is needed once, to build the web UI: https://nodejs.org\n"
            "  Without Node.js you can still make an HTML report: python start.py report --help"
        )
    if not (PROJECT / "node_modules" / ".package-lock.json").exists():
        say("Installing web packages ...")
        subprocess.run([npm, "ci", "--no-audit", "--no-fund", "--loglevel=error"], cwd=PROJECT, check=True, stdout=sys.stderr)
    say("Building the web UI (about a minute, only when it changed) ...")
    environment = {**os.environ, "NEXT_PUBLIC_DEPLOYMENT_MODE": "desktop_local", "NEXT_TELEMETRY_DISABLED": "1"}
    built = subprocess.run([npm, "run", "web:build"], cwd=PROJECT, env=environment, capture_output=True, text=True)
    if built.returncode != 0:
        print(built.stdout[-4000:], built.stderr[-4000:], sep="\n", file=sys.stderr)
        raise SystemExit("  The web UI could not be built. The output above says why.")
    stamp.write_text(wanted)


def main() -> int:
    if sys.version_info < MINIMUM_PYTHON:
        needed = ".".join(map(str, MINIMUM_PYTHON))
        raise SystemExit(f"  Python {needed} or newer is needed (this is {sys.version.split()[0]}).")
    arguments = sys.argv[1:]
    ensure_python_packages()
    if not any(name in arguments for name in ("report", "mcp", "restore", "--help", "-h", "--version")):
        ensure_ui()
    environment = {**os.environ, "PYTHONPATH": str(API)}
    command = [str(venv_python()), "-m", "app", *arguments]
    if os.name == "nt":
        return subprocess.run(command, env=environment).returncode
    # Replace this process so Ctrl+C and signals reach the app directly.
    os.execve(command[0], command, environment)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"  A setup step failed (exit code {exc.returncode}). See the message above.") from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
