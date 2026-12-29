"""Realized gains by year, open lots, and losses that could be harvested."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Callable, Literal

from app.schemas.domain import Position, Transaction
from app.services.portfolio.tax_lots import build_tax_lot_attribution

Jurisdiction = Literal["US", "CA", "OTHER"]
REPURCHASE_WINDOW_DAYS = 30


def long_term_date(acquired: date) -> date:
    """First day a US sale counts as long-term: more than one year after the purchase."""
    try:
        anniversary = acquired.replace(year=acquired.year + 1)
    except ValueError:  # 29 February
        anniversary = acquired.replace(year=acquired.year + 1, day=28)
    return anniversary + timedelta(days=1)


def _price_lookup(positions: list[Position]) -> Callable[[str, int | None], Position | None]:
    by_id = {position.con_id: position for position in positions if position.con_id is not None}
    by_symbol = {position.symbol.upper(): position for position in positions}

    def find(symbol: str, con_id: int | None) -> Position | None:
        return (by_id.get(con_id) if con_id is not None else None) or by_symbol.get(symbol.upper())

    return find


def build_tax_report(
    account_id: str,
    account_name: str,
    transactions: list[Transaction],
    positions: list[Position],
    *,
    reporting_currency: str,
    jurisdiction: Jurisdiction,
    fx_resolver: Callable[..., float],
    current_rate: Callable[[str, str], float],
    related_transactions: list[Transaction],
    as_of: date,
) -> dict[str, Any]:
    """``related_transactions`` holds every account's rows: a repurchase anywhere defers a loss."""

    def attribution(start: date | None, end: date):
        return build_tax_lot_attribution(
            account_id,
            transactions,
            reporting_currency=reporting_currency,
            period_start=start,
            period_end=end,
            tax_labeling_jurisdiction=jurisdiction,
            fx_resolver=fx_resolver,
        )

    current = attribution(None, as_of)
    currency = current.reporting_currency
    years = []
    for year in sorted({txn.trade_date.year for txn in transactions if txn.action == "sell"}, reverse=True):
        result = attribution(date(year, 1, 1), min(date(year, 12, 31), as_of))
        years.append(
            {
                "year": year,
                "total": result.total_realized_gain_loss,
                "short_term": result.total_short_term,
                "long_term": result.total_long_term,
                "proceeds": round(sum(row.proceeds for row in result.realized_by_symbol), 2),
                "by_symbol": [
                    {"symbol": row.symbol, "gain": row.realized_gain_loss, "quantity": row.quantity_sold}
                    for row in sorted(result.realized_by_symbol, key=lambda row: -abs(row.realized_gain_loss))
                ],
            }
        )

    find = _price_lookup(positions)
    last_buy: dict[str, date] = {}
    for txn in related_transactions:
        if txn.action == "buy" and txn.trade_date <= as_of:
            symbol = txn.symbol.upper()
            last_buy[symbol] = max(last_buy.get(symbol, txn.trade_date), txn.trade_date)

    lots: list[dict[str, Any]] = []
    losses: dict[str, dict[str, Any]] = {}
    totals: dict[str, float] = defaultdict(float)
    unpriced: set[str] = set()
    for lot in current.lots_open:
        position = find(lot.symbol, lot.con_id)
        if position is None:
            unpriced.add(lot.symbol)
            continue
        price = position.market_price * (position.multiplier or 1.0) * current_rate(position.currency, currency)
        gain = (price - lot.cost_basis_per_share) * lot.quantity
        matures = long_term_date(lot.acquired_date) if jurisdiction == "US" else None
        long_term = matures is not None and as_of >= matures
        lots.append(
            {
                "symbol": lot.symbol,
                "name": position.company_name,
                "acquired": lot.acquired_date.isoformat() if jurisdiction != "CA" else None,
                "quantity": round(lot.quantity, 6),
                "cost_per_share": round(lot.cost_basis_per_share, 4),
                "price": round(price, 4),
                "gain": round(gain, 2),
                "gain_percent": round((price / lot.cost_basis_per_share - 1) * 100, 2) if lot.cost_basis_per_share else None,
                "term": None if matures is None else "long" if long_term else "short",
                "days_to_long_term": (matures - as_of).days if matures is not None and not long_term else None,
            }
        )
        totals["gain" if gain >= 0 else "loss"] += gain
        if gain >= 0:
            continue
        row = losses.setdefault(
            lot.symbol,
            {"symbol": lot.symbol, "name": position.company_name, "quantity": 0.0, "loss": 0.0, "short_term_loss": 0.0},
        )
        row["quantity"] += lot.quantity
        row["loss"] += gain
        if matures is not None and not long_term:
            row["short_term_loss"] += gain

    harvest = []
    for row in sorted(losses.values(), key=lambda item: item["loss"]):
        bought = last_buy.get(row["symbol"].upper())
        blocked = bought is not None and (as_of - bought).days <= REPURCHASE_WINDOW_DAYS
        harvest.append(
            {
                **row,
                "quantity": round(row["quantity"], 6),
                "loss": round(row["loss"], 2),
                "short_term_loss": round(row["short_term_loss"], 2) if jurisdiction == "US" else None,
                "last_purchase": bought.isoformat() if bought else None,
                "recently_bought": blocked,
                "clear_from": (bought + timedelta(days=REPURCHASE_WINDOW_DAYS + 1)).isoformat() if blocked and bought else None,
                "do_not_rebuy_before": (as_of + timedelta(days=REPURCHASE_WINDOW_DAYS + 1)).isoformat(),
            }
        )
    return {
        "account_id": account_id,
        "account_name": account_name,
        "jurisdiction": jurisdiction,
        "currency": currency,
        "as_of": as_of.isoformat(),
        "years": years,
        "lots": sorted(lots, key=lambda row: (row["symbol"], row["acquired"] or "")),
        "harvest": harvest,
        "unrealized_gain": round(totals["gain"], 2),
        "unrealized_loss": round(totals["loss"], 2),
        "unmatched_sell_quantity": current.unmatched_sell_quantity,
        "unpriced_symbols": sorted(unpriced),
        "wash_sale_adjustments": current.data_quality.get("wash_sale_adjustments")
        or current.data_quality.get("superficial_loss_adjustments"),
        "methodology": current.methodology,
    }
