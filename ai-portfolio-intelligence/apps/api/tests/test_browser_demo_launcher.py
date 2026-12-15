"""Safety checks for scripts/run_browser_demo.py (demo-only browser launcher)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "run_browser_demo.py"


def _load():
    spec = importlib.util.spec_from_file_location("run_browser_demo", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_bootstrap_page_escapes_script_breakout():
    launcher = _load()
    page = launcher.bootstrap_page("http://127.0.0.1:1234", "tok</script><script>alert(1)").decode()
    assert "</script><script>alert(1)" not in page
    payload = page.split("JSON.stringify(", 1)[1].split("));", 1)[0].replace("<\\/", "</")
    assert json.loads(payload) == {"apiBaseUrl": "http://127.0.0.1:1234", "sessionToken": "tok</script><script>alert(1)"}


def test_launcher_refuses_real_broker_mode(monkeypatch):
    launcher = _load()
    monkeypatch.setenv("BROKER_MODE", "ibkr_readonly")
    monkeypatch.setattr(sys, "argv", ["run_browser_demo.py", "--no-browser"])
    with pytest.raises(SystemExit) as excinfo:
        launcher.main()
    assert "only runs with BROKER_MODE=mock_ibkr_readonly" in str(excinfo.value)
