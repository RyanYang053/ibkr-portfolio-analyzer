import zipfile
from pathlib import Path

import pytest

from app.core.config import settings
from app.core.deployment_mode import DeploymentMode
from app.core.desktop_bootstrap import (
    backup_desktop_data,
    export_desktop_archive,
    portfolio_data_root,
    restore_desktop_data,
)


def test_portfolio_data_root_honors_env(tmp_path, monkeypatch):
    monkeypatch.setenv("PORTFOLIO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "deployment_mode", DeploymentMode.DESKTOP_LOCAL)
    root = portfolio_data_root()
    assert root == tmp_path
    assert (root / "exports").is_dir()
    assert (root / "backups").is_dir()


def test_backup_and_export_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("PORTFOLIO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "deployment_mode", DeploymentMode.DESKTOP_LOCAL)
    state = portfolio_data_root() / "state" / "demo"
    state.mkdir(parents=True)
    (state / "sample.json").write_text('{"ok": true}', encoding="utf-8")

    backup = backup_desktop_data(reason="test")
    assert backup is not None
    assert backup.exists()

    export_path = export_desktop_archive()
    assert export_path.exists()
    assert export_path.parent == Path(tmp_path) / "exports"


@pytest.fixture
def data_root(tmp_path, monkeypatch):
    monkeypatch.setenv("PORTFOLIO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "deployment_mode", DeploymentMode.DESKTOP_LOCAL)
    (portfolio_data_root() / "state" / "a.json").write_text("old", encoding="utf-8")
    return tmp_path


def test_encrypted_backup_leaves_no_readable_copy_and_can_be_restored(data_root):
    backup = backup_desktop_data(reason="manual", passphrase="correct horse")
    assert backup is not None and backup.read_bytes().startswith(b"PAEB1")
    assert [path.name for path in (data_root / "backups").iterdir()] == [backup.name]

    (data_root / "state" / "a.json").write_text("new", encoding="utf-8")
    (data_root / "state" / "b.json").write_text("added later", encoding="utf-8")
    for passphrase in (None, "wrong"):
        with pytest.raises(ValueError, match="passphrase"):
            restore_desktop_data(backup, passphrase=passphrase)
    assert (data_root / "state" / "a.json").read_text(encoding="utf-8") == "new"

    restore_desktop_data(backup, passphrase="correct horse")
    assert (data_root / "state" / "a.json").read_text(encoding="utf-8") == "old"
    assert not (data_root / "state" / "b.json").exists()


def test_restore_refuses_files_that_are_not_backups(data_root, tmp_path):
    plain = tmp_path / "x.zip"
    plain.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="not a Portfolio Analyzer backup"):
        restore_desktop_data(plain)
    with zipfile.ZipFile(plain, "w") as archive:
        archive.writestr("backup-meta.json", "{}")
        archive.writestr("state/../../escaped.json", "x")
    with pytest.raises(ValueError, match="unsafe path"):
        restore_desktop_data(plain)
    assert (data_root / "state" / "a.json").exists()


@pytest.mark.parametrize("name", ["../../outside", "..\\..\\outside", "/etc/outside", "C:\\outside", "a\x00b"])
def test_values_from_outside_cannot_leave_the_data_folder(data_root, name):
    from app.services.portfolio import ledger_coverage, pnl_tracker, transaction_store

    backup = backup_desktop_data(reason=name)
    assert backup is not None and backup.parent == data_root / "backups"
    for module, path in (
        (transaction_store, transaction_store._transactions_path(name)),
        (ledger_coverage, ledger_coverage._coverage_path(name)),
        (pnl_tracker, pnl_tracker._history_path(name)),
    ):
        assert Path(path).parent == Path(module.DATA_DIR) and "\\" not in Path(path).name


def test_ordinary_account_ids_keep_their_file_names():
    from app.core.paths import file_name_part

    assert [file_name_part(name) for name in ("U1234567", "MOCK-001", "all")] == ["U1234567", "MOCK-001", "all"]
