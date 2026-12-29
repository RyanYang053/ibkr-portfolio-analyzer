"""Performance and income reports over the synthetic accounts."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.schemas.domain import Transaction
from app.services.demo.accounts import ACCOUNTS, books_for, demo_history
from app.services.portfolio.income_report import build_income_report
from app.services.portfolio.performance_report import build_performance_report, period_start


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    return TestClient(app)


def _report(client, **query):
    response = client.get("/portfolio/performance/report", params=query)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("scope", ["all", "MOCK-001", "MOCK-002"])
@pytest.mark.parametrize("period", ["1m", "ytd", "1y", "all"])
def test_value_bridge_adds_up_exactly(client, scope, period):
    bridge = _report(client, account_id=scope, period=period)["value_bridge"]
    moved = sum(value for name, value in bridge.items() if name not in {"start_value", "end_value"})
    assert bridge["start_value"] + moved == pytest.approx(bridge["end_value"], abs=0.02)


def test_summary_matches_numpy(client):
    report = _report(client, account_id="MOCK-001")
    history = demo_history("MOCK-001")
    returns = np.array([row.investment_return_percent for row in history[1:]]) / 100
    summary = report["summary"]
    equity = np.cumprod(1 + returns)
    peaks = np.maximum.accumulate(np.concatenate([[1.0], equity]))[1:]
    assert summary["time_weighted_return"] == pytest.approx((equity[-1] - 1) * 100, abs=0.01)
    assert summary["max_drawdown"] == pytest.approx((1 - equity / peaks).max() * 100, abs=0.01)
    assert summary["volatility"] == pytest.approx(returns.std(ddof=1) * np.sqrt(252) * 100, abs=0.01)
    assert summary["sharpe_ratio"] == pytest.approx(np.sqrt(252) * returns.mean() / returns.std(ddof=1), abs=0.01)


def test_monthly_returns_compound_to_the_total(client):
    report = _report(client, account_id="all")
    growth = np.prod([1 + year["total"] / 100 for year in report["monthly_returns"]])
    assert (growth - 1) * 100 == pytest.approx(report["summary"]["time_weighted_return"], abs=0.1)
    for year in report["monthly_returns"]:
        months = [value for value in year["months"] if value is not None]
        assert (np.prod([1 + value / 100 for value in months]) - 1) * 100 == pytest.approx(year["total"], abs=0.1)


def test_consolidated_view_is_the_sum_of_its_accounts(client):
    parts = [_report(client, account_id=account)["series"] for account in ACCOUNTS]
    combined = _report(client, account_id="all")["series"]
    from app.services.demo.market import demo_fx_rate

    day = date.fromisoformat(combined[-1]["date"])
    assert combined[-1]["value"] == pytest.approx(
        parts[0][-1]["value"] + parts[1][-1]["value"] * demo_fx_rate("CAD", "USD", day), abs=0.02
    )


def test_consolidated_risk_is_available(client):
    payload = client.get("/portfolio/advanced-risk", params={"account_id": "all"}).json()
    payload = payload.get("result", payload)
    assert payload["sharpe_ratio"] is not None and payload["portfolio_beta_spy"] is not None


def test_transfers_between_own_accounts_cancel_out(monkeypatch):
    from app.services.portfolio.ledger_coverage import external_cash_flows_for_interval

    def leg(account, action):
        return Transaction(account_id=account, trade_date=date(2026, 3, 2), action=action, amount=500, currency="USD")

    flows = external_cash_flows_for_interval(
        [leg("A", "transfer_out"), leg("B", "transfer_in")], date(2026, 3, 1), date(2026, 3, 3), "USD", lambda *_: 1.0
    )
    assert flows == 0


def test_incomplete_ledger_withholds_returns_but_keeps_values(monkeypatch):
    monkeypatch.setattr("app.services.portfolio.performance_returns.load_ledger_coverage", lambda _account: None)
    report = build_performance_report(
        "MOCK-001", demo_history("MOCK-001")[-40:], [], "USD", lambda *_: 1.0, allow_mock=True
    )
    assert report["status"] == "withheld"
    assert report["summary"]["time_weighted_return"] is None
    assert report["monthly_returns"] == []
    assert all(row["return_percent"] is None and row["value"] > 0 for row in report["series"])


@pytest.mark.parametrize(
    ("period", "expected"),
    [("ytd", date(2025, 12, 31)), ("1m", date(2026, 2, 28)), ("1y", date(2025, 3, 31)), ("all", date(2024, 1, 2))],
)
def test_period_boundaries(period, expected):
    assert period_start(period, date(2026, 3, 31), date(2024, 1, 2)) == expected


def test_unknown_period_is_rejected(client):
    assert client.get("/portfolio/performance/report", params={"period": "5w"}).status_code == 422


def test_income_matches_the_ledger(client):
    report = client.get("/portfolio/income", params={"account_id": "MOCK-001"}).json()
    ledger = sum(txn.amount for txn in books_for("MOCK-001").transactions if txn.action == "dividend")
    assert sum(month["dividends"] for month in report["monthly"]) == pytest.approx(ledger, abs=0.1)


def test_expected_income_converts_foreign_dividends(client):
    def row(scope):
        rows = client.get("/portfolio/income", params={"account_id": scope}).json()["holdings"]
        return next(item for item in rows if item["symbol"] == "ENB")

    # The same holding must show the same yield in CAD and in the USD consolidated view.
    assert row("all")["yield_percent"] == pytest.approx(row("MOCK-002")["yield_percent"], abs=0.02)


def test_per_share_rate_is_read_from_ibkr_descriptions():
    txn = Transaction(
        account_id="A", symbol="KO", trade_date=date(2026, 3, 2), action="dividend", quantity=1, price=48.5, amount=48.5,
        currency="USD", description="KO(US1912161007) CASH DIVIDEND USD 0.485 PER SHARE (Ordinary Dividend)",
    )
    from app.schemas.domain import Position, utc_now

    holding = Position(
        account_id="A", symbol="KO", company_name="Coca-Cola", asset_class="STK", quantity=200, avg_cost=50,
        market_price=60, market_value=12_000, unrealized_pnl=2_000, currency="USD", exchange="NYSE",
        sector="Consumer Defensive", industry="Beverages", portfolio_weight=50, stock_type="consumer", updated_at=utc_now(),
    )
    report = build_income_report("A", [txn], [holding], "USD", lambda *_: 1.0, lambda _: 1.0, as_of=date(2026, 6, 1))
    assert report["holdings"][0]["expected_12m"] == pytest.approx(97.0)
