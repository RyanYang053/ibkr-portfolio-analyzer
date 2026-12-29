"""Chart-ready performance report for one account or all of them together.

Everything here is derived from two inputs that can be checked against the broker: the
daily net asset values and the transaction ledger. Returns come from the same engine as
``/portfolio/performance``; this module slices them into the views people read.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from statistics import fmean, stdev
from typing import Any, Callable

from app.schemas.domain import Transaction
from app.services.portfolio.performance_returns import calculate_performance_returns, calculate_xirr
from app.services.portfolio.pnl_tracker import PortfolioPnLSnapshot
from app.services.risk.extended_metrics import drawdown_series

TRADING_DAYS = 252
PERIODS = ("1m", "3m", "6m", "ytd", "1y", "3y", "all")
MIN_ANNUALIZED_DAYS = 365
MIN_RATIO_RETURNS = 60


def period_start(period: str, last: date, first: date) -> date:
    """The day whose closing value opens the period."""
    if period == "ytd":
        start = date(last.year - 1, 12, 31)
    elif period in {"1m", "3m", "6m"}:
        months = int(period[0])
        year, month = last.year, last.month - months
        if month < 1:
            year, month = year - 1, month + 12
        start = _clamped(year, month, last.day)
    elif period in {"1y", "3y"}:
        start = _clamped(last.year - int(period[0]), last.month, last.day)
    else:
        start = first
    return max(start, first)


def _clamped(year: int, month: int, day: int) -> date:
    while True:
        try:
            return date(year, month, day)
        except ValueError:
            day -= 1


def build_performance_report(
    account_id: str,
    history: list[PortfolioPnLSnapshot],
    transactions: list[Transaction],
    base_currency: str,
    fx_resolver: Callable[..., float],
    *,
    period: str = "all",
    benchmark: str = "SPY",
    allow_mock: bool = False,
    risk_free_annual: float = 0.0,
    broker_check: dict[str, Any] | None = None,
) -> dict[str, Any]:
    measured = calculate_performance_returns(account_id, history, base_currency, fx_resolver, allow_mock=allow_mock)
    rows = [dict(row) for row in measured.daily_returns]
    report: dict[str, Any] = {
        "account_id": account_id,
        "currency": base_currency,
        "period": period,
        "benchmark": benchmark,
        "status": "available" if measured.time_weighted_return is not None else "withheld",
        "data_quality": measured.data_quality,
        "methodology": measured.methodology,
    }
    if len(rows) < 2:
        report |= {"status": "insufficient_history", "series": [], "monthly_returns": [], "drawdowns": []}
        return report

    first, last = date.fromisoformat(str(rows[0]["date"])), date.fromisoformat(str(rows[-1]["date"]))
    start = period_start(period, last, first)
    # Open the window at the last close on or before the start day.
    opening = max(bisect_right([str(row["date"]) for row in rows], start.isoformat()) - 1, 0)
    window = rows[opening:]
    dates = [str(row["date"]) for row in window]
    navs = [float(row["net_liquidation"]) for row in window]
    withheld = report["status"] == "withheld" or any(row.get("investment_return_percent") is None for row in window)
    returns = [] if withheld else [float(row["investment_return_percent"]) / 100.0 for row in window[1:]]

    benchmark_prices, benchmark_source = _benchmark(benchmark, dates, allow_mock)
    index = _compound(returns)
    benchmark_index = (
        [price / benchmark_prices[0] - 1.0 for price in benchmark_prices] if benchmark_prices else None
    )
    benchmark_returns = (
        [after / before - 1.0 for before, after in zip(benchmark_prices, benchmark_prices[1:], strict=False)]
        if benchmark_prices
        else None
    )
    drawdowns = [0.0, *drawdown_series(returns)] if returns else []

    in_window = [txn for txn in transactions if dates[0] < txn.trade_date.isoformat() <= dates[-1]]
    flows = _flows_by_day(in_window, base_currency, fx_resolver)
    contributed = 0.0
    contributions: list[float] = []
    pending = sorted(flows.items())
    for day in dates:
        while pending and pending[0][0] <= day:
            contributed += pending.pop(0)[1]
        contributions.append(round(contributed, 2))

    report["series"] = [
        {
            "date": day,
            "value": round(navs[position], 2),
            "net_contributions": round(navs[0] + contributions[position], 2),
            "return_percent": round(index[position] * 100.0, 4) if index else None,
            "benchmark_percent": round(benchmark_index[position] * 100.0, 4) if benchmark_index else None,
            "drawdown_percent": round(-drawdowns[position] * 100.0, 4) if drawdowns else None,
        }
        for position, day in enumerate(dates)
    ]
    report["period_start"], report["period_end"] = dates[0], dates[-1]
    report["benchmark_source"] = benchmark_source
    report["summary"] = _summary(
        navs, returns, benchmark_returns, dates, flows, window, risk_free_annual
    )
    report["value_bridge"] = _value_bridge(navs, in_window, contributed, base_currency, fx_resolver)
    report["monthly_returns"] = [] if report["status"] == "withheld" else _monthly_returns(rows, benchmark, allow_mock)
    report["drawdowns"] = _worst_drawdowns(dates, drawdowns)
    report["rolling"] = _rolling(dates, returns, benchmark_returns)
    report["broker_check"] = _broker_check(rows, broker_check)
    return report


def _compound(returns: list[float]) -> list[float]:
    if not returns:
        return []
    level, path = 1.0, [0.0]
    for value in returns:
        level *= 1.0 + value
        path.append(level - 1.0)
    return path


def _benchmark(symbol: str, dates: list[str], allow_mock: bool) -> tuple[list[float], str]:
    """Total-return closes aligned to the portfolio dates, never using a later price."""
    from app.services.portfolio.benchmark_returns import _asof_values, _fetch_total_return_series

    try:
        closes, source = _fetch_total_return_series(
            symbol, date.fromisoformat(dates[0]), date.fromisoformat(dates[-1]), allow_mock
        )
    except Exception:  # noqa: BLE001 - a missing benchmark must not hide the portfolio's own figures
        return [], "missing"
    aligned = _asof_values(closes, dates)
    if len(aligned) != len(dates):
        return [], "missing"
    return [value for _, _, value in aligned], source


def _flows_by_day(
    transactions: list[Transaction], base_currency: str, fx_resolver: Callable[..., float]
) -> dict[str, float]:
    from app.services.portfolio.ledger_coverage import external_cash_flow_amount

    flows: dict[str, float] = defaultdict(float)
    for txn in transactions:
        amount = external_cash_flow_amount(txn)
        if amount:
            flows[txn.trade_date.isoformat()] += amount * _rate(txn, base_currency, fx_resolver)
    return dict(flows)


def _rate(txn: Transaction, base_currency: str, fx_resolver: Callable[..., float]) -> float:
    if txn.currency.upper() == base_currency.upper():
        return 1.0
    return float(fx_resolver(txn.currency, base_currency, txn.trade_date))


def _summary(
    navs: list[float],
    returns: list[float],
    benchmark_returns: list[float] | None,
    dates: list[str],
    flows: dict[str, float],
    window: list[dict[str, Any]],
    risk_free_annual: float,
) -> dict[str, Any]:
    days = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days
    total = math.prod(1.0 + value for value in returns) - 1.0 if returns else None

    def annualized(value: float | None) -> float | None:
        return (1.0 + value) ** (365.0 / days) - 1.0 if value is not None and days >= MIN_ANNUALIZED_DAYS else None

    benchmark_total = math.prod(1.0 + value for value in benchmark_returns) - 1.0 if benchmark_returns else None
    cash_flows = [(date.fromisoformat(dates[0]), -navs[0])]
    cash_flows += [(date.fromisoformat(day), -amount) for day, amount in flows.items()]
    cash_flows.append((date.fromisoformat(dates[-1]), navs[-1]))
    money_weighted = calculate_xirr(cash_flows) if returns and days >= MIN_ANNUALIZED_DAYS else None

    risk_free = (1.0 + risk_free_annual) ** (1.0 / TRADING_DAYS) - 1.0
    volatility = sharpe = sortino = None
    if len(returns) >= MIN_RATIO_RETURNS:
        excess = [value - risk_free for value in returns]
        deviation = stdev(returns)
        volatility = deviation * math.sqrt(TRADING_DAYS)
        sharpe = math.sqrt(TRADING_DAYS) * fmean(excess) / deviation if deviation > 0 else None
        downside = math.sqrt(fmean([min(0.0, value) ** 2 for value in excess]))
        sortino = math.sqrt(TRADING_DAYS) * fmean(excess) / downside if downside > 0 else None

    def pct(value: float | None, digits: int = 2) -> float | None:
        return round(value * 100.0, digits) if value is not None else None

    ranked = sorted(zip(returns, dates[1:], strict=False)) if returns else []
    return {
        "days": days,
        "start_value": round(navs[0], 2),
        "end_value": round(navs[-1], 2),
        "time_weighted_return": pct(total),
        "time_weighted_return_annualized": pct(annualized(total)),
        "money_weighted_return_annualized": pct(money_weighted),
        "benchmark_return": pct(benchmark_total),
        "benchmark_return_annualized": pct(annualized(benchmark_total)),
        "excess_return": pct(total - benchmark_total) if total is not None and benchmark_total is not None else None,
        "volatility": pct(volatility),
        "risk_free_rate_percent": round(risk_free_annual * 100.0, 2),
        "sharpe_ratio": round(sharpe, 2) if sharpe is not None else None,
        "sortino_ratio": round(sortino, 2) if sortino is not None else None,
        "max_drawdown": pct(max(drawdown_series(returns))) if returns else None,
        "positive_days_percent": pct(fmean([1.0 if value > 0 else 0.0 for value in returns]), 1) if returns else None,
        "best_day": {"date": ranked[-1][1], "return_percent": pct(ranked[-1][0])} if ranked else None,
        "worst_day": {"date": ranked[0][1], "return_percent": pct(ranked[0][0])} if ranked else None,
        "latest_day": (
            {
                "date": dates[-1],
                "return_percent": pct(returns[-1]),
                "value_change": round(navs[-1] - navs[-2] - float(window[-1].get("external_cash_flow") or 0.0), 2),
            }
            if returns
            else None
        ),
    }


def _value_bridge(
    navs: list[float],
    transactions: list[Transaction],
    contributed: float,
    base_currency: str,
    fx_resolver: Callable[..., float],
) -> dict[str, float]:
    """Explain the change in value. Market gains are what the ledger does not account for."""
    parts: dict[str, float] = defaultdict(float)
    for txn in transactions:
        amount = float(txn.amount) if txn.amount is not None else txn.quantity * txn.price
        rate = _rate(txn, base_currency, fx_resolver)
        if txn.action == "dividend":
            parts["dividends"] += amount * rate
        elif txn.action == "dividend_reversal":
            parts["dividends"] -= abs(amount) * rate
        elif txn.action in {"interest", "interest_reversal"}:
            parts["interest"] += (amount if txn.action == "interest" else -abs(amount)) * rate
        elif txn.action == "withholding_tax":
            parts["withholding_tax"] -= abs(amount) * rate
        elif txn.action == "withholding_tax_reversal":
            parts["withholding_tax"] += abs(amount) * rate
        elif txn.action == "fee":
            parts["fees"] -= abs(amount) * rate
        elif txn.action == "fee_reversal":
            parts["fees"] += abs(amount) * rate
        elif txn.action in {"buy", "sell", "fx"}:
            parts["fees"] -= abs(txn.commission) * rate
    known = {name: round(parts[name], 2) for name in ("dividends", "interest", "withholding_tax", "fees")}
    market = navs[-1] - navs[0] - contributed - sum(known.values())
    return {
        "start_value": round(navs[0], 2),
        "net_contributions": round(contributed, 2),
        "market_gain": round(market, 2),
        **known,
        "end_value": round(navs[-1], 2),
    }


def _monthly_returns(rows: list[dict[str, Any]], benchmark: str, allow_mock: bool) -> list[dict[str, Any]]:
    """Compounded return per calendar month over the full history, newest year first."""
    growth: dict[tuple[int, int], float] = defaultdict(lambda: 1.0)
    for row in rows[1:]:
        day = date.fromisoformat(str(row["date"]))
        growth[(day.year, day.month)] *= 1.0 + float(row.get("investment_return_percent") or 0.0) / 100.0
    dates = [str(row["date"]) for row in rows]
    prices, _ = _benchmark(benchmark, dates, allow_mock)
    benchmark_growth: dict[int, float] = defaultdict(lambda: 1.0)
    for label, before, after in zip(dates[1:], prices, prices[1:], strict=False):
        benchmark_growth[int(label[:4])] *= after / before
    years: list[dict[str, Any]] = []
    for year in sorted({year for year, _ in growth}, reverse=True):
        months = {month: value for (row_year, month), value in growth.items() if row_year == year}
        years.append(
            {
                "year": year,
                "months": [round((months[month] - 1.0) * 100.0, 2) if month in months else None for month in range(1, 13)],
                "total": round((math.prod(months.values()) - 1.0) * 100.0, 2),
                "benchmark": round((benchmark_growth[year] - 1.0) * 100.0, 2) if prices else None,
            }
        )
    return years


def _worst_drawdowns(dates: list[str], drawdowns: list[float], limit: int = 5) -> list[dict[str, Any]]:
    episodes: list[dict[str, Any]] = []
    start: int | None = None
    for position, depth in enumerate([*drawdowns, 0.0]):
        if depth > 0 and start is None:
            start = position - 1
        elif depth == 0 and start is not None:
            stretch = drawdowns[start:position]
            bottom = start + stretch.index(max(stretch))
            recovered = position < len(drawdowns)
            end = position if recovered else len(drawdowns) - 1
            episodes.append(
                {
                    "start": dates[start],
                    "bottom": dates[bottom],
                    "recovered": dates[position] if recovered else None,
                    "depth_percent": round(-max(stretch) * 100.0, 2),
                    "days": (date.fromisoformat(dates[end]) - date.fromisoformat(dates[start])).days,
                }
            )
            start = None
    return sorted(episodes, key=lambda item: item["depth_percent"])[:limit]


def _rolling(
    dates: list[str], returns: list[float], benchmark_returns: list[float] | None, window: int = 63
) -> list[dict[str, Any]]:
    """Rolling three-month volatility and beta."""
    if len(returns) < window + 1:
        return []
    rows = []
    for end in range(window, len(returns) + 1):
        sample = returns[end - window : end]
        beta = None
        if benchmark_returns:
            market = benchmark_returns[end - window : end]
            center, market_center = fmean(sample), fmean(market)
            variance = sum((value - market_center) ** 2 for value in market)
            if variance > 0:
                beta = (
                    sum((a - center) * (b - market_center) for a, b in zip(sample, market, strict=True)) / variance
                )
        rows.append(
            {
                "date": dates[end],
                "volatility_percent": round(stdev(sample) * math.sqrt(TRADING_DAYS) * 100.0, 2),
                "beta": round(beta, 3) if beta is not None else None,
            }
        )
    return rows


def _broker_check(rows: list[dict[str, Any]], reported: dict[str, Any] | None) -> dict[str, Any] | None:
    """Compare our time-weighted return with the one IBKR prints for the same statement."""
    if not reported or reported.get("twr_percent") is None or not reported.get("period_end"):
        return None
    opening = (date.fromisoformat(reported["period_start"]) - timedelta(days=1)).isoformat()
    dates = [str(row["date"]) for row in rows]
    first = max(bisect_right(dates, opening) - 1, 0)
    last = bisect_right(dates, reported["period_end"])
    covered = rows[first + 1 : last]
    factors = [
        1.0 + float(row["investment_return_percent"]) / 100.0
        for row in covered
        if row.get("investment_return_percent") is not None
    ]
    if not factors or len(factors) < len(covered):
        return None
    ours = (math.prod(factors) - 1.0) * 100.0
    theirs = float(reported["twr_percent"])
    return {
        "period_start": reported["period_start"],
        "period_end": reported["period_end"],
        "ours_percent": round(ours, 3),
        "ibkr_percent": round(theirs, 3),
        "difference_percent": round(ours - theirs, 3),
        "agrees": abs(ours - theirs) <= 0.10,
    }
