#!/usr/bin/env python3
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "openapi.json"
REQUIRED_PATHS = {
    "/portfolio/summary",
    "/portfolio/positions",
    "/portfolio/pnl-history",
    "/stocks/{symbol}/score",
    "/recommendations",
    "/health",
    "/version",
}


def main() -> int:
    committed = SCHEMA_PATH.read_text(encoding="utf-8")
    subprocess.check_call([sys.executable, str(ROOT / "scripts" / "export_openapi.py")], cwd=ROOT)
    current = SCHEMA_PATH.read_text(encoding="utf-8")
    if current != committed:
        print("openapi.json was out of date and has been regenerated. Commit the new file.")
        return 1
    schema = json.loads(current)
    paths = set(schema.get("paths", {}))
    missing = sorted(REQUIRED_PATHS - paths)
    if missing:
        print(f"OpenAPI schema missing required paths: {missing}")
        return 1
    components = schema.get("components", {}).get("schemas", {})
    position_names = [name for name in components if name == "Position"]
    if "Position" not in components:
        print("OpenAPI schema missing Position component")
        return 1
    print("OpenAPI schema contract check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
