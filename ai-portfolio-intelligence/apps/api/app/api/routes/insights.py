"""Reports behind the Holdings, Taxes, Trades and Rebalance pages."""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.account_deps import resolve_authorized_account_ids
from app.api.auth_deps import Principal, get_current_principal, require_scope
from app.api.deps import get_broker_adapter
from app.api.routes.portfolio import _resolve_account_data
from app.services.broker.base import BrokerAdapter
from app.services.broker.ibkr_readonly import get_exchange_rate
from app.services.tenant_scope import tenant_user_id

router = APIRouter(prefix="/portfolio", tags=["portfolio"], dependencies=[Depends(get_current_principal)])

TARGETS_KEY = "rebalance_targets"
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9 .\-=^/]{0,29}")


class RebalanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    targets: dict[str, float] = Field(max_length=2000)
    contribution: float = Field(default=0.0, ge=0, le=1e12)
    allow_sells: bool = True
    drift_band: float = Field(default=0.0, ge=0, le=50)


class TargetsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    targets: dict[str, float] = Field(max_length=2000)


def _transactions(adapter: BrokerAdapter, account_id: str):
    from app.services.portfolio.transaction_store import get_transactions, sync_transactions

    rows = get_transactions(account_id)
    if not rows and account_id != "all":
        sync_transactions(adapter, account_id)
        rows = get_transactions(account_id)
    return rows


@router.get("/trades")
def trade_report(
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Closed trades with win rate and profit factor, plus the transaction ledger."""
    from app.services.market_data.fx_store import make_transaction_fx_resolver
    from app.services.portfolio.account_scope import analytics_scope_id
    from app.services.portfolio.trade_report import build_trade_report

    summary, _positions = _resolve_account_data(adapter, account_id, principal)
    active_id = analytics_scope_id(account_id, summary.account_id, adapter)
    return build_trade_report(
        active_id, _transactions(adapter, active_id), summary.base_currency, make_transaction_fx_resolver()
    )


@router.get("/tax-report")
def tax_report(
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Realized gains by year, open lots and harvestable losses. Tax rules apply per account."""
    from app.services.market_data.fx_store import make_transaction_fx_resolver
    from app.services.portfolio.tax_report import Jurisdiction, build_tax_report
    from app.services.suitability.engine import get_investor_profile

    names = {item.id: item for item in adapter.get_accounts()}
    everywhere = resolve_authorized_account_ids(adapter, principal, "all")
    ledgers = {item: _transactions(adapter, item) for item in everywhere}
    related = [txn for rows in ledgers.values() for txn in rows]
    reports = []
    for active_id in resolve_authorized_account_ids(adapter, principal, account_id):
        summary, positions = _resolve_account_data(adapter, active_id, principal)
        profile = get_investor_profile(active_id, user_id=tenant_user_id(principal))
        residency: dict[str, Jurisdiction] = {"US": "US", "Canada": "CA"}
        try:
            reports.append(
                build_tax_report(
                    active_id,
                    names[active_id].account_alias if active_id in names else active_id,
                    ledgers.get(active_id, []),
                    positions,
                    reporting_currency=summary.base_currency,
                    jurisdiction=residency.get(profile.tax_residency, "OTHER"),
                    fx_resolver=make_transaction_fx_resolver(),
                    current_rate=get_exchange_rate,
                    related_transactions=related,
                    as_of=min(summary.data_timestamp.date(), date.today()),
                )
            )
        except RuntimeError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "FX_CONVERSION_FAILED",
                    "message": "Exchange rates needed for lots in another currency are unavailable.",
                    "next_step": "Check the internet connection and try again.",
                },
            ) from exc
    return {"accounts": reports}


@router.get("/price-trends")
def price_trends(
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Day, month and year change of each holding with a sparkline."""
    from app.services.market_data.provider import MarketDataProvider, synthetic_data_enabled
    from app.services.portfolio.price_trends import build_price_trends

    _summary, positions = _resolve_account_data(adapter, account_id, principal)
    provider = MarketDataProvider(allow_mock=synthetic_data_enabled())
    return build_price_trends(positions, provider.get_historical_prices, as_of=date.today())


@router.get("/quotes")
def quotes(symbols: str) -> dict[str, Any]:
    """The same for a comma-separated list of tickers, used by the watchlist."""
    from app.services.market_data.provider import MarketDataProvider, synthetic_data_enabled
    from app.services.market_data.symbols import market_symbol
    from app.services.portfolio.price_trends import load_trends

    names = list(dict.fromkeys(name.strip().upper() for name in symbols.split(",") if SYMBOL.fullmatch(name.strip().upper())))
    provider = MarketDataProvider(allow_mock=synthetic_data_enabled())
    return load_trends(
        [(name, None, market_symbol(name)) for name in names[:100]], provider.get_historical_prices, as_of=date.today()
    )


@router.get("/security")
def security(
    symbol: str,
    account_id: Optional[str] = None,
    con_id: Optional[int] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Price history with the user's own trades, dividends, fundamentals, news and note."""
    from app.services.market_data.fx_store import make_transaction_fx_resolver
    from app.services.market_data.provider import synthetic_data_enabled
    from app.services.portfolio.account_scope import analytics_scope_id
    from app.services.portfolio.security_report import build_security_report

    name = symbol.strip().upper()
    if not SYMBOL.fullmatch(name):
        raise HTTPException(status_code=422, detail="That is not a valid ticker.")
    summary, positions = _resolve_account_data(adapter, account_id, principal)
    matches = [row for row in positions if row.symbol.upper() == name and con_id in {None, row.con_id}]
    active_id = analytics_scope_id(account_id, summary.account_id, adapter)
    return build_security_report(
        name,
        matches,
        _transactions(adapter, active_id),
        summary.base_currency,
        make_transaction_fx_resolver(),
        allow_mock=synthetic_data_enabled(),
        user_id=tenant_user_id(principal),
        as_of=date.today(),
    )


@router.get("/report.html", response_class=HTMLResponse)
def download_report(
    account_id: str = "all",
    hide_amounts: bool = True,
    benchmark: str = "SPY",
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> HTMLResponse:
    """The one-page report as a file. Without amounts it is safe to share."""
    from app.services.reports.html_report import build_report

    resolve_authorized_account_ids(adapter, principal, account_id)
    page = build_report(account_id=account_id, hide_amounts=hide_amounts, benchmark=benchmark.strip().upper()[:12] or "SPY")
    return HTMLResponse(page, headers={"Content-Disposition": 'attachment; filename="portfolio-report.html"'})


@router.get("/rebalance-plan")
def rebalance_state(
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Current weights and the saved targets."""
    from app.db.app_settings_repo import get_setting
    from app.services.portfolio.rebalancer import position_key

    summary, positions = _resolve_account_data(adapter, account_id, principal)
    total = summary.net_liquidation or 1.0
    saved = get_setting("local", f"{TARGETS_KEY}:{summary.account_id}") or {}
    return {
        "account_id": summary.account_id,
        "currency": summary.base_currency,
        "total_value": summary.net_liquidation,
        "cash": summary.cash,
        "saved": bool(saved),
        "holdings": [
            {
                "key": position_key(position),
                "symbol": position.symbol,
                "name": position.company_name,
                "asset_class": position.asset_class,
                "current_percent": round(
                    position.market_value * get_exchange_rate(position.currency, summary.base_currency) / total * 100.0, 2
                ),
                "target_percent": saved.get(position_key(position)),
            }
            for position in sorted(positions, key=lambda item: -abs(item.portfolio_weight))
            if position.quantity > 0 and position.market_price > 0
        ],
    }


@router.put("/rebalance-targets", dependencies=[Depends(require_scope("portfolio:write"))])
def save_targets(
    body: TargetsUpdate,
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    from app.db.app_settings_repo import set_setting

    summary, _positions = _resolve_account_data(adapter, account_id, principal)
    if any(not 0 <= value <= 100 for value in body.targets.values()) or sum(body.targets.values()) > 100.0 + 1e-6:
        raise HTTPException(status_code=422, detail="Targets must be between 0% and 100% and add up to at most 100%.")
    set_setting("local", f"{TARGETS_KEY}:{summary.account_id}", body.targets)
    return {"account_id": summary.account_id, "saved": bool(body.targets)}


@router.post("/rebalance-plan")
def rebalance_plan(
    body: RebalanceRequest,
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Whole-share trades that move the account toward the targets. Never sent to IBKR."""
    from app.services.portfolio.rebalancer import RebalanceError, build_rebalance_plan

    summary, positions = _resolve_account_data(adapter, account_id, principal)
    try:
        plan = build_rebalance_plan(
            positions,
            summary.cash,
            summary.base_currency,
            body.targets,
            lambda currency: get_exchange_rate(currency, summary.base_currency),
            contribution=body.contribution,
            allow_sells=body.allow_sells,
            drift_band=body.drift_band,
        )
    except RebalanceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"account_id": summary.account_id, **plan}
