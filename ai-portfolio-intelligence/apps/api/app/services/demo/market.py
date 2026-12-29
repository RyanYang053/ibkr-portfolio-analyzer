"""A deterministic synthetic market for demo mode.

Every demo figure traces back to the prices generated here, so the demo needs no network,
no API key and no recorded market data. Prices follow a small factor model (one market
factor, sector factors, stock-specific noise, clustered volatility), which gives the risk
engine realistic inputs: betas differ, correlations are plausible and drawdowns happen.

The random stream is keyed by symbol and session index from a fixed first session. The
same day therefore always has the same price, and tomorrow only appends to history.

All prices are fictional, including those of real tickers.
"""

from __future__ import annotations

import math
import random
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from app.core.cache import shared_cache

DEMO_SOURCE = "mock_market_data"
EPOCH = date(2023, 1, 3)
_SEED = "portfolio-analyzer-demo-4"


@dataclass(frozen=True)
class SecurityModel:
    price: float  # opening price on EPOCH
    beta: float
    noise: float  # annualised stock-specific volatility
    drift: float = 0.0  # annual return beyond beta
    sector: str | None = None
    dividend_yield: float = 0.0
    dividend_month: int = 3  # first month of the quarterly cycle


MODELS: dict[str, SecurityModel] = {
    # Broad funds
    "SPY": SecurityModel(382.0, 1.00, 0.004, 0.000, None, 0.013, 3),
    "QQQ": SecurityModel(266.0, 1.18, 0.055, 0.030, "Technology", 0.006, 3),
    "VTI": SecurityModel(191.0, 1.01, 0.012, -0.004, None, 0.014, 3),
    "SCHD": SecurityModel(25.4, 0.74, 0.060, -0.020, "Consumer Defensive", 0.034, 3),
    "TLT": SecurityModel(100.0, -0.12, 0.130, -0.020, None, 0.038, 1),
    "GLD": SecurityModel(170.0, 0.05, 0.140, 0.060, None, 0.0),
    "SOXX": SecurityModel(116.0, 1.55, 0.170, 0.070, "Technology", 0.007, 3),
    # US shares
    "AAPL": SecurityModel(125.0, 1.12, 0.170, 0.020, "Technology", 0.005, 2),
    "MSFT": SecurityModel(239.0, 1.08, 0.150, 0.040, "Technology", 0.008, 3),
    "NVDA": SecurityModel(28.0, 1.75, 0.330, 0.260, "Technology", 0.0003, 3),
    "GOOGL": SecurityModel(89.0, 1.10, 0.190, 0.050, "Communication Services", 0.004, 3),
    "META": SecurityModel(124.0, 1.28, 0.260, 0.110, "Communication Services", 0.004, 3),
    "AMZN": SecurityModel(85.0, 1.24, 0.220, 0.050, "Consumer Cyclical"),
    "JPM": SecurityModel(135.0, 1.02, 0.150, 0.050, "Financials", 0.023, 1),
    "COST": SecurityModel(453.0, 0.82, 0.140, 0.060, "Consumer Defensive", 0.006, 2),
    "UNH": SecurityModel(518.0, 0.55, 0.200, -0.060, "Healthcare", 0.016, 3),
    "KO": SecurityModel(63.0, 0.48, 0.100, -0.010, "Consumer Defensive", 0.030, 1),
    "XOM": SecurityModel(106.0, 0.78, 0.190, -0.020, "Energy", 0.034, 3),
    "NKE": SecurityModel(118.0, 1.05, 0.230, -0.240, "Consumer Cyclical", 0.018, 1),
    "IONQ": SecurityModel(3.4, 2.10, 0.780, 0.150, "Technology"),
    # Canadian shares, quoted in CAD
    "RY": SecurityModel(128.0, 0.78, 0.110, 0.010, "Financials", 0.040, 2),
    "ENB": SecurityModel(53.0, 0.62, 0.120, -0.010, "Energy", 0.066, 3),
    "SHOP": SecurityModel(47.0, 1.75, 0.380, 0.140, "Technology"),
    "CNR": SecurityModel(161.0, 0.72, 0.120, -0.040, "Industrials", 0.020, 3),
    "XIU": SecurityModel(29.6, 0.80, 0.050, -0.010, None, 0.030, 3),
    # Factor and sector proxies used by the risk engine
    "VLUE": SecurityModel(91.0, 0.95, 0.080, -0.030, "Financials"),
    "MTUM": SecurityModel(146.0, 1.08, 0.090, 0.010, "Technology"),
    "USMV": SecurityModel(72.0, 0.70, 0.040, -0.010, "Consumer Defensive"),
    "QUAL": SecurityModel(114.0, 1.02, 0.030, 0.005, "Technology"),
    "IWM": SecurityModel(174.0, 1.15, 0.090, -0.040, "Industrials"),
    "XLK": SecurityModel(124.0, 1.20, 0.040, 0.030, "Technology"),
    "XLF": SecurityModel(34.0, 1.00, 0.050, 0.010, "Financials"),
    "XLY": SecurityModel(129.0, 1.18, 0.060, 0.000, "Consumer Cyclical"),
    "XLP": SecurityModel(74.0, 0.55, 0.040, -0.030, "Consumer Defensive"),
    "XLC": SecurityModel(48.0, 1.08, 0.060, 0.030, "Communication Services"),
    "XLV": SecurityModel(136.0, 0.65, 0.050, -0.040, "Healthcare"),
    "XLE": SecurityModel(87.0, 0.80, 0.090, -0.040, "Energy"),
    "XLI": SecurityModel(98.0, 1.00, 0.040, 0.000, "Industrials"),
    "XLU": SecurityModel(71.0, 0.50, 0.060, -0.020, "Utilities"),
    "XLRE": SecurityModel(37.0, 0.90, 0.060, -0.050, "Real Estate"),
    "XLB": SecurityModel(78.0, 0.95, 0.060, -0.030, "Basic Materials"),
}

_SECTOR_VOLATILITY = {
    "Technology": 0.09,
    "Communication Services": 0.08,
    "Consumer Cyclical": 0.08,
    "Consumer Defensive": 0.06,
    "Financials": 0.08,
    "Healthcare": 0.08,
    "Energy": 0.14,
    "Industrials": 0.06,
    "Utilities": 0.09,
    "Real Estate": 0.09,
    "Basic Materials": 0.08,
}
# Market sell-offs as (first session, length, total return), spread evenly and followed by
# the model's normal drift. They keep drawdown and tail metrics from being trivial.
_SELL_OFFS = ((135, 52, -0.070), (395, 15, -0.050), (548, 34, -0.130), (800, 22, -0.050), (925, 24, -0.060))
_MARKET_DRIFT = 0.250
_MARKET_VOLATILITY = 0.120

# USD per 1 unit of currency, long-run level and annualised volatility.
_FX_MODELS = {
    "CAD": (0.735, 0.045),
    "EUR": (1.085, 0.060),
    "GBP": (1.270, 0.060),
    "CHF": (1.130, 0.060),
    "JPY": (0.0067, 0.080),
    "HKD": (0.128, 0.002),
    "AUD": (0.655, 0.080),
}


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (nth - 1))


def _good_friday(year: int) -> date:
    """Two days before Easter Sunday (Gauss's algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(year, f // 31, f % 31 + 1) - timedelta(days=2)


@shared_cache(maxsize=64)
def _holidays(year: int) -> frozenset[date]:
    """New York holidays. Kept here so the demo is identical with every version of the calendar library."""

    def observed(day: date) -> date:
        return day + timedelta(days={5: -1, 6: 1}.get(day.weekday(), 0))

    days = {
        _nth_weekday(year, 1, 0, 3),
        _nth_weekday(year, 2, 0, 3),
        _good_friday(year),
        _nth_weekday(year, 6, 0, 1) - timedelta(days=7),
        observed(date(year, 6, 19)),
        observed(date(year, 7, 4)),
        _nth_weekday(year, 9, 0, 1),
        _nth_weekday(year, 11, 3, 4),
        observed(date(year, 12, 25)),
        date(2025, 1, 9),  # day of mourning
    }
    # A New Year's Day on Saturday is not observed on the Friday before.
    if date(year, 1, 1).weekday() != 5:
        days.add(observed(date(year, 1, 1)))
    return frozenset(days)


def is_session(day: date) -> bool:
    return day.weekday() < 5 and day not in _holidays(day.year)


def last_session(today: date | None = None) -> date:
    """The most recent completed trading session."""
    now = datetime.now(timezone.utc)
    day = today or now.date()
    if today is None and now.hour < 21:
        day -= timedelta(days=1)
    while not is_session(day):
        day -= timedelta(days=1)
    return day


@shared_cache(maxsize=4)
def _sessions_through(end: date) -> tuple[date, ...]:
    days: list[date] = []
    day = EPOCH
    while day <= end:
        if is_session(day):
            days.append(day)
        day += timedelta(days=1)
    return tuple(days)


def sessions() -> tuple[date, ...]:
    return _sessions_through(last_session())


def _stream(name: str, count: int) -> list[float]:
    """Standard normal draws whose average is zero over each 252-session block.

    Removing the block mean keeps a year's return close to its model parameters instead
    of to luck. A block is generated whole, so later sessions never change earlier ones.
    """
    generator = random.Random(f"{_SEED}:{name}")
    values: list[float] = []
    while len(values) < count:
        block = [generator.gauss(0.0, 1.0) for _ in range(252)]
        mean = sum(block) / len(block)
        values.extend(value - mean for value in block)
    return values[:count]


@shared_cache(maxsize=2)
def _market_returns(count: int) -> tuple[float, ...]:
    shocks = _stream("market", count)
    daily_volatility = _MARKET_VOLATILITY / math.sqrt(252)
    variance_ratio = 1.0
    returns: list[float] = []
    for index, shock in enumerate(shocks):
        # GARCH(1,1) in units of long-run variance: calm and turbulent stretches cluster.
        move = math.sqrt(variance_ratio) * shock
        value = _MARKET_DRIFT / 252 + daily_volatility * move
        variance_ratio = 0.06 + 0.10 * move * move + 0.84 * variance_ratio
        for start, length, total in _SELL_OFFS:
            if start <= index < start + length:
                value += math.log1p(total) / length - _MARKET_DRIFT / 252
        returns.append(value)
    return tuple(returns)


@shared_cache(maxsize=32)
def _sector_returns(sector: str, count: int) -> tuple[float, ...]:
    scale = _SECTOR_VOLATILITY.get(sector, 0.07) / math.sqrt(252)
    return tuple(scale * value for value in _stream(f"sector:{sector}", count))


def model_for(symbol: str) -> SecurityModel | None:
    """The model for a symbol, derived from reference data when it is not a named one."""
    from app.services.market_data.symbols import bare_symbol

    known = MODELS.get(symbol) or MODELS.get(bare_symbol(symbol))
    if known is not None:
        return known
    from app.services.broker.securities import classify_security

    info = classify_security(symbol)
    if info["sector"] == "Unknown":
        return None
    generator = random.Random(f"{_SEED}:model:{symbol}")
    if info["sector"] == "Fixed Income":
        return SecurityModel(round(generator.uniform(40, 110), 2), 0.05, 0.05, -0.05, None, 0.035)
    if info["is_etf"]:
        sector = info["sector"] if info["sector"] in _SECTOR_VOLATILITY else None
        return SecurityModel(round(generator.uniform(30, 220), 2), generator.uniform(0.8, 1.2), 0.06, -0.02, sector, 0.015)
    return SecurityModel(
        round(generator.uniform(25, 320), 2),
        generator.uniform(0.6, 1.5),
        generator.uniform(0.15, 0.35),
        generator.uniform(-0.10, 0.08),
        info["sector"] if info["sector"] in _SECTOR_VOLATILITY else None,
        round(generator.choice([0.0, 0.01, 0.02, 0.03]), 3),
    )


@shared_cache(maxsize=256)
def _price_path(symbol: str, count: int) -> tuple[float, ...] | None:
    """Split-adjusted closes, one per session."""
    model = model_for(symbol)
    if model is None:
        return None
    market = _market_returns(count)
    sector = _sector_returns(model.sector, count) if model.sector else (0.0,) * count
    from app.services.market_data.symbols import bare_symbol

    noise = _stream(f"stock:{bare_symbol(symbol)}", count)
    step = model.noise / math.sqrt(252)
    # A low-beta share still earns the cash rate on the part not exposed to the market.
    yearly = model.drift + 0.04 * (1.0 - model.beta) - 0.5 * model.noise**2 - model.dividend_yield
    level = math.log(model.price)
    path: list[float] = []
    for index in range(count):
        if index:
            level += model.beta * market[index] + sector[index] + yearly / 252 + step * noise[index]
        path.append(math.exp(level))
    return tuple(path)


def close_on(symbol: str, day: date) -> float | None:
    """Closing price on ``day``, or on the last session before it."""
    days = sessions()
    index = bisect_right(days, day) - 1
    path = _price_path(symbol.upper(), len(days))
    if path is None or index < 0:
        return None
    return round(path[index], 2)


def dividend_sessions(symbol: str) -> list[tuple[date, float]]:
    """Ex-dividend sessions with the cash amount per share."""
    model = model_for(symbol.upper())
    if model is None or model.dividend_yield <= 0:
        return []
    days = sessions()
    path = _price_path(symbol.upper(), len(days)) or ()
    months = {(model.dividend_month - 1 + 3 * step) % 12 + 1 for step in range(4)}
    found: list[tuple[date, float]] = []
    seen: set[tuple[int, int]] = set()
    for index, day in enumerate(days):
        key = (day.year, day.month)
        if day.month in months and day.day >= 14 and key not in seen:
            seen.add(key)
            found.append((day, round(path[index] * model.dividend_yield / 4, 4)))
    return found


def price_history(symbol: str, start: date, end: date, *, total_return: bool = False) -> list[dict[str, float | str]]:
    """Daily bars between two dates. Raises ``KeyError`` for symbols the demo does not know."""
    name = symbol.upper()
    days = sessions()
    path = _price_path(name, len(days))
    if path is None:
        raise KeyError(f"No demo history for {name}")
    factors = [1.0] * len(days)
    if total_return:
        # Reinvest dividends the way an adjusted-close series does.
        paid = dict(dividend_sessions(name))
        running = 1.0
        for index, day in enumerate(days):
            running *= 1.0 + paid.get(day, 0.0) / path[index]
            factors[index] = running
        factors = [value / running for value in factors]
    wiggle = random.Random(f"{_SEED}:bars:{name}")
    rows: list[dict[str, float | str]] = []
    for index, day in enumerate(days):
        close = path[index] * factors[index]
        previous = path[index - 1] * factors[index - 1] if index else close
        gap, up, down, turnover = (wiggle.random() for _ in range(4))
        opening = previous + (close - previous) * gap * 0.6
        spread = max(abs(close - previous), close * 0.004)
        if start <= day <= end:
            rows.append(
                {
                    "date": day.isoformat(),
                    "open": round(opening, 4),
                    "high": round(max(opening, close) + spread * up * 0.6, 4),
                    "low": round(min(opening, close) - spread * down * 0.6, 4),
                    "close": round(close, 4),
                    "volume": round((2.0e8 / path[index]) * (0.6 + 0.8 * turnover) * (1 + 8 * abs(close / previous - 1))),
                    "source": DEMO_SOURCE,
                }
            )
    return rows


def intraday_chart(symbol: str) -> list[dict[str, float | str]]:
    """Five-minute bars for the latest session, bridging the previous close to the close."""
    name = symbol.upper()
    days = sessions()
    path = _price_path(name, len(days))
    if path is None or len(days) < 2:
        raise KeyError(f"No demo chart for {name}")
    start, end = path[-2], path[-1]
    generator = random.Random(f"{_SEED}:intraday:{name}:{days[-1]}")
    steps = 78
    walk = [0.0]
    for _ in range(steps):
        walk.append(walk[-1] + generator.gauss(0.0, 1.0))
    scale = start * 0.0009
    opening = datetime(days[-1].year, days[-1].month, days[-1].day, 14, 30, tzinfo=timezone.utc)
    rows: list[dict[str, float | str]] = []
    previous = start
    for index in range(steps + 1):
        share = index / steps
        close = start + (end - start) * share + scale * (walk[index] - share * walk[-1])
        rows.append(
            {
                "date": (opening + timedelta(minutes=5 * index)).isoformat(),
                "open": round(previous, 2),
                "high": round(max(previous, close) * 1.0004, 2),
                "low": round(min(previous, close) * 0.9996, 2),
                "close": round(close, 2),
                "volume": round(2.0e6 / start * (0.5 + generator.random())),
                "source": DEMO_SOURCE,
            }
        )
        previous = close
    return rows


@shared_cache(maxsize=16)
def _usd_path(currency: str, count: int) -> tuple[float, ...]:
    level, volatility = _FX_MODELS[currency]
    step = volatility / math.sqrt(252)
    gap = 0.0
    path: list[float] = []
    for shock in _stream(f"fx:{currency}", count):
        gap = 0.995 * gap + step * shock  # pulled gently back to its long-run level
        path.append(level * math.exp(gap))
    return tuple(path)


def demo_fx_rate(from_currency: str, to_currency: str, day: date) -> float:
    """Units of ``to_currency`` per unit of ``from_currency``."""
    source, target = from_currency.upper(), to_currency.upper()
    if source == target:
        return 1.0
    days = sessions()
    index = max(bisect_right(days, day) - 1, 0)

    def in_usd(currency: str) -> float:
        if currency == "USD":
            return 1.0
        if currency not in _FX_MODELS:
            raise RuntimeError(f"Demo mode has no {currency} exchange rate")
        return _usd_path(currency, len(days))[index]

    return round(in_usd(source) / in_usd(target), 6)
