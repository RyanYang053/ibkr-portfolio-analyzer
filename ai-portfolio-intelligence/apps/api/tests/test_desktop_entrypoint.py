"""The desktop engine must live exactly as long as the window that started it."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path


def _entrypoint():
    path = Path(__file__).parents[1] / "scripts" / "desktop_entrypoint.py"
    spec = importlib.util.spec_from_file_location("desktop_entrypoint", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_running_and_finished_processes_are_told_apart():
    check = _entrypoint().parent_alive_check
    assert check(os.getpid())()
    child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    alive = check(child.pid)
    assert alive()
    child.communicate(b"")
    assert not alive()
