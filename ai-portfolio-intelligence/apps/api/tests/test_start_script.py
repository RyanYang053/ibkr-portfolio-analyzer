"""The launcher repeats a setup step only when its inputs changed."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def start(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("start", ROOT / "start.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    web = tmp_path / "web"
    (web / "app").mkdir(parents=True)
    (web / "app" / "page.tsx").write_text("one")
    (web / "package.json").write_text("{}")
    (tmp_path / "package-lock.json").write_text("{}")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / ".package-lock.json").write_text("{}")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "PROJECT", tmp_path)
    monkeypatch.setattr(module, "WEB", web)
    return module


def test_ui_is_rebuilt_only_after_a_change(start, monkeypatch):
    builds = []

    def run(command, **kwargs):
        if command[-1] == "--version":
            return type("Done", (), {"stdout": "v22.1.0", "returncode": 0})()
        builds.append(command)
        (start.WEB / "out").mkdir(exist_ok=True)
        return type("Done", (), {"stdout": "", "stderr": "", "returncode": 0})()

    monkeypatch.setattr(start.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(start.subprocess, "run", run)
    start.ensure_ui()
    start.ensure_ui()
    assert len(builds) == 1
    (start.WEB / "app" / "page.tsx").write_text("two")
    start.ensure_ui()
    assert len(builds) == 2


def test_missing_node_is_explained(start, monkeypatch):
    monkeypatch.setattr(start.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="nodejs.org"):
        start.ensure_ui()
