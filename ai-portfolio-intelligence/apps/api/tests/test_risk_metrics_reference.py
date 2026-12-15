"""Independent reference checks for the core risk/return formulas.

Every metric produced by ``_historical_metrics`` is recomputed here from first
principles with numpy/scipy (sample statistics, 252-day annualisation, geometric
de-annualisation of the risk-free rate) and must match to ~1e-9 relative error.
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pytest
from scipy import stats

from app.schemas.domain import AccountSummary, Position, utc_now
from app.services.portfolio.performance_returns import calculate_time_weighted_return, calculate_xirr
from app.services.risk.advanced_risk import _historical_metrics
from app.services.risk.portfolio_risk import analyze_portfolio_risk

RISK_FREE = 0.04
NAV = 1_000_000.0


@pytest.fixture(scope="module")
def series():
    rng = np.random.default_rng(7)
    benchmark = rng.normal(0.0004, 0.011, 300)
    portfolio = 0.0001 + 1.2 * benchmark + rng.normal(0.0, 0.006, 300)
    metrics = _historical_metrics(list(portfolio), list(benchmark), RISK_FREE, NAV)
    return portfolio, benchmark, metrics


def _reference(portfolio: np.ndarray, benchmark: np.ndarray) -> dict[str, float]:
    rf_daily = (1.0 + RISK_FREE) ** (1.0 / 252) - 1.0
    excess = portfolio - rf_daily
    active = portfolio - benchmark
    downside = np.minimum(excess, 0.0)
    wealth = np.cumprod(1.0 + portfolio)
    peak = np.maximum.accumulate(np.maximum(wealth, 1.0))
    sigma = portfolio.std(ddof=1)
    z95 = stats.norm.ppf(0.95)
    losses = np.sort(-portfolio)
    var_index = math.ceil(0.95 * len(losses)) - 1
    regression = stats.linregress(benchmark - rf_daily, excess)
    return {
        "volatility": sigma * math.sqrt(252) * 100.0,
        "sharpe_ratio": math.sqrt(252) * excess.mean() / excess.std(ddof=1),
        "sortino_ratio": math.sqrt(252) * excess.mean() / math.sqrt((downside**2).mean()),
        "max_drawdown": ((peak - wealth) / peak).max() * 100.0,
        "portfolio_beta_spy": np.cov(portfolio, benchmark, ddof=1)[0, 1] / benchmark.var(ddof=1),
        "tracking_error": active.std(ddof=1) * math.sqrt(252) * 100.0,
        "information_ratio": math.sqrt(252) * active.mean() / active.std(ddof=1),
        "jensens_alpha": ((1.0 + regression.intercept) ** 252 - 1.0) * 100.0,
        "value_at_risk_95": NAV * max(0.0, z95 * sigma - portfolio.mean()),
        "conditional_var_95": NAV * max(0.0, stats.norm.pdf(z95) / 0.05 * sigma - portfolio.mean()),
        "historical_var_95": NAV * losses[var_index],
        "historical_es_95": NAV * losses[var_index:].mean(),
        "tail_ratio": abs(np.percentile(portfolio, 95)) / abs(np.percentile(portfolio, 5)),
    }


@pytest.mark.parametrize(
    "metric",
    [
        "volatility",
        "sharpe_ratio",
        "sortino_ratio",
        "max_drawdown",
        "portfolio_beta_spy",
        "tracking_error",
        "information_ratio",
        "jensens_alpha",
        "value_at_risk_95",
        "conditional_var_95",
        "historical_var_95",
        "historical_es_95",
        "tail_ratio",
    ],
)
def test_metric_matches_independent_reference(series, metric):
    portfolio, benchmark, metrics = series
    expected = _reference(portfolio, benchmark)[metric]
    assert metrics[metric] == pytest.approx(expected, rel=1e-9, abs=1e-9)


def test_xirr_matches_closed_form_for_single_period():
    # -1000 on 2024-01-01 and +1100 366 days later (leap year), ACT/365 convention.
    result = calculate_xirr([(date(2024, 1, 1), -1000.0), (date(2025, 1, 1), 1100.0)])
    assert result == pytest.approx(1.1 ** (365 / 366) - 1.0, abs=1e-9)


def test_time_weighted_return_compounds_subperiods():
    assert calculate_time_weighted_return([0.10, -0.05, 0.02]) == pytest.approx(1.10 * 0.95 * 1.02 - 1.0)


def _position(symbol: str, sector: str, value: float) -> Position:
    return Position(
        account_id="T",
        symbol=symbol,
        company_name=symbol,
        asset_class="STK",
        quantity=1,
        avg_cost=value,
        market_price=value,
        market_value=value,
        unrealized_pnl=0.0,
        currency="USD",
        exchange="NYSE",
        sector=sector,
        industry="",
        portfolio_weight=0.0,
        stock_type="mega_cap_quality",
        updated_at=utc_now(),
    )


def test_sector_concentration_alert_covers_every_sector_not_only_technology():
    summary = AccountSummary(
        account_id="T",
        net_liquidation=100_000.0,
        cash=20_000.0,
        buying_power=0.0,
        margin_requirement=0.0,
        excess_liquidity=0.0,
        total_unrealized_pnl=0.0,
        total_realized_pnl=0.0,
        base_currency="USD",
        data_timestamp=utc_now(),
    )
    positions = [
        _position("XOM", "Energy", 50_000.0),
        _position("CVX", "Energy", 20_000.0),
        _position("MSFT", "Technology", 10_000.0),
    ]
    risk = analyze_portfolio_risk(summary, positions)
    sector_alerts = [alert for alert in risk.alerts if alert.alert_type == "sector_concentration"]
    assert risk.sector_exposure["Energy"] == pytest.approx(87.5)
    assert len(sector_alerts) == 1
    assert "Energy" in sector_alerts[0].message
