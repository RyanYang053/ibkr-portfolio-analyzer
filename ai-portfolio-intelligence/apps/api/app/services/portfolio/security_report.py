"""Everything the app knows about one security, held or not."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any, Callable

from app.schemas.domain import Position, Transaction
from app.services.market_data.symbols import market_symbol, position_market_symbol
from app.services.portfolio.trade_report import closed_trades

HISTORY_DAYS = 3 * 366


def build_security_report(
    symbol: str,
    positions: list[Position],
    transactions: list[Transaction],
    base_currency: str,
    fx_resolver: Callable[..., float],
    *,
    allow_mock: bool,
    user_id: str,
    as_of: date,
) -> dict[str, Any]:
    from app.services.ai.thesis_tracker import get_thesis
    from app.services.broker.securities import classify_security
    from app.services.fundamentals.provider import FundamentalProvider
    from app.services.market_data.provider import MarketDataProvider
    from app.services.technicals.indicators import calculate_technical_indicators

    position = next(iter(positions), None)
    quoted = position_market_symbol(position) if position else market_symbol(symbol)
    if position and position.trading_currency:
        quoted = market_symbol(position.symbol, position.trading_currency, position.exchange)
    market = MarketDataProvider(allow_mock=allow_mock)
    loaders: dict[str, Callable[[], Any]] = {
        "prices": lambda: market.get_historical_prices(quoted, as_of - timedelta(days=HISTORY_DAYS), as_of),
        "fundamentals": lambda: FundamentalProvider(allow_mock=allow_mock).get_fundamentals(quoted),
        "news": lambda: market.get_recent_news(quoted)[:8],
    }

    def attempt(load: Callable[[], Any]) -> Any:
        try:
            return load()
        except Exception:  # noqa: BLE001 - each source is optional and shown as missing
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        loaded = dict(zip(loaders, pool.map(attempt, loaders.values()), strict=True))
    prices: list[dict[str, Any]] = [
        {"date": str(row["date"]), "close": round(float(row["close"]), 4)} for row in loaded["prices"] or [] if row.get("close")
    ]
    technicals = None
    if len(prices) >= 252:
        technicals = attempt(lambda: calculate_technical_indicators(symbol, [row["close"] for row in prices], as_of=as_of))
    details = classify_security(
        symbol,
        currency=position.trading_currency or position.currency if position else "USD",
        exchange=position.exchange if position else "",
    )
    own = [txn for txn in transactions if txn.symbol.upper() == symbol.upper()]
    note = get_thesis(symbol, user_id=user_id)
    return {
        "symbol": symbol.upper(),
        "name": position.company_name if position else details.get("company_name") or symbol.upper(),
        "sector": position.sector if position else details.get("sector"),
        "industry": position.industry if position else details.get("industry"),
        "exchange": position.exchange if position else None,
        "price_currency": (position.trading_currency or position.currency) if position else None,
        "base_currency": base_currency,
        "held": position is not None,
        "position": position,
        "prices": prices,
        # Ledger prices are as traded; market history is split-adjusted, so splits are listed.
        "trades": [
            {
                "date": txn.trade_date.isoformat(),
                "action": txn.action,
                "quantity": txn.quantity,
                "price": txn.price,
                "currency": txn.currency,
            }
            for txn in own
            if txn.action in {"buy", "sell"}
        ],
        "splits": [
            {"date": txn.trade_date.isoformat(), "description": txn.description} for txn in own if txn.action == "corporate_action"
        ],
        "dividends": [
            {
                "date": txn.trade_date.isoformat(),
                "amount": round(abs(float(txn.amount)) if txn.amount is not None else txn.quantity * txn.price, 2),
                "currency": txn.currency,
            }
            for txn in sorted(own, key=lambda item: item.trade_date, reverse=True)
            if txn.action == "dividend"
        ],
        "closed_trades": closed_trades(own, base_currency, fx_resolver),
        "technicals": technicals,
        "fundamentals": loaded["fundamentals"],
        "news": loaded["news"] or [],
        "note": note["thesis"] if note["updated_at"] else "",
        "note_updated_at": note["updated_at"],
    }
