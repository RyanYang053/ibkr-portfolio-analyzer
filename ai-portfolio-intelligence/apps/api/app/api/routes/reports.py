from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.api.account_deps import resolve_authorized_account_id
from app.api.auth_deps import Principal, get_current_principal
from app.api.deps import broker_not_configured_error, get_broker_adapter
from app.schemas.domain import DISCLAIMER, AIReport, utc_now
from app.services.ai.report_generator import generate_daily_portfolio_memo
from app.services.broker.base import BrokerAdapter
from app.services.data_quality.validation import validate_and_gate_snapshot
from app.services.risk.portfolio_risk import analyze_portfolio_risk
from app.services.tenant_scope import tenant_user_id

router = APIRouter(
    prefix="/reports",
    tags=["reports"],
    dependencies=[Depends(get_current_principal)],
)


def _data(adapter: BrokerAdapter, account_id: Optional[str], principal: Principal):
    try:
        active_id = resolve_authorized_account_id(account_id, adapter, principal)
        summary = adapter.get_account_summary(active_id)
        positions = adapter.get_positions(active_id)
        validate_and_gate_snapshot(summary, positions)
        return summary, positions
    except HTTPException:
        raise
    except Exception as exc:
        raise broker_not_configured_error(exc) from exc


@router.get("")
def list_reports(
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    summary, positions = _data(adapter, account_id, principal)
    reports = [generate_daily_portfolio_memo(summary, positions, user_id=tenant_user_id(principal))]

    from app.services.ai.report_cache import get_cached_report

    active_id = resolve_authorized_account_id(account_id, adapter, principal)
    cached = get_cached_report(
        "__PORTFOLIO__",
        user_id=tenant_user_id(principal),
        account_id=active_id,
        report_type="portfolio",
    )
    if cached:
        # Clone cached to modify safely
        cached = dict(cached)
        provenance_obj = None
        if "provenance" in cached:
            prov = dict(cached["provenance"])
            prov["cached_data"] = True
            cached["provenance"] = prov
            from app.schemas.domain import Provenance
            provenance_obj = Provenance(**prov)

        # Build markdown text for the cached AI memo
        md_lines = [
            f"# {cached.get('title', 'AI Daily Portfolio Memo')}",
            f"**Provider**: {cached.get('provider', 'deterministic')}",
            "",
            "## Summary",
            cached.get("portfolio_summary", ""),
            "",
            "## Holdings to Watch",
            ", ".join(cached.get("holdings_to_watch", [])) or "None",
            "",
            "## Possible Add Zones",
            "\n".join(f"- {zone}" for zone in cached.get("possible_add_zones", [])) or "None",
            "",
            "## Possible Trim Review Zones",
            "\n".join(f"- {zone}" for zone in cached.get("possible_trim_review_zones", [])) or "None",
        ]

        alerts = cached.get("risk_alerts", [])
        if alerts:
            md_lines.extend(["", "## Risk Alerts"])
            for alert in alerts:
                if isinstance(alert, dict):
                    md_lines.append(f"- **{alert.get('alert_type', 'Alert').replace('_', ' ').capitalize()}**: {alert.get('message', '')}")
                else:
                    md_lines.append(f"- {alert}")

        md_lines.extend(["", f"**Disclaimer**: {cached.get('disclaimer', DISCLAIMER)}"])

        reports.append(
            AIReport(
                report_type="ai_portfolio",
                title=cached.get("title", "AI Daily Portfolio Memo"),
                report_json=cached,
                report_markdown="\n".join(md_lines),
                data_timestamp=utc_now(),
                confidence=cached.get("confidence", "Medium"),
                missing_data=cached.get("missing_data", []),
                provenance=provenance_obj
            )
        )
    return reports



@router.post("/daily")
def daily(
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    summary, positions = _data(adapter, account_id, principal)
    return generate_daily_portfolio_memo(
        summary,
        positions,
        user_id=tenant_user_id(principal),
    )


@router.post("/weekly")
def weekly(
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    summary, positions = _data(adapter, account_id, principal)
    report = generate_daily_portfolio_memo(
        summary,
        positions,
        user_id=tenant_user_id(principal),
    )
    report.report_type = "weekly"
    report.title = "Weekly Investment Review"
    return report


@router.post("/stock/{symbol}")
def stock_report(
    symbol: str,
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    summary, positions = _data(adapter, account_id, principal)
    for position in positions:
        if position.symbol == symbol.upper():
            from app.services.ai.report_generator import _attach_authoritative_decision, _decision_packet_for_position
            from app.services.scoring.decision_engine import build_recommendation

            packet = _decision_packet_for_position(position, summary.account_id or "default")
            score_evidence = build_recommendation(position).model_dump()
            payload = {
                "symbol": symbol.upper(),
                "score_interpretation": score_evidence,
                "order_generated": False,
            }
            return _attach_authoritative_decision(payload, packet)
    return {"status": "not_found"}


@router.post("/risk")
def risk_report(
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    summary, positions = _data(adapter, account_id, principal)
    return {"report_type": "risk", "risk": analyze_portfolio_risk(summary, positions)}


def _maybe_html(report: dict, fmt: str):
    if fmt == "html":
        from fastapi.responses import HTMLResponse

        from app.services.reports.builders import render_report_html

        return HTMLResponse(content=render_report_html(report))
    return report


@router.post("/monthly")
def monthly_review(
    account_id: Optional[str] = None,
    format: str = "json",
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    """Monthly investment review (§22): performance, risk, allocation, process analytics."""
    summary, positions = _data(adapter, account_id, principal)
    risk_obj = analyze_portfolio_risk(summary, positions)
    risk = risk_obj.model_dump() if hasattr(risk_obj, "model_dump") else dict(risk_obj)
    journal_analytics = None
    try:
        from app.db.journal_repo import list_journal_entries
        from app.services.journal.analytics import compute_process_analytics

        active_id = resolve_authorized_account_id(account_id, adapter, principal)
        journal_analytics = compute_process_analytics(list_journal_entries(active_id))
    except Exception:  # noqa: BLE001
        journal_analytics = None

    from app.services.reports.builders import build_monthly_review

    report = build_monthly_review(
        account_id=str(getattr(summary, "account_id", account_id) or account_id or "default"),
        as_of=utc_now().isoformat(),
        summary=summary,
        risk=risk,
        journal_analytics=journal_analytics,
    )
    return _maybe_html(report, format)


@router.post("/trade-plan/{plan_id}")
def trade_plan_report(
    plan_id: str,
    format: str = "json",
    principal: Principal = Depends(get_current_principal),
):
    """Trade-plan report (§22): thesis, action, sizing, scenarios, readiness, decision."""
    from app.db.trade_plan_repo import get_trade_plan
    from app.services.reports.builders import build_trade_plan_report

    plan = get_trade_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"Unknown trade plan: {plan_id}")
    return _maybe_html(build_trade_plan_report(plan), format)
