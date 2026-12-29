"""Import Flex reports into the local store and keep them mergeable.

A user usually has several files (IBKR caps one report at 365 days), so importing is
additive: transactions are deduplicated by broker id, the net asset value series is
merged by date, and the ledger's covered periods are joined when they touch.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.db.state_store import get_state_store
from app.schemas.domain import AccountSummary, Position, Transaction
from app.services.broker.flex_statement import FlexStatementData, NavPoint, parse_flex_statements

NAMESPACE = "flex_statement"
INDEX_KEY = "__accounts__"
FLEX_MODE = "flex_readonly"


@dataclass
class FlexAccountImport:
    account_id: str
    alias: str | None
    base_currency: str
    period_start: date | None
    period_end: date | None
    positions: int
    transactions: int
    nav_days: int
    rejected_rows: list[dict[str, object]] = field(default_factory=list)
    missing_sections: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "alias": self.alias,
            "base_currency": self.base_currency,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "positions": self.positions,
            "transactions": self.transactions,
            "nav_days": self.nav_days,
            "rejected_row_count": len(self.rejected_rows),
            "rejected_rows": self.rejected_rows[:20],
            "missing_sections": self.missing_sections,
            "warnings": self.warnings,
        }


def imported_account_ids() -> list[str]:
    stored = get_state_store().read_json(NAMESPACE, INDEX_KEY, default=None)
    return list(stored.get("accounts", [])) if isinstance(stored, dict) else []


def read_account_record(account_id: str) -> dict[str, Any] | None:
    stored = get_state_store().read_json(NAMESPACE, account_id, default=None)
    return stored if isinstance(stored, dict) else None


def import_flex_report(payload: str | bytes, *, query_id: str | None = None) -> list[FlexAccountImport]:
    """Parse a report and merge every account in it. Nothing is written if parsing fails."""
    statements = parse_flex_statements(payload)
    # A query split by month or model repeats an account; apply oldest first so the most
    # recent statement's positions win.
    statements.sort(key=lambda item: (item.period_end or date.min, item.period_start or date.min))
    results = [_apply_statement(item, query_id=query_id) for item in statements]
    known = imported_account_ids()
    merged = known + [item.account_id for item in statements if item.account_id not in known]
    get_state_store().write_json(NAMESPACE, INDEX_KEY, {"accounts": list(dict.fromkeys(merged))})
    return results


def _apply_statement(data: FlexStatementData, *, query_id: str | None) -> FlexAccountImport:
    from app.services.market_data.fx_store import merge_rate_series
    from app.services.portfolio.transaction_store import save_transactions

    for pair, series in data.fx_rates.items():
        merge_rate_series(pair, series)
    merged = save_transactions(data.account_id, data.transactions)
    _merge_coverage(data, merged, query_id=query_id)
    nav_days = _merge_nav_history(data, merged)
    warnings = _warnings(data)
    _save_account_record(data)
    return FlexAccountImport(
        account_id=data.account_id,
        alias=data.alias,
        base_currency=data.base_currency,
        period_start=data.period_start,
        period_end=data.period_end,
        positions=len(data.positions),
        transactions=len(data.transactions),
        nav_days=nav_days,
        rejected_rows=data.rejected_rows,
        missing_sections=data.missing_sections,
        warnings=warnings,
    )


def _warnings(data: FlexStatementData) -> list[str]:
    notes: list[str] = []
    if data.base_currency_inferred:
        notes.append(
            f"The report does not state the account's base currency; {data.base_currency} was inferred. "
            "Add the Account Information section to your query to remove the guess."
        )
    if data.rejected_rows:
        notes.append(
            f"{len(data.rejected_rows)} rows could not be classified, so returns are withheld for this account."
        )
    expected = data.nav_change.external_flows if data.nav_change else None
    if expected is not None and "CashTransactions" in data.sections:
        from app.services.market_data.fx_store import get_historical_exchange_rate
        from app.services.portfolio.ledger_coverage import external_cash_flow_amount

        try:
            booked = sum(
                external_cash_flow_amount(txn)
                * get_historical_exchange_rate(txn.currency, data.base_currency, txn.trade_date)
                for txn in data.transactions
            )
        except RuntimeError:
            return notes
        if abs(booked - expected) > max(1.0, abs(expected) * 0.001):
            notes.append(
                f"Deposits, withdrawals and transfers add up to {booked:,.2f} but IBKR reports {expected:,.2f} "
                f"{data.base_currency}. Add the Transfers section if you moved assets between accounts."
            )
    return notes


def _touches(first_end: date, second_start: date) -> bool:
    """True when no trading session lies strictly between the two covered periods."""
    if second_start <= first_end + timedelta(days=1):
        return True
    from app.services.market_data.exchange_calendar import trading_sessions_between

    return trading_sessions_between(first_end, second_start - timedelta(days=1)) == 0


def join_periods(periods: list[tuple[date, date]]) -> list[tuple[date, date]]:
    joined: list[tuple[date, date]] = []
    for start, end in sorted(periods):
        if joined and _touches(joined[-1][1], start):
            joined[-1] = (joined[-1][0], max(joined[-1][1], end))
        else:
            joined.append((start, end))
    return joined


def _merge_coverage(data: FlexStatementData, merged: list[Transaction], *, query_id: str | None) -> None:
    from app.services.portfolio.ledger_coverage import (
        build_ledger_coverage,
        load_ledger_coverage,
        save_ledger_coverage,
    )

    if "CashTransactions" not in data.sections or data.period_start is None or data.period_end is None:
        # Without the cash section deposits are invisible; keep whatever was covered before.
        if load_ledger_coverage(data.account_id) is None:
            save_ledger_coverage(
                build_ledger_coverage(data.account_id, merged, ["flex_trades"], len(data.rejected_rows))
            )
        return

    start = data.period_start
    # IBKR's NAV series opens with the session before the period. That row is the opening
    # balance, and cash flows are only needed after it.
    if data.nav and data.nav[0].day < start and _touches(data.nav[0].day, start):
        start = data.nav[0].day
    previous = load_ledger_coverage(data.account_id)
    periods = [(start, data.period_end)]
    rejected = len(data.rejected_rows)
    if previous is not None and previous.covered_periods:
        periods += previous.covered_periods
    joined = join_periods(periods)
    current_start, current_end = joined[-1]
    coverage = build_ledger_coverage(
        data.account_id,
        merged,
        ["flex_cash_ledger"],
        rejected,
        period_start=current_start,
        period_end=current_end,
        flex_query_id=query_id,
        flex_generated_at=data.generated_at,
        flex_statement_account_id=data.account_id,
    )
    coverage.covered_periods = joined
    save_ledger_coverage(coverage)


def _nav_points_on_sessions(points: list[NavPoint]) -> list[NavPoint]:
    """Keep trading sessions only, starting from the first funded day.

    IBKR also writes rows for market holidays; they repeat the previous value and would
    count as zero-return days.
    """
    from app.services.market_data.exchange_calendar import is_us_equity_trading_day

    kept = [point for point in points if is_us_equity_trading_day(point.day)]
    while kept and kept[0].total <= 0:
        kept.pop(0)
    return kept


def _merge_nav_history(data: FlexStatementData, transactions: list[Transaction]) -> int:
    from app.services.portfolio.pnl_tracker import merge_official_nav

    points = _nav_points_on_sessions(data.nav)
    if points:
        merge_official_nav(
            data.account_id,
            [(point.day, point.total, point.cash) for point in points],
            base_currency=data.base_currency,
            transactions=transactions,
        )
    return len(points)


def _save_account_record(data: FlexStatementData) -> None:
    previous = read_account_record(data.account_id) or {}
    as_of = data.positions_as_of or data.period_end
    older = previous.get("as_of") and as_of and as_of.isoformat() < str(previous["as_of"])
    if older:
        # A backfill of an earlier period must not replace newer holdings.
        return
    last_nav = data.nav[-1] if data.nav else None
    has_positions = "OpenPositions" in data.sections
    record = {
        "account_id": data.account_id,
        "alias": data.alias or previous.get("alias"),
        "account_type": data.account_type or previous.get("account_type"),
        "base_currency": data.base_currency,
        "as_of": as_of.isoformat() if as_of else None,
        "net_liquidation": last_nav.total if last_nav else previous.get("net_liquidation"),
        "cash": last_nav.cash if last_nav else previous.get("cash"),
        "realized_pnl": round(data.realized_pnl, 2),
        "positions": (
            [position.model_dump(mode="json") for position in data.positions]
            if has_positions
            else previous.get("positions", [])
        ),
        "nav_change": (
            {
                "period_start": data.period_start.isoformat() if data.period_start else None,
                "period_end": data.period_end.isoformat() if data.period_end else None,
                "starting_value": data.nav_change.starting_value,
                "ending_value": data.nav_change.ending_value,
                "external_flows": data.nav_change.external_flows,
                "twr_percent": data.nav_change.twr_percent,
            }
            if data.nav_change
            else previous.get("nav_change")
        ),
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "missing_sections": data.missing_sections,
    }
    get_state_store().write_json(NAMESPACE, data.account_id, record)


def load_summary(account_id: str) -> AccountSummary:
    record = _require_record(account_id)
    positions = load_positions(account_id)
    if record.get("net_liquidation") is None:
        raise RuntimeError(
            f"The imported report for {account_id} has no Net Asset Value section. "
            "Add 'Net Asset Value (NAV) in Base' to your Flex Query and import it again."
        )
    net_liquidation = float(record["net_liquidation"])
    rate = _rate_to(record["base_currency"], record)
    invested = sum(position.market_value * rate(position.currency) for position in positions)
    unrealized = sum(position.unrealized_pnl * rate(position.currency) for position in positions)
    cash = record.get("cash")
    return AccountSummary(
        account_id=account_id,
        net_liquidation=round(net_liquidation, 2),
        cash=round(float(cash) if cash is not None else net_liquidation - invested, 2),
        # Flex reports carry no margin data, so these stay unknown rather than zero.
        buying_power=None,
        margin_requirement=None,
        excess_liquidity=None,
        total_unrealized_pnl=round(unrealized, 2),
        total_realized_pnl=float(record.get("realized_pnl") or 0.0),
        base_currency=record["base_currency"],
        data_timestamp=_as_of_timestamp(record),
    )


def load_positions(account_id: str) -> list[Position]:
    return [Position(**item) for item in _require_record(account_id).get("positions", [])]


def _as_of_timestamp(record: dict[str, Any]) -> datetime:
    day = date.fromisoformat(record["as_of"]) if record.get("as_of") else date.today()
    return datetime(day.year, day.month, day.day, 21, 0, tzinfo=timezone.utc)


def _rate_to(base_currency: str, record: dict[str, Any]):
    from app.services.market_data.fx_store import get_historical_exchange_rate

    day = _as_of_timestamp(record).date()

    def rate(currency: str) -> float:
        return get_historical_exchange_rate(currency, base_currency, day)

    return rate


def statement_fx_quote(from_currency: str, to_currency: str) -> float | None:
    """Rate booked by IBKR at the most recent statement date, if the pair is known."""
    from app.services.market_data.fx_store import lookup_rate_with_metadata

    days = [record["as_of"] for record in map(read_account_record, imported_account_ids()) if record and record.get("as_of")]
    if not days:
        return None
    quote = lookup_rate_with_metadata(from_currency, to_currency, date.fromisoformat(max(days)))
    return quote.rate if quote is not None else None


def _require_record(account_id: str) -> dict[str, Any]:
    record = read_account_record(account_id)
    if record is None:
        raise RuntimeError(f"No Flex report has been imported for account {account_id}.")
    return record


def delete_imported_accounts() -> int:
    """Forget every imported Flex account (used by "remove imported data")."""
    from app.services.portfolio.pnl_tracker import clear_pnl_history
    from app.services.portfolio.transaction_store import clear_transactions

    accounts = imported_account_ids()
    store = get_state_store()
    for account_id in accounts:
        store.delete(NAMESPACE, account_id)
        clear_transactions(account_id)
        clear_pnl_history(account_id)
    store.delete(NAMESPACE, INDEX_KEY)
    return len(accounts)
