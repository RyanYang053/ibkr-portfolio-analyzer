from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field

from app.core.paths import file_name_part, writable_data_dir
from app.schemas.domain import AccountSummary, Position

DATA_DIR = writable_data_dir()


class PositionPnL(BaseModel):
    symbol: str
    con_id: int | None = None
    currency: str = "USD"
    contract_multiplier: float = 1.0
    quantity: float
    market_price: float
    market_value: float
    # Value in the account's base currency; weights must not mix currencies.
    base_market_value: float | None = None
    unrealized_pnl: float
    daily_pnl: float | None = None
    daily_pnl_percent: float | None = None
    pnl_status: str = "calculated"
    quantity_changed: bool = False


class PortfolioPnLSnapshot(BaseModel):
    date: str
    timestamp: str
    net_liquidation: float
    cash: float
    buying_power: float | None = None
    margin_requirement: float | None = None
    # Compatibility fields: these are account-value changes, not cash-flow-adjusted
    # investment performance.
    daily_pnl: float
    daily_pnl_percent: float
    positions: list[PositionPnL]
    is_mock: bool = False
    external_cash_flow: float | None = None
    investment_return_percent: float | None = None
    data_quality: dict[str, str] = Field(default_factory=dict)


def _history_path(account_id: Optional[str]) -> str:
    return os.path.join(DATA_DIR, f"pnl_history_{file_name_part(account_id or 'default')}.json")


def _is_demo_mode() -> bool:
    from app.core.config import settings

    return settings.broker_mode == "mock_ibkr_readonly"


def get_pnl_history(account_id: Optional[str] = None) -> list[PortfolioPnLSnapshot]:
    """Load PnL/account-value history for one account or demo mode.

    Corrupted history is surfaced as an error rather than silently converted into an
    empty time series, because silent loss of history can invalidate risk metrics.
    """

    from app.core.config import settings
    from app.db.legacy_bridge import read_json_with_legacy
    from app.services.portfolio.consolidated import ALL_ACCOUNTS, consolidated_history

    if account_id == ALL_ACCOUNTS:
        combined = consolidated_history()
        if combined:
            return combined

    is_demo = _is_demo_mode()
    store_key = account_id or "default"
    raw: list[dict] | None = None
    if settings.persistence_backend == "postgres" and not is_demo:
        from app.db.pnl_snapshot_repo import read_pnl_snapshots

        raw = read_pnl_snapshots(store_key)
    else:
        history_file = _history_path(account_id)
        stored = read_json_with_legacy(
            "pnl_history", store_key, history_file if os.path.exists(history_file) else None, default=[]
        )
        if not isinstance(stored, list):
            raise RuntimeError(f"PnL history must contain a JSON array: {store_key}")
        raw = stored

    history = [PortfolioPnLSnapshot(**item) for item in raw or []]
    if is_demo:
        from app.services.demo.accounts import demo_history

        # The synthetic series is the base; anything recorded while exploring overrides its day.
        by_date = {row.date: row for row in demo_history(account_id or "MOCK-001")}
        by_date.update({row.date: row for row in history})
        history = list(by_date.values())
    else:
        history = [entry for entry in history if not entry.is_mock]
    return sorted(history, key=lambda item: (item.date, item.timestamp))


def _write_history(account_id: str, history: list[PortfolioPnLSnapshot]) -> None:
    from app.core.config import settings
    from app.db.legacy_bridge import write_json_state

    payload = [item.model_dump() for item in history]
    if settings.persistence_backend == "postgres":
        from app.db.pnl_snapshot_repo import upsert_pnl_snapshot

        for item in payload:
            upsert_pnl_snapshot(account_id, date.fromisoformat(item["date"]), item)
        return
    write_json_state("pnl_history", account_id, payload)


def clear_pnl_history(account_id: str) -> None:
    from app.db.state_store import get_state_store

    get_state_store().delete("pnl_history", account_id)
    path = _history_path(account_id)
    if os.path.exists(path):
        os.unlink(path)


def merge_official_nav(
    account_id: str,
    points: list[tuple[date, float, float | None]],
    *,
    base_currency: str,
    transactions: list,
) -> None:
    """Merge IBKR's end-of-day net asset values into an account's history.

    The broker's figure replaces a same-day snapshot taken by the app, because that one
    was observed at whatever moment the app happened to be running.
    """
    from app.services.market_data.fx_store import get_historical_exchange_rate
    from app.services.portfolio.ledger_coverage import external_cash_flow_amount

    merged = {row.date: row for row in get_pnl_history(account_id)}
    for day, total, cash in points:
        previous = merged.get(day.isoformat())
        merged[day.isoformat()] = PortfolioPnLSnapshot(
            date=day.isoformat(),
            timestamp=datetime(day.year, day.month, day.day, 21, 0, tzinfo=timezone.utc).isoformat(),
            net_liquidation=round(total, 2),
            cash=round(cash if cash is not None else (previous.cash if previous else 0.0), 2),
            buying_power=previous.buying_power if previous else None,
            margin_requirement=previous.margin_requirement if previous else None,
            daily_pnl=0.0,
            daily_pnl_percent=0.0,
            positions=previous.positions if previous else [],
            data_quality={
                "daily_pnl": "account_value_change_not_cash_flow_adjusted",
                "valuation": "ibkr_official_nav",
            },
        )

    history = [merged[day] for day in sorted(merged)]
    flows: dict[str, float] = {}
    for txn in transactions:
        amount = external_cash_flow_amount(txn)
        if amount:
            rate = get_historical_exchange_rate(txn.currency, base_currency, txn.trade_date)
            flows[txn.trade_date.isoformat()] = flows.get(txn.trade_date.isoformat(), 0.0) + amount * rate
    for before, row in zip(history, history[1:], strict=False):
        flow = sum(value for day, value in flows.items() if before.date < day <= row.date)
        change = row.net_liquidation - before.net_liquidation
        row.daily_pnl = round(change, 2)
        row.external_cash_flow = round(flow, 2)
        if before.net_liquidation > 0:
            row.daily_pnl_percent = round(change / before.net_liquidation * 100.0, 4)
            row.investment_return_percent = round((change - flow) / before.net_liquidation * 100.0, 6)
    _write_history(account_id, history)


def record_pnl_snapshot(
    summary: AccountSummary,
    positions: list[Position],
    account_id: Optional[str] = None,
) -> PortfolioPnLSnapshot:
    """Record an end-of-day account-value snapshot.

    `daily_pnl` is retained for API compatibility but is explicitly an account-value
    change. A true investment return is withheld until deposits, withdrawals,
    transfers, dividends, fees, and trade cash flows are imported.
    """

    is_demo = _is_demo_mode()
    active_account_id = account_id or summary.account_id or "default"
    history = get_pnl_history(active_account_id)

    today = date.today().isoformat()
    history = [item for item in history if item.date != today]
    last_entry = history[-1] if history else None

    external_cash_flow = None
    investment_return_percent = None
    investment_return_status = "withheld_missing_coverage"
    try:
        from app.services.market_data.fx_store import make_transaction_fx_resolver
        from app.services.portfolio.ledger_coverage import (
            external_cash_flows_for_interval,
            ledger_covers_period,
            load_ledger_coverage,
        )
        from app.services.portfolio.transaction_store import get_transactions

        transactions = get_transactions(active_account_id)
        coverage = load_ledger_coverage(active_account_id)
        fx_resolver = make_transaction_fx_resolver()
        if last_entry and coverage:
            interval_start = date.fromisoformat(last_entry.date)
            interval_end = date.fromisoformat(today)
            if ledger_covers_period(coverage, interval_start, interval_end):
                external_cash_flow = round(
                    external_cash_flows_for_interval(
                        transactions,
                        interval_start,
                        interval_end,
                        summary.base_currency,
                        fx_resolver,
                    ),
                    2,
                )
                if last_entry.net_liquidation != 0:
                    from app.services.portfolio.return_engine import (
                        ReturnMethod,
                        compute_period_return,
                    )

                    return_result = compute_period_return(
                        history,
                        transactions,
                        interval_start=interval_start,
                        interval_end=interval_end,
                        base_currency=summary.base_currency,
                        fx_resolver=fx_resolver,
                    )
                    investment_return_percent = return_result.return_percent
                    investment_return_status = (
                        "exact_twr"
                        if return_result.method == ReturnMethod.EXACT_TWR
                        else "modified_dietz_approximation"
                        if return_result.method == ReturnMethod.MODIFIED_DIETZ
                        else "withheld_approximation"
                        if return_result.method == ReturnMethod.SIMPLE_END_FLOW
                        else "withheld"
                    )
    except Exception as exc:
        external_cash_flow = None
        investment_return_percent = None
        investment_return_status = f"withheld_error:{type(exc).__name__}"

    is_transition = False
    if last_entry and last_entry.is_mock and last_entry.net_liquidation > 0:
        deviation = abs(last_entry.net_liquidation - summary.net_liquidation) / last_entry.net_liquidation
        is_transition = deviation > 0.05

    if last_entry and not is_transition and last_entry.net_liquidation != 0:
        account_value_change = summary.net_liquidation - last_entry.net_liquidation
        account_value_change_percent = account_value_change / abs(last_entry.net_liquidation) * 100.0
    else:
        account_value_change = 0.0
        account_value_change_percent = 0.0

    positions_pnl: list[PositionPnL] = []
    for position in positions:
        if position.quantity == 0:
            continue

        position_change = None
        position_change_percent = None
        pnl_status = "missing_prior_position"
        quantity_changed = False
        if last_entry and not is_transition:
            previous = next(
                (
                    item
                    for item in last_entry.positions
                    if item.symbol == position.symbol and item.con_id == position.con_id
                ),
                None,
            )
            if previous and previous.market_price > 0:
                quantity_changed = abs(previous.quantity - position.quantity) > 1e-9
                if position.asset_class in {"OPT", "FOP"}:
                    pnl_status = "withheld_derivative"
                elif position.currency != summary.base_currency:
                    pnl_status = "withheld_fx"
                else:
                    position_change = previous.quantity * (position.market_price - previous.market_price)
                    position_change_percent = (
                        (position.market_price / previous.market_price - 1.0) * 100.0
                    )
                    pnl_status = "calculated"

        positions_pnl.append(
            PositionPnL(
                symbol=position.symbol,
                con_id=position.con_id,
                currency=position.currency,
                contract_multiplier=float(position.multiplier or 1.0),
                base_market_value=_base_value(position, summary.base_currency),
                quantity=position.quantity,
                market_price=position.market_price,
                market_value=position.market_value,
                unrealized_pnl=position.unrealized_pnl,
                daily_pnl=round(position_change, 2) if position_change is not None else None,
                daily_pnl_percent=round(position_change_percent, 4) if position_change_percent is not None else None,
                pnl_status=pnl_status,
                quantity_changed=quantity_changed,
            )
        )

    snapshot = PortfolioPnLSnapshot(
        date=today,
        timestamp=datetime.now(timezone.utc).isoformat(),
        net_liquidation=round(summary.net_liquidation, 2),
        cash=round(summary.cash, 2),
        buying_power=_rounded(summary.buying_power),
        margin_requirement=_rounded(summary.margin_requirement),
        daily_pnl=round(account_value_change, 2),
        daily_pnl_percent=round(account_value_change_percent, 4),
        positions=positions_pnl,
        is_mock=is_demo,
        external_cash_flow=external_cash_flow,
        investment_return_percent=investment_return_percent,
        data_quality={
            "daily_pnl": "account_value_change_not_cash_flow_adjusted",
            "investment_return": investment_return_status,
            "position_pnl": "price_effect_estimate; quantity changes flagged",
        },
    )

    try:
        from app.db.portfolio_snapshot_repo import record_snapshot_atomic
        from app.services.market_data.fx_store import get_historical_fx_quote

        record_snapshot_atomic(
            account_id=active_account_id,
            business_date=date.fromisoformat(today),
            summary=summary,
            positions=positions,
            pnl_snapshot=snapshot.model_dump(),
            fx_quote_resolver=get_historical_fx_quote,
            source="pnl_snapshot",
        )
    except Exception as exc:
        from app.core.config import settings

        # P0.2 / §16.2: a canonical SQL-backed write (postgres OR sqlite state store)
        # must fail closed. Never swallow the failure and let JSON be the silent survivor.
        if settings.persistence_backend in {"postgres", "sqlite"} and not is_demo:
            raise
        logger = __import__("logging").getLogger("pnl_tracker")
        logger.warning("Daily position snapshot write failed for %s: %s", active_account_id, exc)

    history.append(snapshot)
    if is_demo:
        # Only what the user recorded is stored; the synthetic series is recomputed.
        history = [row for row in history if row.data_quality.get("valuation") != "synthetic_demo"]
    _write_history(active_account_id, history)
    return snapshot


def _base_value(position: Position, base_currency: str) -> float | None:
    from app.services.broker.ibkr_readonly import get_exchange_rate

    try:
        return round(position.market_value * get_exchange_rate(position.currency, base_currency), 2)
    except RuntimeError:
        return None


def _rounded(value: float | None) -> float | None:
    return round(value, 2) if value is not None else None
