"""A read-only Model Context Protocol server over the local portfolio.

It lets an AI app on this computer (Claude Desktop, Claude Code, Cursor, ...) ask for the
same figures the UI shows. The AI app starts this process and talks to it over standard
input and output, so no port is opened. There are no tools that change anything.

The protocol is newline-delimited JSON-RPC 2.0. The server needs only a few methods, so
they are implemented here instead of adding a dependency.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Any, Callable, TextIO

from app.version import __version__

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = (
    "Read-only analytics for the user's own Interactive Brokers portfolio, computed on their computer. "
    "Call get_portfolio_overview first. Returns are time-weighted unless a field says otherwise. A null value "
    "means the data needed to compute it is missing; say so rather than estimating it. Nothing here can place "
    "an order, and the figures are not investment advice."
)

# Fields that hold money. ``--hide-amounts`` removes them wherever they appear.
AMOUNT_FIELDS = frozenset(
    """net_liquidation cash market_value unrealized_pnl realized_pnl total_unrealized_pnl total_realized_pnl start_value
    end_value net_contributions market_gain dividends interest withholding_tax fees value_change quantity avg_cost
    dividends_12m withholding_12m interest_12m net_income_12m expected_dividends_12m received_12m expected_12m
    received_total estimated_loss value_at_risk_95 conditional_var_95 historical_var_95 historical_es_95
    filtered_historical_var_95 filtered_historical_es_95 proceeds cost_basis realized_gain_loss
    short_term_gain_loss long_term_gain_loss total_realized_gain_loss total_short_term total_long_term quantity_sold
    amount amount_base cost_basis_per_share proposed_value total_value unrealized_gain unrealized_loss loss
    short_term_loss price gain gain_base total_gain average_gain average_win average_loss""".split()
)


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    run: Callable[..., Any]
    properties: dict[str, dict[str, Any]]


_ACCOUNT = {
    "account_id": {
        "type": "string",
        "description": 'Account id from get_portfolio_overview, or "all" for every account combined (default).',
    }
}


def _context():
    from app.api.auth_deps import get_current_principal
    from app.api.deps import get_broker_adapter

    return get_broker_adapter(), get_current_principal()


def _plain(value: Any) -> Any:
    """Convert models, dates and enums to JSON values."""
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder(value)


def portfolio_overview(account_id: str = "all") -> dict[str, Any]:
    from app.api.routes.portfolio import _resolve_account_data
    from app.core.config import settings
    from app.services.risk.portfolio_risk import analyze_portfolio_risk

    adapter, principal = _context()
    summary, positions = _resolve_account_data(adapter, account_id, principal)
    risk = analyze_portfolio_risk(summary, positions)
    return {
        "is_demo_data": settings.broker_mode == "mock_ibkr_readonly",
        "accounts": [
            {"account_id": item.id, "name": item.account_alias, "currency": item.base_currency}
            for item in adapter.get_accounts()
        ],
        "account_id": account_id,
        "currency": summary.base_currency,
        "as_of": summary.data_timestamp,
        "net_liquidation": summary.net_liquidation,
        "cash": summary.cash,
        "cash_percent": risk.cash_percent,
        "total_unrealized_pnl": summary.total_unrealized_pnl,
        "position_count": len(positions),
        "top_5_concentration_percent": risk.top_5_concentration,
        "sector_exposure_percent": risk.sector_exposure,
        "alerts": [alert.message for alert in risk.alerts],
    }


def positions(account_id: str = "all") -> dict[str, Any]:
    from app.api.routes.portfolio import _resolve_account_data

    adapter, principal = _context()
    summary, rows = _resolve_account_data(adapter, account_id, principal)
    return {
        "currency": summary.base_currency,
        "positions": [
            {
                "symbol": row.symbol,
                "name": row.company_name,
                "type": row.asset_class,
                "sector": row.sector,
                "weight_percent": row.portfolio_weight,
                "quantity": row.quantity,
                "avg_cost": row.avg_cost,
                "market_price": row.market_price,
                "market_value": row.market_value,
                "unrealized_pnl": row.unrealized_pnl,
                "unrealized_percent": (
                    round((row.market_price / row.avg_cost - 1) * 100, 2) if row.avg_cost > 0 and row.quantity > 0 else None
                ),
                "currency": row.currency,
            }
            for row in sorted(rows, key=lambda item: -abs(item.market_value))
        ],
    }


def performance(account_id: str = "all", period: str = "1y", benchmark: str = "SPY") -> dict[str, Any]:
    from app.api.routes.portfolio import performance_report

    adapter, principal = _context()
    report = performance_report(account_id, period, benchmark, adapter, principal)
    keep = ("status", "currency", "period_start", "period_end", "benchmark", "summary", "value_bridge",
            "monthly_returns", "drawdowns", "broker_check", "methodology")
    return {name: report.get(name) for name in keep}


def risk(account_id: str = "all") -> dict[str, Any]:
    from app.api.routes.portfolio import get_advanced_portfolio_risk

    adapter, principal = _context()
    payload = _plain(get_advanced_portfolio_risk(account_id, adapter, principal))
    payload = payload.get("result", payload)
    drop = {"correlation_matrix", "methodology", "calculation_run_id", "component_volatility_daily",
            "marginal_volatility_daily", "marginal_volatility", "risk_contribution", "contribution_to_variance_percent",
            "heuristic_style_classification", "measured_factor_exposures", "factor_diagnostics", "data_quality"}
    return {name: value for name, value in payload.items() if name not in drop}


def income(account_id: str = "all") -> dict[str, Any]:
    from app.api.routes.portfolio import income_report

    adapter, principal = _context()
    report = income_report(account_id, adapter, principal)
    return {**report, "monthly": report["monthly"][-24:]}


def tax_lots(account_id: str) -> dict[str, Any]:
    from app.api.routes.portfolio import tax_lot_attribution

    adapter, principal = _context()
    payload = _plain(tax_lot_attribution(account_id, adapter, principal))
    return payload.get("result", payload)


TOOLS = [
    Tool("get_portfolio_overview", "Portfolio overview",
         "Accounts, total value, cash, sector exposure, concentration and policy alerts.", portfolio_overview, _ACCOUNT),
    Tool("get_positions", "Positions", "Every holding with weight, cost, price and unrealized gain.", positions, _ACCOUNT),
    Tool("get_performance", "Performance",
         "Time-weighted and money-weighted return against a benchmark, monthly returns, worst drawdowns, and what the "
         "change in value came from.", performance,
         {**_ACCOUNT,
          "period": {"type": "string", "enum": ["1m", "3m", "6m", "ytd", "1y", "3y", "all"], "description": "Default 1y."},
          "benchmark": {"type": "string", "description": "Ticker to compare with. Default SPY."}}),
    Tool("get_risk", "Risk",
         "Volatility, Sharpe, Sortino, beta, drawdown, value at risk, stress scenarios, factor exposures and each "
         "holding's share of total risk.", risk, _ACCOUNT),
    Tool("get_income", "Dividend income", "Dividends and interest received, withholding tax, and expected yearly income.",
         income, _ACCOUNT),
    Tool("get_tax_lots", "Tax lots",
         "Open lots and realized gains for one account (US lots or Canadian ACB, from the investor profile).", tax_lots,
         {"account_id": {"type": "string", "description": "One account id. Tax lots are kept per account."}}),
]


def hide_amounts_in(value: Any) -> Any:
    if isinstance(value, dict):
        return {name: hide_amounts_in(item) for name, item in value.items() if name not in AMOUNT_FIELDS}
    if isinstance(value, list):
        return [hide_amounts_in(item) for item in value]
    return value


class Server:
    def __init__(self, *, hide_amounts: bool = False) -> None:
        self.hide_amounts = hide_amounts
        self.tools = {tool.name: tool for tool in TOOLS}

    def handle(self, message: Any) -> dict[str, Any] | None:
        """Answer one JSON-RPC message. Notifications get no reply."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or "method" not in message:
            identity = message.get("id") if isinstance(message, dict) else None
            return _error(identity, -32600, "Invalid request")
        identity = message.get("id")
        if identity is None:
            return None
        method, params = message["method"], message.get("params") or {}
        if method == "initialize":
            asked = params.get("protocolVersion")
            return _result(
                identity,
                {
                    "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "portfolio-analyzer", "title": "Portfolio Analyzer", "version": __version__},
                    "instructions": INSTRUCTIONS,
                },
            )
        if method == "ping":
            return _result(identity, {})
        if method == "tools/list":
            return _result(identity, {"tools": [_describe(tool) for tool in TOOLS]})
        if method == "tools/call":
            return self._call(identity, params)
        return _error(identity, -32601, f"Unknown method: {method}")

    def _call(self, identity: Any, params: dict[str, Any]) -> dict[str, Any]:
        tool = self.tools.get(params.get("name", ""))
        if tool is None:
            return _error(identity, -32602, f"Unknown tool: {params.get('name')}")
        arguments = params.get("arguments") or {}
        unknown = set(arguments) - set(tool.properties)
        if unknown or not all(isinstance(value, str) for value in arguments.values()):
            return _error(identity, -32602, f"Invalid arguments for {tool.name}")
        try:
            payload = _plain(tool.run(**arguments))
        except Exception as exc:  # noqa: BLE001 - reported to the model, which can correct the call
            return _result(identity, {"content": [{"type": "text", "text": _reason(exc)}], "isError": True})
        if self.hide_amounts:
            payload = {**hide_amounts_in(payload), "note": "Money amounts are hidden by the user's settings."}
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return _result(identity, {"content": [{"type": "text", "text": text}], "isError": False})


def _describe(tool: Tool) -> dict[str, Any]:
    required = ["account_id"] if tool.name == "get_tax_lots" else []
    return {
        "name": tool.name,
        "title": tool.title,
        "description": tool.description,
        "inputSchema": {
            "type": "object", "properties": tool.properties, "required": required, "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    }


def _reason(exc: Exception) -> str:
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        return " ".join(str(detail[name]) for name in ("message", "next_step") if detail.get(name)) or str(detail)
    return str(detail or exc) or type(exc).__name__


def _result(identity: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": identity, "result": result}


def _error(identity: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": identity, "error": {"code": code, "message": message}}


def run_stdio(*, hide_amounts: bool = False, source: TextIO | None = None, sink: TextIO | None = None) -> int:
    output = sink or sys.stdout
    # Anything a library prints would corrupt the protocol stream, so it goes to stderr.
    sys.stdout = sys.stderr

    from app.core.desktop_bootstrap import bootstrap_desktop_persistence
    from app.db.broker_config_repo import apply_persisted_broker_config

    bootstrap_desktop_persistence()
    apply_persisted_broker_config()
    server = Server(hide_amounts=hide_amounts)
    for line in source or sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply: dict[str, Any] | None = _error(None, -32700, "Parse error")
        else:
            reply = server.handle(message)
        if reply is not None:
            output.write(json.dumps(reply, ensure_ascii=False) + "\n")
            output.flush()
    return 0
