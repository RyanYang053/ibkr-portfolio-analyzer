"""Market data for the analytics: public quotes in normal use, synthetic data in demo mode."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from threading import Lock
from typing import Any
from urllib.parse import quote

from app.core.config import settings

HISTORY_TTL_SECONDS = 30 * 60
FAILURE_TTL_SECONDS = 60
MIN_HISTORY_DAYS = 800
# One page asks for the same series several times (risk, benchmark, factors), so each symbol
# is downloaded once and sliced. Failures are remembered briefly, which keeps the app
# responsive without a connection.
_history_cache: dict[str, tuple[float, date, list[dict[str, Any]]]] = {}
_history_failures: dict[str, float] = {}
_history_lock = Lock()
_history_gates: dict[str, Lock] = {}


def _live_history(symbol: str, start_date: date) -> list[dict[str, Any]]:
    now = time.monotonic()
    with _history_lock:
        cached = _history_cache.get(symbol)
        if cached and cached[0] > now and cached[1] <= start_date:
            return cached[2]
        if _history_failures.get(symbol, 0.0) > now:
            raise RuntimeError(f"Live price history unavailable for {symbol}")
        gate = _history_gates.setdefault(symbol, Lock())
    with gate:
        # Another request may have fetched it while this one waited.
        with _history_lock:
            cached = _history_cache.get(symbol)
            if cached and cached[0] > now and cached[1] <= start_date:
                return cached[2]
            if _history_failures.get(symbol, 0.0) > now:
                raise RuntimeError(f"Live price history unavailable for {symbol}")
        return _fetch_history(symbol, start_date)


def _fetch_history(symbol: str, start_date: date) -> list[dict[str, Any]]:
    first = min(start_date, date.today() - timedelta(days=MIN_HISTORY_DAYS))
    try:
        rows = _download_history(symbol, first)
    except Exception as exc:
        with _history_lock:
            _history_failures[symbol] = time.monotonic() + FAILURE_TTL_SECONDS
        raise RuntimeError(f"Live price history unavailable for {symbol}") from exc
    with _history_lock:
        _history_cache[symbol] = (time.monotonic() + HISTORY_TTL_SECONDS, first, rows)
        _history_failures.pop(symbol, None)
    return rows


def _download_history(symbol: str, start_date: date) -> list[dict[str, Any]]:
    from app.services.market_data.http_client import request_with_retry
    from app.services.market_data.symbols import quote_unit

    begin = int(datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc).timestamp())
    finish = int(datetime.now(timezone.utc).timestamp()) + 86_400
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}"
        f"?period1={begin}&period2={finish}&interval=1d"
    )
    result = request_with_retry(url, timeout=5.0).json()["chart"]["result"][0]
    # Bars are stamped at the exchange's opening time; its offset gives the local date.
    meta = result.get("meta", {})
    offset = int(meta.get("gmtoffset") or 0)
    unit = quote_unit(meta.get("currency"))
    stamps = result["timestamp"]
    bars = result["indicators"]["quote"][0]
    adjusted = (result["indicators"].get("adjclose") or [{}])[0].get("adjclose") or [None] * len(stamps)

    def column(name: str) -> list[float | None]:
        values = bars.get(name) or [None] * len(stamps)
        scale = 1.0 if name == "volume" else unit
        return [float(value) * scale if value is not None else None for value in values]

    rows = [
        {
            "date": datetime.fromtimestamp(stamp + offset, tz=timezone.utc).date().isoformat(),
            "close": close,
            "adjclose": float(adjusted_close) * unit if adjusted_close is not None else None,
            "volume": volume,
            "high": high,
            "low": low,
        }
        for stamp, close, adjusted_close, volume, high, low in zip(
            stamps, column("close"), adjusted, column("volume"), column("high"), column("low"), strict=False
        )
        if close is not None
    ]
    if not rows:
        raise RuntimeError(f"No prices returned for {symbol}")
    return rows


def synthetic_data_enabled() -> bool:
    return settings.broker_mode == "mock_ibkr_readonly" or settings.allow_synthetic_market_data


class MarketDataProvider:
    """``allow_mock=True`` serves only the synthetic demo market and never touches the network."""

    def __init__(self, allow_mock: bool | None = None) -> None:
        self.allow_mock = synthetic_data_enabled() if allow_mock is None else allow_mock

    def get_latest_price(self, symbol: str) -> float:
        if self.allow_mock:
            from app.services.demo.market import close_on, last_session

            price = close_on(symbol, last_session())
            if price is None:
                raise KeyError(f"No demo price for {symbol.upper()}")
            return price

        import httpx

        from app.services.market_data.symbols import quote_unit

        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol.upper()}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        try:
            with httpx.Client() as client:
                response = client.get(url, headers=headers, timeout=3.0)
                if response.status_code == 200:
                    meta = response.json()["chart"]["result"][0]["meta"]
                    if meta.get("regularMarketPrice") is not None:
                        return float(meta["regularMarketPrice"]) * quote_unit(meta.get("currency"))
        except Exception as exc:
            raise RuntimeError(f"Live market price unavailable for {symbol.upper()}") from exc

        raise RuntimeError(f"Live market price unavailable for {symbol.upper()}")

    def get_historical_prices(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
        total_return: bool = False,
    ) -> list[dict[str, float | str]]:
        if not self.allow_mock:
            rows = _live_history(symbol.upper(), start_date)
            series = "adjclose" if total_return and any(row["adjclose"] is not None for row in rows) else "close"
            source = "live_yahoo_adjclose" if series == "adjclose" else "live_yahoo_finance"
            start, end = start_date.isoformat(), end_date.isoformat()
            prices: list[dict[str, float | str]] = []
            for row in rows:
                value = row[series]
                if value is None or not start <= str(row["date"]) <= end:
                    continue
                extras = {name: row[name] for name in ("volume", "high", "low") if row[name] is not None}
                prices.append({"date": row["date"], "close": value, "source": source, **extras})
            if not prices:
                raise RuntimeError(f"Live price history unavailable for {symbol.upper()}")
            return prices

        from app.services.demo.market import price_history

        return price_history(symbol, start_date, end_date, total_return=total_return)

    def get_recent_news(self, symbol: str) -> list[dict[str, Any]]:
        if not self.allow_mock:
            import httpx
            url = f"https://query1.finance.yahoo.com/v1/finance/search?q={symbol.upper()}"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
            try:
                with httpx.Client() as client:
                    response = client.get(url, headers=headers, timeout=5.0)
                    if response.status_code == 200:
                        data = response.json()
                        news_items = data.get("news", [])
                        parsed_news = []
                        for item in news_items:
                            parsed_news.append({
                                "symbol": symbol.upper(),
                                "title": item.get("title", ""),
                                "summary": item.get("publisher", ""),
                                "link": item.get("link", ""),
                                "providerPublishTime": item.get("providerPublishTime", 0),
                                "source": item.get("publisher", "yahoo_finance")
                            })
                        if parsed_news:
                            return parsed_news
            except Exception as exc:
                raise RuntimeError(f"Live news unavailable for {symbol.upper()}") from exc
            raise RuntimeError(f"Live news unavailable for {symbol.upper()}")

        from app.services.demo.content import demo_news

        return demo_news(symbol)

    def get_chart_data(self, symbol: str, range_str: str = "1y", interval_str: str = "1d") -> list[dict[str, float | str]]:
        if not self.allow_mock:
            import httpx
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol.upper()}?range={range_str}&interval={interval_str}"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
            try:
                with httpx.Client() as client:
                    response = client.get(url, headers=headers, timeout=5.0)
                    if response.status_code == 200:
                        data = response.json()
                        result = data["chart"]["result"][0]
                        timestamps = result.get("timestamp", [])
                        indicators = result.get("indicators", {})
                        quote = indicators.get("quote", [{}])[0]
                        closes = quote.get("close", [])
                        opens = quote.get("open", [])
                        highs = quote.get("high", [])
                        lows = quote.get("low", [])
                        
                        prices = []
                        from datetime import datetime, timezone
                        for ts, close, open_p, high, low in zip(timestamps, closes, opens, highs, lows, strict=False):
                            # Yahoo often nulls open/high/low on some sessions; keep close-only bars.
                            if close is None:
                                continue
                            date_str = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
                            row: dict[str, float | str] = {
                                "date": date_str,
                                "close": float(close),
                                "source": "live_yahoo_finance",
                            }
                            if open_p is not None:
                                row["open"] = float(open_p)
                            if high is not None:
                                row["high"] = float(high)
                            if low is not None:
                                row["low"] = float(low)
                            prices.append(row)
                        if prices:
                            return prices
            except Exception as exc:
                raise RuntimeError(f"Live chart data unavailable for {symbol.upper()}") from exc
            raise RuntimeError(f"Live chart data unavailable for {symbol.upper()}")

        from app.services.demo.market import intraday_chart, last_session, price_history

        if range_str == "1d":
            return intraday_chart(symbol)
        end = last_session()
        spans = {"5d": 7, "1mo": 31, "3mo": 92, "6mo": 183, "ytd": (end - date(end.year - 1, 12, 31)).days, "1y": 366,
                 "2y": 731, "5y": 1827, "max": 3650}
        return price_history(symbol, end - timedelta(days=spans.get(range_str, 366)), end)
