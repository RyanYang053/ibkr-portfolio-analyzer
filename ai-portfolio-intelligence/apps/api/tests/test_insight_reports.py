"""Trades, taxes, rebalancing and price trends."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from app.core.config import settings
from app.main import app
from app.schemas.domain import Position, Transaction
from app.services.portfolio.price_trends import build_price_trends
from app.services.portfolio.rebalancer import RebalanceError, build_rebalance_plan
from app.services.portfolio.tax_report import build_tax_report, long_term_date
from app.services.portfolio.trade_report import build_trade_report, closed_trades

TODAY = date(2026, 6, 30)


def _txn(day: date, action: str, quantity: float = 0, price: float = 0, symbol: str = "KO", **extra) -> Transaction:
    return Transaction(
        account_id=extra.pop("account_id", "U1"), symbol=symbol, trade_date=day, action=action, quantity=quantity,
        price=price, currency=extra.pop("currency", "USD"), source="test", **extra,
    )


def _position(symbol: str = "KO", quantity: float = 10, price: float = 50, cost: float = 40, **extra) -> Position:
    value = quantity * price * extra.get("multiplier", 1.0)
    fields = {
        "account_id": "U1", "symbol": symbol, "company_name": symbol, "asset_class": "STK", "quantity": quantity,
        "avg_cost": cost, "market_price": price, "market_value": value, "unrealized_pnl": quantity * (price - cost),
        "currency": "USD", "exchange": "NYSE", "sector": "Other", "industry": "Other", "portfolio_weight": 0,
        "stock_type": "other", "updated_at": datetime.now(timezone.utc),
    }
    return Position(**{**fields, **extra})


def _same(*_args) -> float:
    return 1.0


# --- trades -----------------------------------------------------------------------


def test_closed_trades_match_first_in_first_out_with_commissions():
    rows = closed_trades(
        [
            _txn(date(2026, 1, 1), "buy", 10, 100, commission=10),
            _txn(date(2026, 2, 1), "buy", 10, 120),
            _txn(date(2026, 3, 1), "sell", 15, 130, commission=15),
        ],
        "USD",
        _same,
    )
    assert len(rows) == 1
    # 10 shares at 101 and 5 at 120; sold at 129 after commission.
    assert rows[0]["gain"] == pytest.approx(15 * 129 - 1010 - 600)
    assert rows[0]["opened"] == "2026-01-01" and rows[0]["quantity"] == 15


def test_short_sales_split_and_foreign_currency():
    short = closed_trades(
        [_txn(date(2026, 1, 1), "sell", 10, 50), _txn(date(2026, 1, 11), "buy", 10, 40)], "USD", _same
    )
    assert short[0]["side"] == "short" and short[0]["gain"] == 100 and short[0]["holding_days"] == 10

    split = closed_trades(
        [
            _txn(date(2026, 1, 1), "buy", 10, 100),
            _txn(date(2026, 2, 1), "corporate_action", description="KO SPLIT 2 FOR 1"),
            _txn(date(2026, 3, 1), "sell", 20, 60),
        ],
        "USD",
        _same,
    )
    assert split[0]["quantity"] == 20 and split[0]["gain"] == 200

    foreign = closed_trades(
        [
            _txn(date(2026, 1, 1), "buy", 10, 100, currency="CAD"),
            _txn(date(2026, 3, 1), "sell", 10, 110, currency="CAD"),
        ],
        "USD",
        lambda *_: 0.75,
    )
    assert foreign[0]["gain"] == 100 and foreign[0]["gain_base"] == 75


def test_accounts_are_not_matched_against_each_other():
    rows = closed_trades(
        [_txn(date(2026, 1, 1), "buy", 10, 10, account_id="U1"), _txn(date(2026, 2, 1), "sell", 10, 20, account_id="U2")],
        "USD",
        _same,
    )
    assert rows == []


def test_statistics_and_cash_signs():
    report = build_trade_report(
        "U1",
        [
            _txn(date(2026, 1, 1), "deposit", symbol="CASH", amount=1000),
            _txn(date(2026, 1, 2), "buy", 2, 100),
            _txn(date(2026, 1, 3), "sell", 1, 130),
            _txn(date(2026, 1, 4), "sell", 1, 90),
            _txn(date(2026, 1, 5), "withdrawal", symbol="CASH", amount=200),
        ],
        "USD",
        _same,
    )
    stats = report["statistics"]
    assert (stats["closed"], stats["wins"], stats["losses"]) == (2, 1, 1)
    assert stats["win_rate_percent"] == 50 and stats["profit_factor"] == 3 and stats["payoff_ratio"] == 3
    assert [row["amount"] for row in report["transactions"]] == [-200, 90, 130, -200, 1000]
    assert build_trade_report("U1", [], "USD", _same)["statistics"]["win_rate_percent"] is None


# --- taxes ------------------------------------------------------------------------


def _tax(transactions, positions, jurisdiction="US", related=None):
    return build_tax_report(
        "U1", "Main", transactions, positions, reporting_currency="USD", jurisdiction=jurisdiction, fx_resolver=_same,
        current_rate=_same, related_transactions=related or transactions, as_of=TODAY,
    )


def test_long_term_starts_the_day_after_the_anniversary():
    assert long_term_date(date(2025, 6, 30)) == date(2026, 7, 1)
    assert long_term_date(date(2024, 2, 29)) == date(2025, 3, 1)


def test_tax_report_lists_terms_years_and_harvestable_losses():
    report = _tax(
        [
            _txn(date(2024, 1, 2), "buy", 10, 60),
            _txn(date(2025, 3, 3), "sell", 5, 80),
            _txn(date(2025, 12, 1), "buy", 10, 70),
        ],
        [_position(quantity=15, price=50)],
    )
    assert [(row["year"], row["long_term"]) for row in report["years"]] == [(2025, 100.0)]
    terms = {row["acquired"]: (row["term"], row["days_to_long_term"]) for row in report["lots"]}
    assert terms == {"2024-01-02": ("long", None), "2025-12-01": ("short", 155)}
    loss = report["harvest"][0]
    assert loss["loss"] == -250 and loss["short_term_loss"] == -200 and loss["recently_bought"] is False


def test_a_recent_purchase_in_any_account_blocks_harvesting():
    own = [_txn(date(2025, 1, 2), "buy", 10, 60)]
    other = _txn(TODAY - timedelta(days=5), "buy", 1, 50, account_id="U2")
    row = _tax(own, [_position(quantity=10, price=50)], related=[*own, other])["harvest"][0]
    assert row["recently_bought"] is True
    assert row["clear_from"] == (TODAY + timedelta(days=26)).isoformat()


def test_canadian_reports_have_no_holding_terms():
    report = _tax([_txn(date(2025, 1, 2), "buy", 10, 60, currency="CAD")], [_position(price=50)], jurisdiction="CA")
    assert report["currency"] == "CAD"
    assert report["lots"][0]["term"] is None and report["lots"][0]["acquired"] is None
    assert report["harvest"][0]["short_term_loss"] is None


# --- rebalancing ------------------------------------------------------------------


def _plan(positions, cash, targets, **options):
    return build_rebalance_plan(positions, cash, "USD", targets, _same, **options)


def test_plan_reaches_targets_with_whole_shares():
    plan = _plan([_position("A", 80, 10, 5), _position("B", 20, 10)], 0, {"A": 50, "B": 50})
    trades = {row["symbol"]: row["trade_quantity"] for row in plan["rows"]}
    assert trades == {"A": -30, "B": 30}
    assert plan["estimated_realized_gain"] == 150 and plan["distance_after"] == 0 and plan["cash_after"] == 0


def test_new_money_only_never_sells():
    plan = _plan([_position("A", 80, 10), _position("B", 20, 10)], 0, {"A": 50, "B": 50}, contribution=400, allow_sells=False)
    trades = {row["symbol"]: row["trade_quantity"] for row in plan["rows"]}
    assert trades == {"A": 0, "B": 40} and plan["sell_value"] == 0


def test_drift_band_zero_targets_and_untargeted_holdings():
    held = [_position("A", 52, 10), _position("B", 48, 10)]
    assert all(row["trade_quantity"] == 0 for row in _plan(held, 0, {"A": 50, "B": 50}, drift_band=5)["rows"])
    with_money = _plan(held, 0, {"A": 50, "B": 50}, drift_band=5, contribution=100, allow_sells=False)
    assert with_money["buy_value"] == 100
    closed = _plan([_position("A", 10.5, 10)], 0, {"A": 0})
    assert closed["rows"][0]["trade_quantity"] == -10.5 and closed["cash_after"] == 105
    left = _plan([_position("A", 50, 10), _position("C", 50, 10)], 0, {"A": 50})
    assert left["left_alone_percent"] == 50 and [row["symbol"] for row in left["rows"]] == ["A"]


@pytest.mark.parametrize(
    ("targets", "message"), [({"A": 101}, "101.0%"), ({"A": -1}, "zero or more"), ({"ZZ": 5}, "ZZ"), ({"A": float("nan")}, "zero")]
)
def test_impossible_requests_are_explained(targets, message):
    with pytest.raises(RebalanceError, match=message):
        _plan([_position("A")], 0, targets)


@hypothesis_settings(max_examples=150, deadline=None)
@given(
    holdings=st.lists(
        st.tuples(st.integers(1, 400), st.floats(1, 900), st.floats(0, 30)), min_size=1, max_size=8
    ),
    cash=st.floats(0, 50_000),
    contribution=st.floats(0, 50_000),
    allow_sells=st.booleans(),
)
def test_a_plan_never_overspends_or_moves_away_from_the_targets(holdings, cash, contribution, allow_sells):
    positions = [_position(f"S{i}", quantity, price) for i, (quantity, price, _) in enumerate(holdings)]
    weights = [weight for *_, weight in holdings]
    scale = min(1.0, 100.0 / sum(weights)) if sum(weights) else 1.0
    targets = {f"S{i}": weight * scale for i, weight in enumerate(weights)}
    plan = _plan(positions, cash, targets, contribution=contribution, allow_sells=allow_sells)
    assert plan["cash_after"] >= -0.011
    before = sum(p.market_value for p in positions) + cash + contribution
    after = sum(p.market_value + row["trade_value"] for p in positions for row in plan["rows"] if row["symbol"] == p.symbol)
    assert after + plan["cash_after"] == pytest.approx(before, abs=0.05 * len(positions) + 0.05)
    assert all(row["quantity"] + row["trade_quantity"] >= -1e-6 for row in plan["rows"])
    if not allow_sells:
        assert all(row["trade_quantity"] >= 0 for row in plan["rows"])
    for row in plan["rows"]:
        share = row["price"] / plan["total_value"] * 100
        assert abs(row["after_percent"] - row["target_percent"]) <= abs(row["current_percent"] - row["target_percent"]) + share / 2 + 0.03


# --- trends -----------------------------------------------------------------------


def test_trends_skip_options_and_survive_missing_prices():
    days = [(TODAY - timedelta(days=step)).isoformat() for step in range(371, -1, -1)]

    def history(symbol, _start, _end):
        if symbol == "BAD":
            raise RuntimeError("offline")
        return [{"date": day, "close": 100 + index} for index, day in enumerate(days)]

    option = _position("KO 260918C", asset_class="OPT", multiplier=100)
    result = build_price_trends([_position("KO"), _position("BAD"), option], history, as_of=TODAY)
    assert result["unavailable"] == ["BAD"] and len(result["trends"]) == 1
    trend = result["trends"][0]
    assert trend["change_1d"] == pytest.approx((471 / 470 - 1) * 100, abs=0.01)
    assert trend["change_1m"] == pytest.approx((471 / 441 - 1) * 100, abs=0.01)
    assert trend["closes"][-1] == 471 and len(trend["closes"]) <= 100 and trend["below_high_percent"] == 0


# --- endpoints --------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    return TestClient(app)


@pytest.mark.parametrize("scope", ["all", "MOCK-001", "MOCK-002"])
def test_endpoints_answer_for_every_scope(client, scope):
    for path in ("trades", "tax-report", "price-trends", "rebalance-plan"):
        answer = client.get(f"/portfolio/{path}?account_id={scope}")
        assert answer.status_code == 200, (path, answer.text)
    taxes = client.get(f"/portfolio/tax-report?account_id={scope}").json()["accounts"]
    assert {row["jurisdiction"] for row in taxes} == {"all": {"US", "CA"}, "MOCK-001": {"US"}, "MOCK-002": {"CA"}}[scope]


def test_rebalance_round_trip(client):
    state = client.get("/portfolio/rebalance-plan?account_id=all").json()
    targets = {row["key"]: 4.0 for row in state["holdings"]}
    plan = client.post("/portfolio/rebalance-plan?account_id=all", json={"targets": targets})
    assert plan.status_code == 200 and plan.json()["distance_after"] < plan.json()["distance_before"]
    assert client.put("/portfolio/rebalance-targets?account_id=all", json={"targets": targets}).json()["saved"] is True
    assert client.get("/portfolio/rebalance-plan?account_id=all").json()["holdings"][0]["target_percent"] == 4.0
    too_much = client.post("/portfolio/rebalance-plan?account_id=all", json={"targets": {k: 50 for k in targets}})
    assert too_much.status_code == 422 and "at most 100%" in too_much.json()["detail"]


def test_consolidated_currency_exposure_uses_the_trading_currency(client):
    exposure = client.get("/portfolio/summary?account_id=all").json()["risk"]["currency_exposure"]
    assert exposure["CAD"] > 5 and exposure["USD"] > 50


def test_security_page_combines_market_data_with_own_trades(client):
    held = client.get("/portfolio/security?symbol=nvda&account_id=all").json()
    assert held["held"] and held["trades"] and held["closed_trades"] and len(held["prices"]) > 700
    assert held["technicals"]["trend_classification"]
    canadian = client.get("/portfolio/security?symbol=RY&account_id=all").json()
    assert (canadian["price_currency"], canadian["base_currency"]) == ("CAD", "USD")
    other = client.get("/portfolio/security?symbol=TSLA&account_id=all").json()
    assert not other["held"] and other["position"] is None and other["note"] == ""
    assert client.get("/portfolio/security?symbol=%3Cscript%3E").status_code == 422


def test_notes_are_saved_with_the_security(client):
    assert client.put("/ai/thesis/KO", json={"thesis": "Steady."}).status_code == 200
    assert client.get("/portfolio/security?symbol=KO&account_id=all").json()["note"] == "Steady."


def test_quotes_for_the_watchlist(client):
    rows = client.get("/portfolio/quotes?symbols=aapl,%20KO,,aapl").json()["trends"]
    assert [row["symbol"] for row in rows] == ["AAPL", "KO"] and rows[0]["price"] > 0


def test_watchlist_ids_stay_unique_after_a_deletion(client):
    first = client.get("/watchlist").json()
    client.delete(f"/watchlist/{first[0]['id']}")
    added = client.post("/watchlist", json={"symbol": " ko "}).json()
    ids = [row["id"] for row in client.get("/watchlist").json()]
    assert added["symbol"] == "KO" and len(ids) == len(set(ids))


def test_report_download_hides_amounts_by_default(client):
    answer = client.get("/portfolio/report.html?account_id=all")
    assert "attachment" in answer.headers["content-disposition"] and " USD" not in answer.text
    assert " USD" in client.get("/portfolio/report.html?account_id=all&hide_amounts=false").text
