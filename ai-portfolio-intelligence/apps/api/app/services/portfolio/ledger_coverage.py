from __future__ import annotations

import json
import os
import tempfile
from datetime import date, datetime, timezone
from threading import Lock
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.core.paths import writable_data_dir
from app.schemas.domain import Transaction

DATA_DIR = writable_data_dir()
_FILE_LOCK = Lock()
_STATE_NAMESPACE = "ledger_coverage"

EXTERNAL_INFLOW_ACTIONS = frozenset({"deposit", "contribution", "transfer_in"})
EXTERNAL_OUTFLOW_ACTIONS = frozenset({"withdrawal", "distribution", "transfer_out"})
INTERNAL_ACTIONS = frozenset(
    {
        "buy",
        "sell",
        "dividend",
        "dividend_reversal",
        "fee",
        "fee_reversal",
        "interest",
        "interest_reversal",
        "withholding_tax",
        "withholding_tax_reversal",
        "cash_in_lieu",
        "fx",
        "corporate_action",
        "transfer",
    }
)
EXECUTION_ACTIONS = frozenset({"buy", "sell"})
ACTIVITY_LEDGER_SECTIONS = frozenset({"flex_cash_ledger", "mock_flex_cash_ledger"})


class TransactionLedgerCoverage(BaseModel):
    account_id: str
    source: str
    coverage_start: Optional[date] = None
    coverage_end: Optional[date] = None
    imported_sections: list[str] = Field(default_factory=list)
    rejected_row_count: int = 0
    status: Literal["completed", "partial", "error"] = "partial"
    last_successful_sync_at: Optional[datetime] = None
    has_external_cash_flows: bool = False
    execution_only: bool = False
    flex_error: Optional[str] = None
    flex_query_id: str | None = None
    flex_generated_at: datetime | None = None
    flex_statement_account_id: str | None = None
    coverage_basis: Literal["explicit_statement_period", "unknown", "execution_only"] = "unknown"
    # Every imported statement period, joined where they touch. ``coverage_start`` and
    # ``coverage_end`` describe the most recent unbroken stretch.
    covered_periods: list[tuple[date, date]] = Field(default_factory=list)


def _coverage_path(account_id: str) -> str:
    safe_id = account_id.replace("/", "_").replace("..", "_")
    return os.path.join(DATA_DIR, f"ledger_coverage_{safe_id}.json")


def save_ledger_coverage(coverage: TransactionLedgerCoverage) -> TransactionLedgerCoverage:
    from app.core.config import settings

    if settings.persistence_backend == "postgres":
        from app.db.ledger_coverage_repo import upsert_coverage

        upsert_coverage(coverage)
        return coverage

    if settings.persistence_backend == "sqlite":
        # P0.2 / §16.1: keep ledger coverage in SQLite (backed up), not a raw JSON file.
        from app.db.state_store import get_state_store

        get_state_store().write_json(
            _STATE_NAMESPACE, coverage.account_id, coverage.model_dump(mode="json")
        )
        return coverage

    os.makedirs(DATA_DIR, exist_ok=True)
    with _FILE_LOCK:
        fd, temporary_path = tempfile.mkstemp(prefix="ledger_coverage_", suffix=".tmp", dir=DATA_DIR)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(coverage.model_dump(mode="json"), handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, _coverage_path(coverage.account_id))
        finally:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)
    return coverage


def load_ledger_coverage(account_id: str) -> Optional[TransactionLedgerCoverage]:
    from app.core.config import settings
    from app.services.portfolio.consolidated import ALL_ACCOUNTS, consolidated_coverage

    if account_id == ALL_ACCOUNTS:
        return consolidated_coverage()
    stored = _load_stored_coverage(account_id)
    if stored is None and settings.broker_mode == "mock_ibkr_readonly":
        from app.services.demo.accounts import demo_coverage

        return demo_coverage(account_id)
    return stored


def _load_stored_coverage(account_id: str) -> Optional[TransactionLedgerCoverage]:
    from app.core.config import settings

    if settings.persistence_backend == "postgres":
        from app.db.ledger_coverage_repo import read_coverage

        stored = read_coverage(account_id)
        if stored is not None:
            return TransactionLedgerCoverage(**stored)

    if settings.persistence_backend == "sqlite":
        from app.db.state_store import get_state_store

        stored = get_state_store().read_json(_STATE_NAMESPACE, account_id, default=None)
        return TransactionLedgerCoverage(**stored) if stored else None

    path = _coverage_path(account_id)
    if not os.path.exists(path):
        return None
    with _FILE_LOCK, open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    return TransactionLedgerCoverage(**raw)


def clear_ledger_coverage(account_id: str) -> None:
    from app.core.config import settings

    if settings.persistence_backend == "sqlite":
        from app.db.state_store import get_state_store

        get_state_store().delete(_STATE_NAMESPACE, account_id)
    elif settings.persistence_backend == "json" and os.path.exists(_coverage_path(account_id)):
        os.unlink(_coverage_path(account_id))


def is_external_cash_flow(txn: Transaction) -> bool:
    return txn.action in EXTERNAL_INFLOW_ACTIONS or txn.action in EXTERNAL_OUTFLOW_ACTIONS


def external_cash_flow_amount(txn: Transaction) -> float:
    """Signed external cash flow. Positive means capital entered the account."""
    if txn.action in INTERNAL_ACTIONS or txn.action in EXECUTION_ACTIONS:
        return 0.0
    notional = txn.amount if txn.amount is not None else txn.quantity * txn.price
    if txn.action in EXTERNAL_INFLOW_ACTIONS:
        return abs(notional)
    if txn.action in EXTERNAL_OUTFLOW_ACTIONS:
        return -abs(notional)
    return 0.0


def external_cash_flows_for_interval(
    transactions: list[Transaction],
    interval_start_exclusive: date,
    interval_end_inclusive: date,
    base_currency: str,
    fx_resolver,
) -> float:
    """Sum external flows in ``(start, end]`` in the reporting currency.

    Weekend and holiday flows therefore roll into the next available portfolio
    snapshot interval. Historical FX is still required for fully accurate
    multi-currency performance measurement; the supplied resolver determines the
    conversion policy.
    """
    total = 0.0
    for txn in transactions:
        if txn.trade_date <= interval_start_exclusive or txn.trade_date > interval_end_inclusive:
            continue
        amount = external_cash_flow_amount(txn)
        if amount == 0.0:
            continue
        if txn.currency.upper() == base_currency.upper():
            rate = 1.0
        else:
            try:
                rate = float(fx_resolver(txn.currency, base_currency, txn.trade_date))
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Transaction-date FX required for {txn.currency}/{base_currency} on {txn.trade_date}"
                ) from exc
        if rate <= 0:
            raise ValueError(f"Invalid FX rate for {txn.currency}/{base_currency}: {rate}")
        total += amount * rate
    return total


def build_ledger_coverage(
    account_id: str,
    transactions: list[Transaction],
    imported_sections: list[str],
    rejected_row_count: int = 0,
    flex_error: Optional[str] = None,
    period_start: Optional[date] = None,
    period_end: Optional[date] = None,
    flex_query_id: Optional[str] = None,
    flex_generated_at: Optional[datetime] = None,
    flex_statement_account_id: Optional[str] = None,
) -> TransactionLedgerCoverage:
    """Build source-period coverage metadata, independent of transaction presence.

    A successful activity-ledger query can be complete even when it contains zero
    deposits or withdrawals. Completeness is therefore derived from the queried
    source section and requested period, not from the dates of external-flow rows.
    """
    sections = sorted(set(imported_sections))
    section_set = set(sections)
    has_activity_ledger = bool(section_set & ACTIVITY_LEDGER_SECTIONS)
    external_rows = [txn for txn in transactions if is_external_cash_flow(txn)]
    execution_rows = [txn for txn in transactions if txn.action in EXECUTION_ACTIONS]
    has_external = bool(external_rows)
    execution_only = bool(execution_rows) and not has_activity_ledger

    explicit_period = (
        has_activity_ledger
        and period_start is not None
        and period_end is not None
        and flex_statement_account_id in {None, account_id}
    )
    if explicit_period:
        coverage_start = period_start
        coverage_end = period_end
        coverage_basis: Literal["explicit_statement_period", "unknown", "execution_only"] = (
            "explicit_statement_period"
        )
    elif execution_only:
        coverage_start = min(txn.trade_date for txn in transactions) if transactions else None
        coverage_end = max(txn.trade_date for txn in transactions) if transactions else None
        coverage_basis = "execution_only"
    else:
        coverage_start = None
        coverage_end = None
        coverage_basis = "unknown"

    sources = sorted({txn.source for txn in transactions if txn.source})
    if sources:
        source = ",".join(sources)
    elif "flex_cash_ledger" in section_set:
        source = "ibkr_flex_query"
    elif "mock_flex_cash_ledger" in section_set:
        source = "mock_flex_query"
    else:
        source = "none"

    status: Literal["completed", "partial", "error"] = "partial"
    if flex_error:
        status = "error" if not transactions else "partial"
    elif explicit_period and rejected_row_count == 0:
        status = "completed"
    elif has_activity_ledger:
        status = "partial"

    return TransactionLedgerCoverage(
        account_id=account_id,
        source=source,
        coverage_start=coverage_start,
        coverage_end=coverage_end,
        imported_sections=sections,
        rejected_row_count=rejected_row_count,
        status=status,
        last_successful_sync_at=None if flex_error else datetime.now(timezone.utc),
        has_external_cash_flows=has_external,
        execution_only=execution_only,
        flex_error=flex_error,
        flex_query_id=flex_query_id,
        flex_generated_at=flex_generated_at,
        flex_statement_account_id=flex_statement_account_id,
        coverage_basis=coverage_basis,
    )


def history_within_ledger(history: list, coverage: Optional[TransactionLedgerCoverage]) -> list:
    """Limit snapshots to the period the ledger covers.

    The app keeps recording daily values after the last imported statement. Those days
    cannot be measured until the ledger catches up, but they must not withhold the
    results for the period that is covered. History without a usable ledger is returned
    unchanged so callers still report why it cannot be measured.
    """
    if coverage is None or coverage.execution_only or coverage.status != "completed":
        return history
    if coverage.coverage_start is None or coverage.coverage_end is None:
        return history
    start, end = coverage.coverage_start.isoformat(), coverage.coverage_end.isoformat()
    covered = [row for row in history if start <= row.date <= end]
    return covered if len(covered) >= 2 else history


def ledger_covers_period(coverage: Optional[TransactionLedgerCoverage], period_start: date, period_end: date) -> bool:
    if coverage is None or coverage.execution_only or coverage.status != "completed":
        return False
    if coverage.coverage_start is None or coverage.coverage_end is None:
        return False
    return coverage.coverage_start <= period_start and coverage.coverage_end >= period_end
