"""Market data for the analytics: public quotes in normal use, synthetic data in demo mode."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.core.config import settings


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
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol.upper()}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        try:
            with httpx.Client() as client:
                response = client.get(url, headers=headers, timeout=3.0)
                if response.status_code == 200:
                    price = response.json()["chart"]["result"][0]["meta"].get("regularMarketPrice")
                    if price is not None:
                        return float(price)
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
            from datetime import datetime, timezone

            from app.services.market_data.http_client import filter_rows_by_date, request_with_retry

            period1 = int(datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc).timestamp())
            period2 = int(
                datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc).timestamp()
            )
            url = (
                f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol.upper()}"
                f"?period1={period1}&period2={period2}&interval=1d"
            )
            try:
                response = request_with_retry(url, timeout=5.0)
                data = response.json()
                result = data["chart"]["result"][0]
                timestamps = result["timestamp"]
                indicators = result.get("indicators", {})
                adj = indicators.get("adjclose", [{}])[0].get("adjclose", [])
                closes = indicators.get("quote", [{}])[0].get("close", [])
                series = adj if total_return and any(value is not None for value in adj) else closes
                label = "live_yahoo_adjclose" if series is adj else "live_yahoo_finance"
                quote = indicators.get("quote", [{}])[0]
                volumes = quote.get("volume", [])
                highs = quote.get("high", [])
                lows = quote.get("low", [])

                prices = []
                for ts, close, volume, high, low in zip(timestamps, series, volumes, highs, lows, strict=False):
                    if close is not None:
                        date_str = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
                        row = {"date": date_str, "close": float(close), "source": label}
                        if volume is not None:
                            row["volume"] = float(volume)
                        if high is not None:
                            row["high"] = float(high)
                        if low is not None:
                            row["low"] = float(low)
                        prices.append(row)
                if prices:
                    return filter_rows_by_date(prices, start_date, end_date)
            except Exception as exc:
                raise RuntimeError(f"Live price history unavailable for {symbol.upper()}") from exc
            raise RuntimeError(f"Live price history unavailable for {symbol.upper()}")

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
