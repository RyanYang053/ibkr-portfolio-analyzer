from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import date, datetime
from threading import Lock
from typing import Optional

from app.core.config import settings
from app.core.paths import writable_data_dir
from app.schemas.domain import Transaction
from app.services.broker.base import BrokerAdapter
from app.services.portfolio.ledger_coverage import (
    TransactionLedgerCoverage,
    build_ledger_coverage,
    load_ledger_coverage,
    save_ledger_coverage,
)

DATA_DIR = writable_data_dir()
_FILE_LOCK = Lock()


def _transactions_path(account_id: str) -> str:
    safe_id = account_id.replace("/", "_").replace("..", "_")
    return os.path.join(DATA_DIR, f"transactions_{safe_id}.json")


def _atomic_write(path: str, payload: list[dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _FILE_LOCK:
        fd, temporary_path = tempfile.mkstemp(prefix="transactions_", suffix=".tmp", dir=os.path.dirname(path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, path)
        finally:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)


def _transaction_key(txn: Transaction) -> str:
    return txn.source_row_id or txn.transaction_id or hashlib.sha256(
        "|".join(
            [
                txn.account_id,
                txn.event_timestamp.isoformat(),
                txn.action,
                txn.symbol,
                str(txn.con_id or ""),
                str(txn.quantity),
                str(txn.price),
                str(txn.amount),
                txn.currency,
                txn.source,
                txn.source_batch_id or "",
            ]
        ).encode()
    ).hexdigest()


_STATE_NAMESPACE = "transaction_ledger"


def load_transactions(account_id: str) -> list[Transaction]:
    stored = _load_stored_transactions(account_id)
    if not stored and settings.broker_mode == "mock_ibkr_readonly":
        from app.services.demo.accounts import demo_transactions

        return demo_transactions(account_id)
    return stored


def _load_stored_transactions(account_id: str) -> list[Transaction]:
    if settings.persistence_backend == "postgres":
        from app.db.ledger_transaction_repo import read_transactions

        stored = read_transactions(account_id)
        if stored is not None:
            return [Transaction(**item) for item in stored]

    if settings.persistence_backend == "sqlite":
        # P0.2 / §16.1: transactions are canonical financial state — persist to SQLite
        # (via the state store), not a raw JSON file outside the backup scope.
        from app.db.state_store import get_state_store

        stored = get_state_store().read_json(_STATE_NAMESPACE, account_id, default=None)
        return [Transaction(**item) for item in (stored or [])]

    path = _transactions_path(account_id)
    if not os.path.exists(path):
        return []
    try:
        with _FILE_LOCK, open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Transaction ledger is unreadable: {path}") from exc
    if not isinstance(raw, list):
        raise RuntimeError(f"Transaction ledger must contain a JSON array: {path}")
    return [Transaction(**item) for item in raw]


def save_transactions(account_id: str, transactions: list[Transaction]) -> list[Transaction]:
    existing = {_transaction_key(item): item for item in load_transactions(account_id)}
    for txn in transactions:
        existing[_transaction_key(txn)] = txn
    merged = sorted(
        existing.values(),
        key=lambda item: (item.event_timestamp, item.source_row_id or "", item.transaction_id or ""),
    )

    if settings.persistence_backend == "postgres":
        from app.db.ledger_transaction_repo import replace_transactions

        replace_transactions(account_id, merged)
    elif settings.persistence_backend == "sqlite":
        from app.db.state_store import get_state_store

        get_state_store().write_json(
            _STATE_NAMESPACE, account_id, [item.model_dump(mode="json") for item in merged]
        )
    else:
        _atomic_write(_transactions_path(account_id), [item.model_dump(mode="json") for item in merged])
    return merged


def get_transactions(
    account_id: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> list[Transaction]:
    from app.services.portfolio.consolidated import ALL_ACCOUNTS, consolidated_transactions

    rows = consolidated_transactions() if account_id == ALL_ACCOUNTS else load_transactions(account_id)
    if start_date:
        rows = [item for item in rows if item.trade_date >= start_date]
    if end_date:
        rows = [item for item in rows if item.trade_date <= end_date]
    return rows


def clear_transactions(account_id: str) -> None:
    """Delete an account's stored ledger and its coverage record."""
    from app.services.portfolio.ledger_coverage import clear_ledger_coverage

    if settings.persistence_backend == "sqlite":
        from app.db.state_store import get_state_store

        get_state_store().delete(_STATE_NAMESPACE, account_id)
    elif settings.persistence_backend == "json" and os.path.exists(_transactions_path(account_id)):
        os.unlink(_transactions_path(account_id))
    clear_ledger_coverage(account_id)


def get_ledger_coverage(account_id: str) -> Optional[TransactionLedgerCoverage]:
    return load_ledger_coverage(account_id)


def sync_transactions(
    adapter: BrokerAdapter,
    account_id: str,
    lookback_days: int = 365,
    period_start: Optional[date] = None,
    period_end: Optional[date] = None,
    *,
    include_flex: bool = True,
) -> tuple[list[Transaction], TransactionLedgerCoverage]:
    """Refresh one account's ledger from the connected broker and, when set up, Flex.

    The gateway only reports recent executions, so on its own it never makes the ledger
    complete. A Flex report does, and its coverage is kept when executions are added.
    """
    from app.services.broker.flex_query import download_flex_report, flex_activity_query_configured

    if settings.broker_mode == "mock_ibkr_readonly":
        coverage = load_ledger_coverage(account_id)
        assert coverage is not None
        return load_transactions(account_id), coverage

    end_date = period_end or date.today()
    start_date = period_start or end_date.fromordinal(end_date.toordinal() - lookback_days)
    execution_rows = adapter.get_transactions(account_id, start_date, end_date)

    flex_error: str | None = None
    if include_flex and flex_activity_query_configured():
        from app.services.broker.flex_store import import_flex_report

        try:
            import_flex_report(download_flex_report())
        except (RuntimeError, ValueError) as exc:
            flex_error = str(exc)

    merged = save_transactions(account_id, execution_rows)
    _persist_corporate_actions(merged)
    coverage = load_ledger_coverage(account_id)
    if coverage is None or not coverage.covered_periods:
        coverage = build_ledger_coverage(
            account_id=account_id, transactions=merged, imported_sections=["executions"], flex_error=flex_error
        )
    else:
        coverage.flex_error = flex_error
    save_ledger_coverage(coverage)
    return merged, coverage


def _persist_corporate_actions(transactions: list[Transaction]) -> None:
    try:
        from app.db.reference_data_repo import save_corporate_action
        from app.services.portfolio.corporate_actions import parse_corporate_action
        from app.services.portfolio.instrument_identity import instrument_key_from_row

        for txn in transactions:
            if parse_corporate_action(txn) is None:
                continue
            instrument = instrument_key_from_row({"symbol": txn.symbol, "con_id": txn.con_id})
            key = f"{instrument}:{txn.action}:{txn.event_timestamp.isoformat()}"
            action_id = "ca_" + hashlib.sha256(key.encode()).hexdigest()[:16]
            save_corporate_action(action_id, instrument, str(txn.action), txn.model_dump(mode="json"))
    except Exception:  # noqa: BLE001 - reference persistence must not break the sync
        pass


def last_sync_timestamp(account_id: str) -> datetime | None:
    coverage = load_ledger_coverage(account_id)
    if coverage and coverage.last_successful_sync_at:
        return coverage.last_successful_sync_at
    rows = load_transactions(account_id)
    if not rows:
        return None
    return datetime.combine(max(item.trade_date for item in rows), datetime.min.time())
