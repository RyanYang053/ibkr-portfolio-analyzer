"""Desktop local data directory, backup, and bootstrap."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import is_desktop_local, settings
from app.core.local_runtime import application_support_dir
from app.core.paths import file_name_part
from app.version import __version__

MAX_BACKUPS = 10


def portfolio_data_root() -> Path:
    override = os.getenv("PORTFOLIO_DATA_DIR")
    if override:
        root = Path(override)
    elif is_desktop_local():
        root = application_support_dir()
    else:
        # Development fallback next to the api package.
        root = Path(__file__).resolve().parents[2] / "data"
    for sub in ("state", "imports", "exports", "backups", "logs"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def state_data_dir() -> Path:
    return portfolio_data_root() / "state"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _checkpoint_sqlite_wal() -> None:
    """Flush the WAL into portfolio.db so a file-copy backup/export is complete."""
    if settings.persistence_backend != "sqlite":
        return
    try:
        from sqlalchemy import text

        from app.db.session import engine

        with engine.connect() as conn:
            conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
            conn.commit()
    except Exception:  # noqa: BLE001 — backup/export must not crash on checkpoint
        pass


def prune_old_backups(root: Path) -> None:
    backups = sorted(
        (root / "backups").glob("portfolio-backup-*.zip*"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for stale in backups[MAX_BACKUPS:]:
        stale.unlink(missing_ok=True)


def backup_desktop_data(
    *,
    reason: str = "startup",
    passphrase: str | None = None,
) -> Path | None:
    """Zip local desktop data before schema/bootstrap changes.

    With a passphrase the result is one encrypted file; the readable zip is removed again.
    """
    if not is_desktop_local():
        return None

    root = portfolio_data_root()
    _checkpoint_sqlite_wal()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = root / "backups" / f"portfolio-backup-{file_name_part(reason)}-{stamp}.zip"
    with zipfile.ZipFile(backup_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        state_dir = root / "state"
        if state_dir.exists():
            for path in state_dir.rglob("*"):
                if path.is_file():
                    archive.write(path, arcname=str(path.relative_to(root)))
        db_path = root / "portfolio.db"
        if db_path.exists():
            archive.write(db_path, arcname="portfolio.db")
        meta = {
            "reason": reason,
            "created_at": stamp,
            "deployment_mode": str(settings.deployment_mode),
            "app_version": __version__,
            "persistence_backend": settings.persistence_backend,
        }
        archive.writestr("backup-meta.json", json.dumps(meta, indent=2, sort_keys=True))
    if passphrase:
        from app.services.backup.encrypted_backup import write_encrypted_backup

        encrypted = backup_path.with_suffix(".zip.paeb1")
        try:
            write_encrypted_backup(backup_path, encrypted, passphrase)
        finally:
            backup_path.unlink(missing_ok=True)
        backup_path = encrypted
    prune_old_backups(root)
    return backup_path


def restore_desktop_data(backup: Path, *, passphrase: str | None = None) -> Path | None:
    """Replace the local data with a backup. Returns the safety copy of what was there before.

    The app must not be running: an open database would be overwritten under it.
    """
    from app.db.session import engine

    blob = backup.read_bytes()
    if blob.startswith(b"PAEB1"):
        from cryptography.exceptions import InvalidTag

        from app.services.backup.encrypted_backup import decrypt_backup_bytes

        if not passphrase:
            raise ValueError("This backup is encrypted. Its passphrase is needed.")
        try:
            blob = decrypt_backup_bytes(blob, passphrase)
        except InvalidTag as exc:
            raise ValueError("The passphrase is wrong, or the file is damaged.") from exc
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as exc:
        raise ValueError("This is not a Portfolio Analyzer backup.") from exc
    with archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
        if "backup-meta.json" not in names:
            raise ValueError("This is not a Portfolio Analyzer backup.")
        root = portfolio_data_root().resolve()
        wanted = [name for name in names if name == "portfolio.db" or name.startswith("state/")]
        for name in wanted:
            if root not in (root / name).resolve().parents:
                raise ValueError("The backup contains an unsafe path.")
        if archive.testzip() is not None:
            raise ValueError("The backup is damaged.")
        safety = backup_desktop_data(reason="before-restore") if (root / "portfolio.db").exists() else None
        engine.dispose()
        for leftover in ("portfolio.db-wal", "portfolio.db-shm"):
            (root / leftover).unlink(missing_ok=True)
        shutil.rmtree(root / "state", ignore_errors=True)
        for name in wanted:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
    return safety


def export_desktop_archive() -> Path:
    """Create a user-facing export zip under exports/."""
    root = portfolio_data_root()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    export_path = root / "exports" / f"portfolio-export-{stamp}.zip"
    files: list[dict[str, object]] = []
    manifest: dict[str, object] = {
        "schema_version": 1,
        "application_version": __version__,
        "commit_sha": os.getenv("GIT_SHA", "unknown"),
        "created_at": stamp,
        "deployment_mode": "desktop_local",
        "files": files,
    }
    # Under SQLite, portfolio.db is the canonical store — checkpoint WAL and include
    # it in the export, otherwise the export omits the actual data (backup integrity).
    export_targets: list[Path] = []
    if settings.persistence_backend == "sqlite":
        _checkpoint_sqlite_wal()
        db_path = root / "portfolio.db"
        if db_path.exists():
            export_targets.append(db_path)
    with zipfile.ZipFile(export_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for db_file in export_targets:
            archive.write(db_file, arcname=db_file.name)
            files.append(
                {
                    "path": db_file.name,
                    "sha256": sha256_file(db_file),
                    "size_bytes": db_file.stat().st_size,
                }
            )
        for folder in ("state", "imports"):
            base = root / folder
            if not base.exists():
                continue
            for path in base.rglob("*"):
                if not path.is_file():
                    continue
                archive_name = str(path.relative_to(root))
                archive.write(path, arcname=archive_name)
                files.append(
                    {
                        "path": archive_name,
                        "sha256": sha256_file(path),
                        "size_bytes": path.stat().st_size,
                    }
                )
        archive.writestr(
            "export-manifest.json",
            json.dumps(manifest, indent=2, sort_keys=True),
        )
        archive.writestr(
            "EXPORT_README.txt",
            "Portfolio Analyzer personal data export.\n"
            "Secrets (Flex tokens) are stored in the OS keychain and are not included.\n",
        )
    return export_path


def bootstrap_desktop_persistence() -> dict[str, object]:
    """Prepare local personal storage. Supports JSON and SQLite desktop backends."""
    root = portfolio_data_root()
    backup = backup_desktop_data(reason="bootstrap")
    from app.db.state_migration import migrate_legacy_state_layout

    migration = migrate_legacy_state_layout(root / "state")

    sqlite_url = ""
    legacy_import: dict[str, object] | None = None
    if settings.persistence_backend == "sqlite":
        from app.core.local_runtime import default_sqlite_url
        from app.db.legacy_json_import import import_legacy_json_into_state_store
        from app.db.state_store import ensure_sql_state_table

        # Prefer configured URL; otherwise use Application Support default.
        if str(settings.database_url or "").startswith("sqlite"):
            sqlite_url = str(settings.database_url)
        else:
            sqlite_url = default_sqlite_url()
            settings.database_url = sqlite_url
        ensure_sql_state_table()
        # P0.1: fail closed. Inspect the schema-init result and abort startup when
        # required canonical tables cannot be created — never boot on a broken schema.
        from app.db.sqlite_desktop_schema import ensure_decision_os_sqlite_tables

        schema_result = ensure_decision_os_sqlite_tables()
        if not schema_result.get("ok"):
            raise RuntimeError(
                "SQLite Decision OS schema initialization failed; refusing to start. "
                f"detail={schema_result.get('error', 'unknown error')}"
            )
        marker_path = root / "state" / "legacy_json_migrated.json"
        if not marker_path.exists() and (root / "state").exists():
            # One-time import of any plain JSON namespaces into SQLite state store.
            try:
                legacy_import = import_legacy_json_into_state_store(source_dir=root / "state")
                marker_path.write_text(
                    json.dumps(
                        {
                            "migrated_at": datetime.now(timezone.utc).isoformat(),
                            "via": "bootstrap_desktop_persistence",
                            "result": legacy_import,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            except Exception as exc:  # noqa: BLE001 — bootstrap must not crash desktop
                legacy_import = {"error": str(exc)}

    marker = root / "desktop-bootstrap.json"
    payload: dict[str, object] = {
        "bootstrapped_at": datetime.now(timezone.utc).isoformat(),
        "persistence_backend": settings.persistence_backend,
        "backup": str(backup) if backup else "",
        "data_root": str(root),
        "state_migration": migration,
        "sqlite_url": sqlite_url,
        "legacy_json_import": legacy_import or {},
    }
    marker.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload
