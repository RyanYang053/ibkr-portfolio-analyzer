"""Combine several accounts into one measurable portfolio (scope ``all``).

Returns stay exact because the parts are added before any ratio is taken: net asset
values are converted at each day's FX rate and summed, and the accounts' external cash
flows are pooled. A transfer between two of the user's own accounts appears as an
outflow in one and an inflow in the other, so it cancels out.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from app.db.state_store import get_state_store

if TYPE_CHECKING:
    from app.schemas.domain import Transaction
    from app.services.portfolio.ledger_coverage import TransactionLedgerCoverage
    from app.services.portfolio.pnl_tracker import PortfolioPnLSnapshot

ALL_ACCOUNTS = "all"
_NAMESPACE = "account_scope"
_KEY = "all"


def remember_scope(accounts: list[tuple[str, str]]) -> None:
    """Record which accounts (id, base currency) make up the consolidated view."""
    payload = {"accounts": [{"id": account_id, "currency": currency} for account_id, currency in accounts]}
    store = get_state_store()
    if store.read_json(_NAMESPACE, _KEY, default=None) != payload:
        store.write_json(_NAMESPACE, _KEY, payload)


def scope_accounts() -> list[tuple[str, str]]:
    stored = get_state_store().read_json(_NAMESPACE, _KEY, default=None)
    if not isinstance(stored, dict):
        return []
    return [(str(item["id"]), str(item["currency"])) for item in stored.get("accounts", [])]


def consolidated_transactions() -> list[Transaction]:
    from app.services.portfolio.transaction_store import load_transactions

    rows = [txn for account_id, _ in scope_accounts() for txn in load_transactions(account_id)]
    return sorted(rows, key=lambda txn: (txn.event_timestamp, txn.account_id, txn.transaction_id or ""))


def consolidated_coverage() -> TransactionLedgerCoverage | None:
    """The period every account's ledger covers. One incomplete account makes it incomplete."""
    from app.services.portfolio.ledger_coverage import TransactionLedgerCoverage, load_ledger_coverage

    parts = [load_ledger_coverage(account_id) for account_id, _ in scope_accounts()]
    if not parts or any(part is None for part in parts):
        return None
    known = [part for part in parts if part is not None]
    starts = [part.coverage_start for part in known if part.coverage_start is not None]
    ends = [part.coverage_end for part in known if part.coverage_end is not None]
    complete = all(part.status == "completed" for part in known) and len(starts) == len(ends) == len(known)
    return TransactionLedgerCoverage(
        account_id=ALL_ACCOUNTS,
        source=",".join(sorted({part.source for part in known})),
        coverage_start=max(starts) if len(starts) == len(known) else None,
        coverage_end=min(ends) if len(ends) == len(known) else None,
        imported_sections=sorted({name for part in known for name in part.imported_sections}),
        rejected_row_count=sum(part.rejected_row_count for part in known),
        status="completed" if complete else "partial",
        last_successful_sync_at=min(
            (part.last_successful_sync_at for part in known if part.last_successful_sync_at), default=None
        ),
        has_external_cash_flows=any(part.has_external_cash_flows for part in known),
        execution_only=any(part.execution_only for part in known),
        coverage_basis="explicit_statement_period" if complete else "unknown",
    )


def consolidated_history() -> list[PortfolioPnLSnapshot]:
    from app.services.market_data.fx_store import ensure_rate_range, get_historical_exchange_rate
    from app.services.portfolio.ledger_coverage import load_ledger_coverage
    from app.services.portfolio.pnl_tracker import PortfolioPnLSnapshot, get_pnl_history

    accounts = scope_accounts()
    if not accounts:
        return []
    base_currency = accounts[0][1]
    series: list[tuple[str, str, dict[str, PortfolioPnLSnapshot]]] = []
    opening_dates: list[str] = []
    for account_id, currency in accounts:
        by_date = {row.date: row for row in get_pnl_history(account_id)}
        if not by_date:
            # Leaving an account out would present a partial total as the whole.
            return []
        series.append((account_id, currency, by_date))
        first = min(by_date)
        coverage = load_ledger_coverage(account_id)
        opened_later = bool(
            coverage and coverage.coverage_start and coverage.coverage_start.isoformat() < first
        )
        if not opened_later:
            opening_dates.append(first)
    start = max(opening_dates, default=min(min(by_date) for _, _, by_date in series))
    end = min(max(by_date) for _, _, by_date in series)

    foreign = {currency for _, currency in accounts if currency != base_currency}
    for currency in foreign:
        ensure_rate_range(currency, base_currency, date.fromisoformat(start), date.fromisoformat(end))

    days = sorted({day for _, _, by_date in series for day in by_date if start <= day <= end})
    combined: list[PortfolioPnLSnapshot] = []
    for day in days:
        # An account that opened later is worth nothing until its first valuation.
        rows = [(currency, by_date.get(day)) for _, currency, by_date in series]
        if any(row is None and day >= min(by_date) for (_, row), (_, _, by_date) in zip(rows, series, strict=True)):
            continue
        present = [(currency, row) for currency, row in rows if row is not None]
        rates = {
            currency: get_historical_exchange_rate(currency, base_currency, date.fromisoformat(day))
            for currency in {currency for currency, _ in present}
        }
        nav = sum(row.net_liquidation * rates[currency] for currency, row in present)
        previous = combined[-1].net_liquidation if combined else None
        combined.append(
            PortfolioPnLSnapshot(
                date=day,
                timestamp=max(row.timestamp for _, row in present),
                net_liquidation=round(nav, 2),
                cash=round(sum(row.cash * rates[currency] for currency, row in present), 2),
                buying_power=None,
                margin_requirement=None,
                daily_pnl=round(nav - previous, 2) if previous is not None else 0.0,
                daily_pnl_percent=round((nav / previous - 1.0) * 100.0, 4) if previous else 0.0,
                positions=[],
                is_mock=any(row.is_mock for _, row in present),
                data_quality={
                    "daily_pnl": "account_value_change_not_cash_flow_adjusted",
                    "valuation": "sum_of_accounts_at_daily_fx",
                },
            )
        )
    return combined
