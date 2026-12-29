"""Closed trades reconstructed from the ledger, and what they say about the trader.

Shares are matched first in, first out, for long and short positions alike. This is a
performance view: tax reports apply their own rules (wash sales, pooled cost).
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Deque

from app.schemas.domain import Transaction
from app.services.portfolio.corporate_actions import apply_corporate_action_to_lots, parse_corporate_action

EPSILON = 1e-9


@dataclass
class _Lot:
    quantity: float  # always positive; the queue's side says long or short
    cost_basis_per_share: float  # net of commission: paid for longs, received for shorts
    acquired_date: date


def _key(txn: Transaction) -> tuple[str, int | None]:
    return txn.symbol.upper(), txn.con_id


def _average(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _rounded(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def closed_trades(
    transactions: list[Transaction], base_currency: str, fx_resolver: Callable[..., float]
) -> list[dict[str, Any]]:
    """One row per closing execution, combining every lot it closed."""
    lots: dict[tuple[str, str, int | None], Deque[_Lot]] = defaultdict(deque)
    side: dict[tuple[str, str, int | None], int] = {}
    rows: list[dict[str, Any]] = []
    # On one timestamp buys come first, so a same-second round trip is not read as a short sale.
    ordered = sorted(transactions, key=lambda txn: (txn.event_timestamp, txn.action != "buy", txn.transaction_id or ""))
    for txn in ordered:
        key = (txn.account_id, *_key(txn))
        if txn.action == "corporate_action":
            action = parse_corporate_action(txn)
            if action is not None:
                apply_corporate_action_to_lots(lots[key], action, txn)
            continue
        if txn.action not in {"buy", "sell"} or abs(txn.quantity) <= EPSILON:
            continue
        direction = 1 if txn.action == "buy" else -1
        remaining = abs(txn.quantity)
        gross = txn.price * (txn.multiplier or 1.0)
        # Commission makes a purchase dearer and a sale smaller.
        price = gross + direction * txn.commission / remaining
        queue = lots[key]
        matched = entry = days = 0.0
        opened: date | None = None
        while remaining > EPSILON and queue and side[key] == -direction:
            lot = queue[0]
            quantity = min(remaining, lot.quantity)
            matched += quantity
            entry += quantity * lot.cost_basis_per_share
            days += quantity * (txn.trade_date - lot.acquired_date).days
            opened = opened or lot.acquired_date
            lot.quantity -= quantity
            remaining -= quantity
            if lot.quantity <= EPSILON:
                queue.popleft()
        if matched > EPSILON:
            exit_value = matched * price
            # Closing a long sells it; closing a short buys it back.
            gain = (exit_value - entry) * -direction
            rate = 1.0
            if txn.currency.upper() != base_currency.upper():
                rate = float(fx_resolver(txn.currency, base_currency, txn.trade_date))
            rows.append(
                {
                    "account_id": txn.account_id,
                    "symbol": txn.symbol,
                    "side": "long" if direction < 0 else "short",
                    "opened": opened.isoformat() if opened else None,
                    "closed": txn.trade_date.isoformat(),
                    "quantity": round(matched, 6),
                    "entry_price": round(entry / matched / (txn.multiplier or 1.0), 4),
                    "exit_price": round(price / (txn.multiplier or 1.0), 4),
                    "currency": txn.currency,
                    "gain": round(gain, 2),
                    "gain_base": round(gain * rate, 2),
                    "return_percent": round(gain / abs(entry) * 100.0, 2) if abs(entry) > EPSILON else None,
                    "holding_days": round(days / matched),
                }
            )
        if remaining > EPSILON:
            if not queue:
                side[key] = direction
            queue.append(_Lot(quantity=remaining, cost_basis_per_share=price, acquired_date=txn.trade_date))
    rows.reverse()
    return rows


def trade_statistics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    wins = [row for row in trades if row["gain_base"] > 0]
    losses = [row for row in trades if row["gain_base"] < 0]
    won, lost = sum(row["gain_base"] for row in wins), -sum(row["gain_base"] for row in losses)
    average_win = _average([row["gain_base"] for row in wins])
    average_loss = _average([row["gain_base"] for row in losses])
    return {
        "closed": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_percent": _rounded(len(wins) / len(trades) * 100.0, 1) if trades else None,
        "total_gain": round(won - lost, 2),
        "average_gain": _rounded(_average([row["gain_base"] for row in trades])),
        "average_win": _rounded(average_win),
        "average_loss": _rounded(average_loss),
        "payoff_ratio": _rounded(average_win / -average_loss) if average_win and average_loss else None,
        "profit_factor": _rounded(won / lost) if lost > 0 else None,
        "days_held_wins": _rounded(_average([row["holding_days"] for row in wins]), 0),
        "days_held_losses": _rounded(_average([row["holding_days"] for row in losses]), 0),
        "best": max(trades, key=lambda row: row["gain_base"], default=None),
        "worst": min(trades, key=lambda row: row["gain_base"], default=None),
    }


def build_trade_report(
    account_id: str,
    transactions: list[Transaction],
    base_currency: str,
    fx_resolver: Callable[..., float],
    *,
    limit: int = 2000,
) -> dict[str, Any]:
    trades = closed_trades(transactions, base_currency, fx_resolver)
    ledger = sorted(transactions, key=lambda txn: (txn.event_timestamp, txn.transaction_id or ""), reverse=True)
    return {
        "account_id": account_id,
        "currency": base_currency,
        "statistics": trade_statistics(trades),
        "closed_trades": trades[:limit],
        "transaction_count": len(ledger),
        "transactions": [
            {
                "id": txn.transaction_id,
                "account_id": txn.account_id,
                "date": txn.trade_date.isoformat(),
                "action": txn.action,
                "symbol": "" if txn.symbol == "CASH" else txn.symbol,
                "quantity": txn.quantity if txn.action in {"buy", "sell"} else None,
                "price": txn.price if txn.action in {"buy", "sell"} else None,
                "commission": txn.commission or None,
                "amount": round(_signed_cash(txn), 2),
                "currency": txn.currency,
                "description": txn.description,
            }
            for txn in ledger[:limit]
        ],
        "methodology": (
            "Shares are matched first in, first out, including commissions. Gains use the exchange rate of the closing "
            "date. Positions opened before the imported history cannot be matched and are left out."
        ),
    }


_OUTFLOWS = frozenset({"withdrawal", "distribution", "transfer_out", "withholding_tax", "fee", "dividend_reversal"})
_INFLOWS = frozenset(
    {"dividend", "deposit", "contribution", "transfer_in", "withholding_tax_reversal", "fee_reversal", "cash_in_lieu"}
)


def _signed_cash(txn: Transaction) -> float:
    """What the row did to the cash balance."""
    if txn.action in {"buy", "sell"}:
        value = abs(txn.quantity) * txn.price * (txn.multiplier or 1.0)
        return (value if txn.action == "sell" else -value) - txn.commission
    amount = float(txn.amount) if txn.amount is not None else txn.quantity * txn.price
    if txn.action in _OUTFLOWS:
        return -abs(amount)
    if txn.action in _INFLOWS:
        return abs(amount)
    return -abs(amount) if txn.action == "interest_reversal" else amount
