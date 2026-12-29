from app.services.broker.mock_ibkr import MockIBKRAdapter
from app.services.risk.portfolio_risk import analyze_portfolio_risk
from app.services.scoring.stock_score import score_stock


def test_mock_ibkr_portfolio_contains_required_sample_symbols_and_classifications():
    adapter = MockIBKRAdapter()

    positions = adapter.get_positions("MOCK-001")
    by_symbol = {position.symbol: position for position in positions}

    assert {"QQQ", "SPY", "MSFT", "META", "GOOGL", "NVDA", "JPM", "KO", "TLT", "GLD", "IONQ"}.issubset(by_symbol)
    assert by_symbol["QQQ"].is_etf is True
    assert by_symbol["SPY"].stock_type == "etf"
    assert by_symbol["MSFT"].stock_type == "mega_cap_quality"
    assert by_symbol["IONQ"].is_speculative is True
    assert by_symbol["IONQ"].stock_type == "speculative_growth"
    assert by_symbol["TLT"].sector == "Fixed Income"


def test_portfolio_risk_flags_concentration_and_speculative_exposure():
    adapter = MockIBKRAdapter()
    summary = adapter.get_account_summary("MOCK-001")
    positions = adapter.get_positions("MOCK-001")
    limits = {"max_sector_weight": 25.0, "max_speculative_weight": 0.5}

    risk = analyze_portfolio_risk(summary, positions, policy=limits)

    assert 0 <= risk.risk_score <= 100
    assert risk.herfindahl_concentration_score > 0
    assert risk.herfindahl_concentration_label in {"Diversified", "Moderate concentration", "High concentration", "Very concentrated"}
    assert risk.total_value == summary.net_liquidation
    assert "Technology" in risk.sector_exposure
    assert any(alert.alert_type == "sector_concentration" for alert in risk.alerts)
    assert any(alert.alert_type == "speculative_exposure" for alert in risk.alerts)


def test_diversified_funds_do_not_trigger_single_stock_or_sector_alerts():
    adapter = MockIBKRAdapter()
    summary = adapter.get_account_summary("MOCK-001")
    funds = [
        position.model_copy(update={"market_value": summary.net_liquidation * 0.9})
        for position in adapter.get_positions("MOCK-001")
        if position.symbol == "SPY"
    ]

    alerts = {alert.alert_type for alert in analyze_portfolio_risk(summary, funds).alerts}

    assert "single_name_concentration" not in alerts
    assert "sector_concentration" not in alerts


def test_stock_scoring_uses_stock_type_specific_model():
    adapter = MockIBKRAdapter()
    positions = {position.symbol: position for position in adapter.get_positions("MOCK-001")}

    etf_score = score_stock(positions["QQQ"])
    speculative_score = score_stock(positions["IONQ"])

    assert etf_score.stock_type == "etf"
    assert "portfolio_fit" in etf_score.sub_scores
    assert speculative_score.stock_type == "speculative_growth"
    assert "portfolio_fit" in speculative_score.sub_scores
    assert etf_score.final_score is not None
    assert speculative_score.final_score is not None
    assert etf_score.interpretation in {"Excellent", "Good", "Mixed", "Weak", "Broken/high-risk"}
    assert speculative_score.interpretation in {"Excellent", "Good", "Mixed", "Weak", "Broken/high-risk"}
