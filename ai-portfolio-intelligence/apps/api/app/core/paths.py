"""Where the app keeps files it creates."""

from __future__ import annotations

import os
import re
from pathlib import Path


def writable_data_dir() -> str:
    """Directory for generated JSON files.

    The launcher, the desktop shell and Docker set ``PORTFOLIO_DATA_DIR``. Only a bare
    development checkout falls back to a (git-ignored) folder beside the package, so
    installed code never writes into its own source tree.
    """
    configured = os.environ.get("PORTFOLIO_DATA_DIR")
    base = Path(configured) / "files" if configured else Path(__file__).resolve().parents[2] / "data" / "files"
    return str(base)


def file_name_part(value: str) -> str:
    """Make a value from outside safe inside a file name.

    Account ids come from imported files. Without this, one that contains a path separator
    could point outside the data folder.
    """
    return re.sub(r"[^A-Za-z0-9_-]", "_", value)[:80] or "_"
