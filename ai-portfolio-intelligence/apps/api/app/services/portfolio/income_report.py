"""Dividend and interest income, received and expected."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Callable

from app.schemas.domain import Position, Transaction

_PER_SHARE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:[A-Z]{3}\s*)?PER SHARE|([A-Z]{3})\s+(\d+(?:\.\d+)?)\s+PER SHARE", re.IGNORECASE)


def _amount(txn: Transaction) -> float:
    return float(txn.amount) if txn.amount is not None else txn.quantity * txn.price


def _per_share(txn: Transaction) -> float | None:
    """IBKR prints the rate in the description: "CASH DIVIDEND USD 0.25 PER SHARE"."""
    match = _PER_SHARE.search(txn.description or "")
    if match:
        return float(match.group(1) or match.group(3))
    if txn.quantity > 1 and txn.price > 0 and abs(txn.quantity * txn.price - abs(_amount(txn))) < 0.02:
        return txn.price
    return None


def build_income_report(
    account_id: str,
    transactions: list[Transaction],
    positions: list[Position],
    base_currency: str,
    fx_resolver: Callable[..., float],
    current_rate: Callable[[str], float],
    *,
    as_of: date,
) -> dict[str, Any]:
    def converted(txn: Transaction, amount: float) -> float:
        if txn.currency.upper() == base_currency.upper():
            return amount
        return amount * float(fx_resolver(txn.currency, base_currency, txn.trade_date))

    trailing_start = as_of - timedelta(days=365)
    months: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    by_symbol: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    totals: dict[str, float] = defaultdict(float)
    # Summed per ex-date so a correction (reversal plus re-issue) nets out.
    share_rates: dict[str, dict[date, tuple[float, str]]] = defaultdict(dict)
    recent: list[dict[str, Any]] = []

    for txn in transactions:
        sign = {"dividend": 1, "dividend_reversal": -1, "withholding_tax": -1, "withholding_tax_reversal": 1}.get(txn.action)
        if sign is not None:
            value = converted(txn, abs(_amount(txn))) * sign
            kind = "dividends" if txn.action.startswith("dividend") else "withholding_tax"
        elif txn.action in {"interest", "interest_reversal"}:
            raw = _amount(txn)
            value = converted(txn, raw if txn.action == "interest" else -abs(raw))
            kind = "interest"
        else:
            continue
        month = txn.trade_date.strftime("%Y-%m")
        months[month][kind] += value
        trailing = trailing_start < txn.trade_date <= as_of
        if trailing:
            totals[kind] += value
        if kind == "interest":
            continue
        by_symbol[txn.symbol][f"all_{kind}"] += value
        if trailing:
            by_symbol[txn.symbol][kind] += value
            rate = _per_share(txn) if txn.action == "dividend" else None
            if rate is not None:
                share_rates[txn.symbol][txn.trade_date] = (rate, txn.currency)
        if txn.action == "dividend":
            recent.append(
                {
                    "date": txn.trade_date.isoformat(),
                    "symbol": txn.symbol,
                    "amount": round(abs(_amount(txn)), 2),
                    "currency": txn.currency,
                    "amount_base": round(value, 2),
                }
            )

    holdings: list[dict[str, Any]] = []
    expected_total = 0.0
    invested_value = 0.0
    held = {position.symbol: position for position in positions}
    for position in positions:
        rate = current_rate(position.currency)
        value = position.market_value * rate
        invested_value += abs(value)
        history = share_rates.get(position.symbol)
        received = by_symbol[position.symbol]
        if not history and received["dividends"] <= 0:
            continue
        if history:
            # Per-share amounts are in the currency they were paid in, which differs from
            # ``position.currency`` in the consolidated view.
            annual = sum(value * current_rate(paid_in) for value, paid_in in history.values()) * position.quantity
            basis = "trailing_rate_times_current_shares"
        else:
            annual = received["dividends"]
            basis = "trailing_amount_received"
        expected_total += annual
        cost = position.avg_cost * position.quantity * (position.multiplier or 1.0) * rate
        holdings.append(
            {
                "symbol": position.symbol,
                "name": position.company_name,
                "received_12m": round(received["dividends"], 2),
                "withholding_12m": round(received["withholding_tax"], 2),
                "received_total": round(received["all_dividends"], 2),
                "expected_12m": round(annual, 2),
                "yield_percent": round(annual / value * 100.0, 2) if value else None,
                "yield_on_cost_percent": round(annual / cost * 100.0, 2) if cost > 0 else None,
                "basis": basis,
            }
        )
    sold: list[dict[str, Any]] = [
        {
            "symbol": symbol,
            "name": symbol,
            "received_12m": round(values["dividends"], 2),
            "withholding_12m": round(values["withholding_tax"], 2),
            "received_total": round(values["all_dividends"], 2),
            "expected_12m": 0.0,
            "yield_percent": None,
            "yield_on_cost_percent": None,
            "basis": "no_longer_held",
        }
        for symbol, values in by_symbol.items()
        if symbol not in held and values["all_dividends"] > 0
    ]
    holdings.sort(key=lambda row: -row["expected_12m"])
    sold.sort(key=lambda row: -row["received_total"])

    dividends, tax, interest = totals["dividends"], totals["withholding_tax"], totals["interest"]
    return {
        "account_id": account_id,
        "currency": base_currency,
        "as_of": as_of.isoformat(),
        "summary": {
            "dividends_12m": round(dividends, 2),
            "withholding_12m": round(tax, 2),
            "interest_12m": round(interest, 2),
            "net_income_12m": round(dividends + tax + interest, 2),
            "expected_dividends_12m": round(expected_total, 2),
            "portfolio_yield_percent": round(expected_total / invested_value * 100.0, 2) if invested_value else None,
        },
        "monthly": [
            {
                "month": month,
                "dividends": round(values["dividends"], 2),
                "withholding_tax": round(values["withholding_tax"], 2),
                "interest": round(values["interest"], 2),
            }
            for month, values in sorted(months.items())
        ],
        "holdings": holdings + sold,
        "recent": sorted(recent, key=lambda row: (row["date"], row["symbol"]), reverse=True)[:25],
        "methodology": (
            "Received amounts are ledger cash converted at the payment date's FX rate. Expected income multiplies "
            "the per-share dividends of the last 12 months by the shares held now; it is not a forecast of changes."
        ),
    }
