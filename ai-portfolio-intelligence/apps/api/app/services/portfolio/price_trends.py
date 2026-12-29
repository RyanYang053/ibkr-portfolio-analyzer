"""Recent price moves of the holdings, for sparklines and movers."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any, Callable

from app.schemas.domain import Position
from app.services.market_data.symbols import market_symbol

POINTS = 48


def _change(closes: list[tuple[str, float]], since: str) -> float | None:
    """Percent change from the last close on or before ``since``."""
    earlier = [value for day, value in closes if day <= since]
    return round((closes[-1][1] / earlier[-1] - 1.0) * 100.0, 2) if earlier and earlier[-1] > 0 else None


def _trend(closes: list[tuple[str, float]]) -> dict[str, Any]:
    last_day = date.fromisoformat(closes[-1][0])
    values = [value for _, value in closes]
    half_year = [value for day, value in closes if day >= (last_day - timedelta(days=182)).isoformat()]
    step = max(1, len(half_year) // POINTS)
    year = [value for day, value in closes if day >= (last_day - timedelta(days=365)).isoformat()]
    return {
        "as_of": closes[-1][0],
        "change_1d": round((values[-1] / values[-2] - 1.0) * 100.0, 2) if len(values) > 1 and values[-2] > 0 else None,
        "change_1m": _change(closes, (last_day - timedelta(days=30)).isoformat()),
        "change_1y": _change(closes, (last_day - timedelta(days=365)).isoformat()),
        "below_high_percent": round((1.0 - values[-1] / max(year)) * 100.0, 2),
        # Counted from the end so the latest close is always included.
        "closes": [round(value, 4) for value in reversed(half_year[::-1][::step])],
    }


History = Callable[[str, date, date], list[dict[str, Any]]]


def build_price_trends(positions: list[Position], history: History, *, as_of: date) -> dict[str, Any]:
    listed = [
        (position.symbol, position.con_id, _quoted(position))
        for position in positions
        if position.asset_class.upper() not in {"OPT", "FOP", "CASH", "FUT"}
    ]
    return load_trends(listed, history, as_of=as_of)


def _quoted(position: Position) -> str:
    return market_symbol(position.symbol, position.trading_currency or position.currency, position.exchange)


def load_trends(listed: list[tuple[str, int | None, str]], history: History, *, as_of: date) -> dict[str, Any]:
    """``listed`` holds (symbol, contract id, quote-service symbol)."""

    def load(item: tuple[str, int | None, str]) -> dict[str, Any] | None:
        symbol, con_id, quoted = item
        try:
            rows = history(quoted, as_of - timedelta(days=372), as_of)
        except (RuntimeError, KeyError, ValueError):
            return None
        closes = [(str(row["date"]), float(row["close"])) for row in rows if row.get("close")]
        if len(closes) < 2:
            return None
        return {"symbol": symbol, "con_id": con_id, "price": closes[-1][1], **_trend(closes)}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(load, listed))
    return {
        "trends": [row for row in results if row is not None],
        "unavailable": sorted(item[0] for item, row in zip(listed, results, strict=True) if row is None),
    }
