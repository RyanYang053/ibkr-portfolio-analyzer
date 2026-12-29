"""Each test pins a calculation that used to be wrong, against an independent answer."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest

from app.schemas.domain import Transaction
from app.services.broker.mock_ibkr import MockIBKRAdapter
from app.services.broker.securities import classify_security
from app.services.market_data.symbols import market_symbol
from app.services.options.engine import probability_beyond
from app.services.risk.advanced_risk import (
    _drawdown_analytics,
    _filtered_historical_simulation,
    calculate_advanced_risk_metrics,
)
from app.services.tax.canadian_acb import build_canadian_acb_report
from app.services.tax.us_tax_lots import build_us_tax_lot_report


def _trade(action: str, day: date, quantity: float, price: float, currency: str = "CAD", **extra) -> Transaction:
    return Transaction(
        account_id="A", symbol="XYZ", action=action, trade_date=day, quantity=quantity, price=price,
        currency=currency, **extra,
    )


# --- risk --------------------------------------------------------------------------


def test_risk_contributions_belong_to_their_own_symbol(monkeypatch):
    """The covariance matrix is sorted by symbol; holdings are sorted by size."""
    monkeypatch.setattr("app.core.config.settings.broker_mode", "mock_ibkr_readonly")
    adapter = MockIBKRAdapter()
    positions = adapter.get_positions("MOCK-001")
    summary = adapter.get_account_summary("MOCK-001")
    assert [row.symbol for row in positions] != sorted(row.symbol for row in positions)

    from app.services.risk.history_reconstructor import reconstruct_portfolio_history

    model = reconstruct_portfolio_history(positions, summary, allow_mock=True)
    assert model is not None
    symbols = model["modeled_symbols"]
    returns = np.array([model["asset_returns"][symbol] for symbol in symbols])
    values = np.array([next(row.market_value for row in positions if row.symbol == symbol) for symbol in symbols])
    weights = values / values.sum()
    covariance = np.cov(returns)
    expected = weights * (covariance @ weights)
    expected = expected / expected.sum() * 100

    result = calculate_advanced_risk_metrics(positions, summary, [])
    for symbol, share in zip(symbols, expected, strict=True):
        assert result.risk_contribution_pct[symbol] == pytest.approx(share, abs=0.1), symbol


def test_ulcer_index_uses_each_days_own_drawdown():
    returns = [0.10, -0.20, 0.10, 0.05, 0.02]
    equity = np.cumprod(1 + np.array(returns))
    drawdowns = 1 - equity / np.maximum.accumulate(equity)
    stats = _drawdown_analytics(returns)
    assert stats["ulcer_index"] == pytest.approx(math.sqrt(np.mean(drawdowns**2)), abs=1e-12)


def test_recovery_runs_from_the_bottom_to_the_old_peak():
    stats = _drawdown_analytics([0.0, -0.10, -0.10, 0.10, 0.15, 0.01])
    assert stats["max_drawdown_duration_days"] == 3
    assert stats["recovery_duration_days"] == 2
    assert _drawdown_analytics([0.01, -0.10, 0.02])["recovery_duration_days"] is None


def test_filtered_historical_simulation_matches_numpy_reference():
    generator = np.random.default_rng(7)
    returns = generator.normal(0.0004, np.repeat([0.006, 0.018], 200))
    variance = np.mean(returns**2)
    standardized = []
    for value in returns:
        standardized.append(value / np.sqrt(variance))
        variance = 0.94 * variance + 0.06 * value**2
    losses = np.sort(-np.array(standardized) * np.sqrt(variance))
    cut = math.ceil(0.95 * len(losses)) - 1

    var, es = _filtered_historical_simulation(list(returns), 1.0)
    assert var == pytest.approx(losses[cut], abs=1e-12)
    assert es == pytest.approx(losses[cut:].mean(), abs=1e-12)
    # A turbulent present must show in the estimate, and the tail mean exceeds the quantile.
    assert es > var > np.quantile(-returns, 0.95)


# --- tax ---------------------------------------------------------------------------


def test_acb_counts_sales_made_before_the_reporting_period():
    rows = [
        _trade("buy", date(2024, 1, 5), 100, 10),
        _trade("sell", date(2024, 6, 3), 50, 12),
        _trade("buy", date(2025, 1, 6), 50, 20),
        _trade("sell", date(2025, 6, 2), 100, 30),
    ]
    report = build_canadian_acb_report("A", rows, period_start=date(2025, 1, 1))
    # 50 left at 10 plus 50 at 20: ACB 1,500. Proceeds 3,000.
    assert [lot.tax_realized_gain_loss for lot in report.realized_lots] == [1500.0]
    assert report.open_lots == []


def test_superficial_loss_is_limited_to_shares_bought_back():
    rows = [
        _trade("buy", date(2025, 1, 6), 100, 10),
        _trade("sell", date(2025, 6, 2), 100, 8),
        _trade("buy", date(2025, 6, 16), 40, 9),
    ]
    report = build_canadian_acb_report("A", rows)
    # min(sold 100, bought 40, held 40) / 100 of the 200 loss is denied and joins the new cost.
    assert report.realized_lots[0].tax_realized_gain_loss == -120.0
    assert report.open_lots[0].cost_basis_per_share == pytest.approx((40 * 9 + 80) / 40)


def test_superficial_loss_looks_at_day_thirty_not_at_todays_holdings():
    rows = [
        _trade("buy", date(2025, 1, 6), 100, 10),
        _trade("sell", date(2025, 6, 2), 100, 8),
        _trade("buy", date(2025, 6, 16), 100, 9),
        _trade("sell", date(2025, 12, 1), 100, 12),
    ]
    report = build_canadian_acb_report("A", rows)
    # The June loss stays denied although everything was sold later; the later gain is
    # reduced by the same 200: 1,200 - (900 + 200) = 100.
    assert [lot.tax_realized_gain_loss for lot in report.realized_lots] == [0.0, 100.0]
    total = sum(lot.tax_realized_gain_loss or 0 for lot in report.realized_lots)
    assert total == pytest.approx(-100 * 10 + 100 * 8 - 100 * 9 + 100 * 12)


def test_wash_sale_defers_only_the_replaced_shares():
    rows = [
        _trade("buy", date(2025, 1, 6), 100, 50, "USD"),
        _trade("sell", date(2025, 6, 2), 100, 40, "USD"),
        _trade("buy", date(2025, 6, 10), 25, 42, "USD"),
    ]
    report = build_us_tax_lot_report("A", rows)
    lot = report.realized_lots[0]
    assert lot.wash_sale_disallowed_loss == 250.0
    assert lot.tax_realized_gain_loss == -750.0
    assert report.open_lots[0].cost_basis_per_share == pytest.approx(52.0)


def test_a_small_purchase_before_the_sale_does_not_disallow_the_whole_loss():
    rows = [
        _trade("buy", date(2025, 1, 6), 100, 50, "USD"),
        _trade("buy", date(2025, 5, 20), 1, 45, "USD"),
        _trade("sell", date(2025, 6, 2), 100, 40, "USD"),
    ]
    report = build_us_tax_lot_report("A", rows)
    assert report.realized_lots[0].wash_sale_disallowed_loss == 10.0
    assert report.realized_lots[0].tax_realized_gain_loss == -990.0


@pytest.mark.parametrize("build", [build_us_tax_lot_report, build_canadian_acb_report])
def test_option_contracts_use_their_multiplier(build):
    currency = "USD" if build is build_us_tax_lot_report else "CAD"
    rows = [
        _trade("buy", date(2025, 1, 6), 2, 5.0, currency, multiplier=100),
        _trade("sell", date(2025, 2, 6), 2, 7.5, currency, multiplier=100),
    ]
    assert build("A", rows).realized_lots[0].tax_realized_gain_loss == 500.0


# --- instruments -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("symbol", "currency", "exchange", "expected"),
    [
        ("AAPL", "USD", "NASDAQ", "AAPL"),
        ("BRK B", "USD", "NYSE", "BRK-B"),
        ("CNR", "CAD", "TSE", "CNR.TO"),
        ("CNR", "USD", "NYSE", "CNR"),
        ("CNR.TO", "CAD", "TSE", "CNR.TO"),
        ("TECK.B", "CAD", "TSE", "TECK-B.TO"),
        ("5", "HKD", "SEHK", "0005.HK"),
        ("SAP", "EUR", "IBIS", "SAP.DE"),
        ("VOD", "GBP", "LSE", "VOD.L"),
    ],
)
def test_market_symbol_names_the_listing_that_is_held(symbol, currency, exchange, expected):
    assert market_symbol(symbol, currency, exchange) == expected


def test_reference_data_classifies_ordinary_holdings():
    assert classify_security("KO")["sector"] == "Consumer Defensive"
    assert classify_security("BRK B")["sector"] == "Financials"
    for fund, sector in {"VOO": "Diversified", "BND": "Fixed Income", "GLD": "Commodities", "XLE": "Energy"}.items():
        info = classify_security(fund)
        assert (info["is_etf"], info["sector"]) == (True, sector), fund
    assert classify_security("NOTREAL")["sector"] == "Unknown"


def test_probability_of_profit_is_the_risk_neutral_one():
    today = date(2026, 1, 2)
    expiry = today + timedelta(days=365)
    above = probability_beyond(100, 100, 0.20, expiry, above=True, risk_free_rate=0.05, today=today)
    # d2 = (0.05 - 0.02) / 0.2 = 0.15 -> N(0.15) = 55.96%
    assert above == pytest.approx(56.0, abs=0.05)
    below = probability_beyond(100, 100, 0.20, expiry, above=False, risk_free_rate=0.05, today=today)
    assert above is not None and below is not None and above + below == pytest.approx(100, abs=0.11)


# --- market data -------------------------------------------------------------------


def _yahoo(stamps, closes, adjusted, offset=-18000):
    quote = {"close": closes, "high": closes, "low": closes, "volume": [1] * len(closes)}
    result = {"meta": {"gmtoffset": offset}, "timestamp": stamps,
              "indicators": {"quote": [quote], "adjclose": [{"adjclose": adjusted}]}}
    return {"chart": {"result": [result]}}


@pytest.fixture
def live_prices(monkeypatch):
    from app.services.market_data import http_client, provider

    monkeypatch.setattr(provider, "_history_cache", {})
    monkeypatch.setattr(provider, "_history_failures", {})
    calls: list[str] = []
    answer: dict[str, object] = {}

    def fake(url, **_kwargs):
        calls.append(url)
        if "error" in answer:
            raise RuntimeError("offline")
        return type("Response", (), {"json": lambda self: answer["json"]})()

    monkeypatch.setattr(http_client, "request_with_retry", fake)
    return provider.MarketDataProvider(allow_mock=False), calls, answer


def test_one_download_serves_every_window(live_prices):
    provider, calls, answer = live_prices
    base = 1_767_364_200  # 2026-01-02 14:30 UTC
    stamps = [base + 86_400 * step for step in (0, 3, 4)]
    answer["json"] = _yahoo(stamps, [10.0, None, 12.0], [9.0, None, 12.0])
    whole = provider.get_historical_prices("KO", date(2026, 1, 1), date(2026, 1, 31), total_return=True)
    assert [(row["date"], row["close"]) for row in whole] == [("2026-01-02", 9.0), ("2026-01-06", 12.0)]
    part = provider.get_historical_prices("KO", date(2026, 1, 5), date(2026, 1, 31))
    assert [(row["date"], row["close"], row["source"]) for row in part] == [("2026-01-06", 12.0, "live_yahoo_finance")]
    assert len(calls) == 1


def test_asia_pacific_bars_keep_their_local_date(live_prices):
    provider, _calls, answer = live_prices
    # Sydney opens at 23:00 UTC the day before.
    answer["json"] = _yahoo([1_767_567_600], [5.0], [5.0], offset=39_600)
    rows = provider.get_historical_prices("BHP.AX", date(2026, 1, 1), date(2026, 1, 31))
    assert rows[0]["date"] == "2026-01-05"


def test_prices_in_pence_become_pounds(live_prices):
    provider, _calls, answer = live_prices
    answer["json"] = _yahoo([1_767_364_200], [125.0], [120.0], offset=0)
    answer["json"]["chart"]["result"][0]["meta"]["currency"] = "GBp"
    window = date(2026, 1, 1), date(2026, 1, 31)
    assert provider.get_historical_prices("VOD.L", *window)[0]["close"] == pytest.approx(1.25)
    assert provider.get_historical_prices("VOD.L", *window, total_return=True)[0]["close"] == pytest.approx(1.20)


def test_failures_are_not_retried_on_every_lookup(live_prices):
    provider, calls, answer = live_prices
    answer["error"] = True
    for _ in range(3):
        with pytest.raises(RuntimeError, match="unavailable for KO"):
            provider.get_historical_prices("KO", date(2026, 1, 1), date(2026, 1, 31))
    assert len(calls) == 1


def test_risk_survives_without_market_data(monkeypatch):
    """Account-based figures must not depend on benchmark prices."""
    from app.services.demo.accounts import demo_history
    from app.services.market_data import provider

    monkeypatch.setattr("app.core.config.settings.broker_mode", "mock_ibkr_readonly")
    adapter = MockIBKRAdapter()
    summary, positions = adapter.get_account_summary("MOCK-001"), adapter.get_positions("MOCK-001")

    def offline(*_args, **_kwargs):
        raise RuntimeError("Live price history unavailable")

    monkeypatch.setattr(provider.MarketDataProvider, "get_historical_prices", offline)
    result = calculate_advanced_risk_metrics(positions, summary, demo_history("MOCK-001"))
    assert result.sharpe_ratio is not None and result.volatility is not None
    assert result.portfolio_beta_spy is None and result.factor_exposures == {}


# --- concurrency -------------------------------------------------------------------


def test_requests_may_write_the_same_new_record_at_once(monkeypatch, tmp_path):
    """Reading first and inserting afterwards failed when two requests did it together."""
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db import session, state_store
    from app.models.professional_state import ProfessionalStateRecord

    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", connect_args={"check_same_thread": False, "timeout": 30})
    ProfessionalStateRecord.__table__.create(engine)
    monkeypatch.setattr(session, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(state_store, "ensure_sql_state_table", lambda: None)
    store = state_store.SqlStateStore()
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(lambda step: store.write_json("scope", f"key{step // 12}", {"step": step}), range(240)))
    assert len(store.list_keys("scope")) == 20


def test_shared_cache_computes_a_value_once():
    from concurrent.futures import ThreadPoolExecutor
    from time import sleep

    from app.core.cache import shared_cache

    calls: list[int] = []

    @shared_cache(maxsize=4)
    def slow(value: int) -> int:
        calls.append(value)
        sleep(0.02)
        return value * 2

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(slow, [3] * 8)) == [6] * 8
    assert calls == [3]


def test_demo_holidays_match_the_exchange_calendar():
    from app.services.demo.market import is_session
    from app.services.market_data.exchange_calendar import is_us_equity_trading_day

    days = [date(2023, 1, 3) + timedelta(days=step) for step in range(4 * 365)]
    assert [day for day in days if is_session(day) != is_us_equity_trading_day(day)] == []


def test_notes_and_reports_stay_in_the_data_folder():
    """They used to be copied into the source folder as well, where git or a later demo could pick them up."""
    from pathlib import Path

    from app.services.ai import report_cache
    from app.services.ai.report_cache import get_cached_report, set_cached_report
    from app.services.ai.thesis_tracker import get_thesis, update_thesis

    update_thesis("KO", "private", [], [], user_id="me")
    set_cached_report("KO", {"text": "private"}, user_id="me", account_id="U1")
    assert get_thesis("KO", user_id="me")["thesis"] == "private"
    assert get_cached_report("KO", user_id="me", account_id="U1") == {"text": "private"}
    root = Path(report_cache.__file__).parents[3]
    assert not (root / "theses.json").exists() and not (root / "ai_reports.json").exists()


def test_a_short_hedge_lowers_risk(monkeypatch):
    """Shorts were counted by absolute value, as if they added to the risk they offset."""
    from app.services.demo.accounts import demo_history

    monkeypatch.setattr("app.core.config.settings.broker_mode", "mock_ibkr_readonly")
    adapter = MockIBKRAdapter()
    summary, positions = adapter.get_account_summary("MOCK-001"), adapter.get_positions("MOCK-001")
    qqq = next(row for row in positions if row.symbol == "QQQ")
    hedged = [
        row if row is not qqq
        else row.model_copy(update={"quantity": -row.quantity, "market_value": -row.market_value})
        for row in positions
    ]
    before = calculate_advanced_risk_metrics(positions, summary, demo_history("MOCK-001")).risk_contribution_pct
    after = calculate_advanced_risk_metrics(hedged, summary, demo_history("MOCK-001")).risk_contribution_pct
    assert before["QQQ"] > 5 and after["QQQ"] < 0
    assert sum(after.values()) == pytest.approx(100, abs=0.2)
