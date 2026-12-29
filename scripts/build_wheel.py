#!/usr/bin/env python3
"""Build an installable package that contains the web UI.

    python scripts/build_wheel.py --output dist

Needs Node.js for the UI and the ``build`` package. The result runs anywhere with
``uvx --from <file>.whl portfolio-analyzer --demo`` or ``pipx install <file>.whl``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "ai-portfolio-intelligence"
API = PROJECT / "apps" / "api"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--skip-ui-build", action="store_true", help="use the UI that is already in apps/web/out")
    args = parser.parse_args()
    bundled = API / "app" / "web_dist"
    if not args.skip_ui_build:
        environment = {**os.environ, "NEXT_TELEMETRY_DISABLED": "1"}
        subprocess.run([shutil.which("npm") or "npm", "run", "web:build"], cwd=PROJECT, env=environment, check=True)
    shutil.rmtree(bundled, ignore_errors=True)
    shutil.copytree(PROJECT / "apps" / "web" / "out", bundled)
    try:
        subprocess.run([sys.executable, "-m", "build", "--wheel", "--outdir", args.output.resolve(), API], check=True)
    finally:
        for leftover in (bundled, API / "build", API / "ibkr_portfolio_analyzer.egg-info"):
            shutil.rmtree(leftover, ignore_errors=True)


if __name__ == "__main__":
    main()
