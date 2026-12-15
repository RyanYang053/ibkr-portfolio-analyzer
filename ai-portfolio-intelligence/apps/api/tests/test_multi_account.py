from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


def test_multi_account_and_consolidation(monkeypatch):
    # Consolidation logic is under test here, not the live FX feed: pin a fixture
    # CAD/USD quote so the test is deterministic and works offline.
    from datetime import datetime, timedelta, timezone

    from app.services.broker import ibkr_readonly

    def _fixture_fx(pair):
        now = datetime.now(timezone.utc)
        rate = {("CAD", "USD"): 0.73, ("USD", "CAD"): 1 / 0.73}.get(pair, 1.0)
        return ibkr_readonly.FxQuote(rate=rate, source="test_fixture", observed_at=now, expires_at=now + timedelta(seconds=60))

    monkeypatch.setattr(ibkr_readonly, "_fetch_current_fx_quote", _fixture_fx)
    monkeypatch.setattr(ibkr_readonly, "_fx_cache", {})
    # Force mock mode for test isolation
    orig_mode = settings.broker_mode
    settings.broker_mode = "mock_ibkr_readonly"
    try:
        client = TestClient(app)
        
        # 1. Test specific account query
        res = client.get("/portfolio/summary?account_id=MOCK-001")
        assert res.status_code == 200
        data = res.json()
        assert data["summary"]["account_id"] == "MOCK-001"
        assert len(data["positions"]) > 0
        
        # 2. Test consolidated account query
        res_all = client.get("/portfolio/summary?account_id=all")
        assert res_all.status_code == 200
        data_all = res_all.json()
        assert data_all["summary"]["account_id"] == "all"
        
        # 3. Test consolidated positions
        res_pos = client.get("/portfolio/positions?account_id=all")
        assert res_pos.status_code == 200
        positions = res_pos.json()
        assert len(positions) > 0
        assert all(p["account_id"] == "all" for p in positions)
        
        # 4. Test consolidated PnL history
        res_pnl = client.get("/portfolio/pnl-history?account_id=all")
        assert res_pnl.status_code == 200
        
        # 5. Record consolidated PnL snapshot
        res_record = client.post("/portfolio/pnl-history/record?account_id=all")
        assert res_record.status_code == 200
        assert res_record.json()["net_liquidation"] > 0
        
    finally:
        settings.broker_mode = orig_mode


def test_tax_lots_returns_explicit_503_when_historical_fx_is_unavailable(monkeypatch):
    """Missing historical FX must surface as a clear, retryable 503, never a bare 500."""
    from app.services.portfolio import tax_lots

    def _fx_down(*args, **kwargs):
        raise RuntimeError("Request failed for historical FX")

    monkeypatch.setattr(tax_lots, "build_tax_lot_attribution", _fx_down)
    orig_mode = settings.broker_mode
    settings.broker_mode = "mock_ibkr_readonly"
    try:
        res = TestClient(app).get("/portfolio/tax-lots?account_id=MOCK-001")
    finally:
        settings.broker_mode = orig_mode
    assert res.status_code == 503
    assert res.json()["detail"]["code"] == "FX_CONVERSION_FAILED"
