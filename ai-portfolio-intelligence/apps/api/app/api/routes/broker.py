from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.account_deps import ensure_account_access, filter_accounts_for_principal
from app.api.auth_deps import Principal, get_current_principal, require_scope
from app.api.deps import broker_not_configured_error, get_broker_adapter
from app.core.audit import log_audit_action
from app.core.config import settings
from app.services.broker.base import BrokerAdapter
from app.services.broker.ibkr_readonly import configure_runtime_ibkr, get_runtime_ibkr_config

router = APIRouter(
    prefix="/broker",
    tags=["broker-readonly"],
    dependencies=[Depends(get_current_principal)],
)


BROKER_MODES = ("flex_readonly", "ibkr_readonly", "mock_ibkr_readonly")
MAX_FLEX_BYTES = 64 * 1024 * 1024


class BrokerConfigureRequest(BaseModel):
    mode: str = "ibkr_readonly"
    host: str = "127.0.0.1"
    port: int = Field(default=4002, ge=1, le=65535)
    client_id: int = Field(default=10, ge=1, le=999999)
    account_id: Optional[str] = None


@router.get("/status")
def status(adapter: BrokerAdapter = Depends(get_broker_adapter)) -> dict[str, str]:
    return adapter.health_check()


@router.post("/configure-readonly", dependencies=[Depends(require_scope("configuration:write"))])
def configure_readonly(
    payload: BrokerConfigureRequest,
    principal: Principal = Depends(get_current_principal),
) -> dict[str, object]:
    if payload.mode not in BROKER_MODES:
        raise HTTPException(status_code=400, detail=f"Invalid broker mode. Must be one of {', '.join(BROKER_MODES)}.")
    if payload.host not in set(settings.allowed_ibkr_hosts):
        raise HTTPException(status_code=400, detail="IBKR host is not permitted")

    settings.broker_mode = payload.mode
    configure_runtime_ibkr(payload.host, payload.port, payload.client_id, payload.account_id)
    log_audit_action(
        action="broker_configured",
        object_type="configuration",
        object_id=payload.mode,
        actor_id=principal.user_id,
        account_id=payload.account_id,
        metadata={"host": payload.host, "port": payload.port, "client_id": payload.client_id, "account_id": payload.account_id},
    )
    from app.db.broker_config_repo import save_runtime_config

    save_runtime_config(
        {
            "mode": payload.mode,
            "host": payload.host,
            "port": payload.port,
            "client_id": payload.client_id,
            "account_id": payload.account_id,
            "configured_by": principal.user_id,
        }
    )
    config = get_runtime_ibkr_config()
    return {
        "configured": True,
        "mode": payload.mode,
        "host": config["host"],
        "port": config["port"],
        "client_id": config["client_id"],
        "account_id": config["account_id"],
        "read_only": True,
        "trading": "disabled",
    }


@router.post("/sync-readonly", dependencies=[Depends(require_scope("portfolio:sync"))])
def sync_readonly(
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, object]:
    try:
        from app.services.broker.flex_query import flex_activity_query_configured
        from app.services.portfolio.transaction_store import sync_transactions

        accounts = adapter.get_accounts()
        flex_report = None
        if settings.broker_mode != "mock_ibkr_readonly" and flex_activity_query_configured():
            # One report covers every account, so it is downloaded once.
            flex_report = sync_flex_service(principal)
        transaction_counts: dict[str, int] = {}
        coverage_reports: dict[str, object] = {}
        batch_ids: dict[str, str] = {}
        for account in accounts:
            synced, coverage = sync_transactions(adapter, account.id, include_flex=False)
            transaction_counts[account.id] = len(synced)
            coverage_reports[account.id] = coverage
            from app.db.broker_sync_batch_repo import create_broker_sync_batch

            batch = create_broker_sync_batch(
                account_id=account.id,
                source="ibkr_readonly_sync",
                row_count=len(synced),
                period_start=coverage.coverage_start,
                period_end=coverage.coverage_end,
                imported_sections=coverage.imported_sections,
            )
            batch_ids[account.id] = batch.batch_id
        return {
            "status": "synced_readonly",
            "accounts": accounts,
            "transaction_counts": transaction_counts,
            "ledger_coverage": coverage_reports,
            "batch_ids": batch_ids,
            "flex_report": flex_report,
            "trading": "disabled",
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise broker_not_configured_error(exc) from exc


@router.get("/accounts")
def accounts(
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    try:
        broker_accounts = adapter.get_accounts()
        allowed_ids = filter_accounts_for_principal([account.id for account in broker_accounts], principal)
        return [account for account in broker_accounts if account.id in allowed_ids]
    except Exception as exc:
        raise broker_not_configured_error(exc) from exc


@router.get("/accounts/{account_id}/summary")
def account_summary(
    account_id: str,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    ensure_account_access(account_id, principal)
    try:
        return adapter.get_account_summary(account_id)
    except Exception as exc:
        raise broker_not_configured_error(exc) from exc


@router.get("/accounts/{account_id}/positions")
def positions(
    account_id: str,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    ensure_account_access(account_id, principal)
    try:
        return adapter.get_positions(account_id)
    except Exception as exc:
        raise broker_not_configured_error(exc) from exc


def _activate_flex_mode(principal: Principal) -> None:
    from app.db.broker_config_repo import load_runtime_config, save_runtime_config

    settings.broker_mode = "flex_readonly"
    save_runtime_config({**(load_runtime_config() or {}), "mode": "flex_readonly", "configured_by": principal.user_id})


def _finish_flex_import(payload: str, principal: Principal, *, source: str, query_id: str | None = None) -> dict[str, object]:
    from app.db.broker_sync_batch_repo import create_broker_sync_batch
    from app.services.broker.flex_statement import FlexParseError
    from app.services.broker.flex_store import import_flex_report

    try:
        results = import_flex_report(payload, query_id=query_id)
    except FlexParseError as exc:
        raise HTTPException(status_code=422, detail={"code": "FLEX_REPORT_INVALID", "message": str(exc)}) from exc
    for item in results:
        create_broker_sync_batch(
            account_id=item.account_id,
            source=source,
            row_count=item.transactions,
            period_start=item.period_start,
            period_end=item.period_end,
            imported_sections=["flex_cash_ledger"],
            rejected_row_count=len(item.rejected_rows),
        )
    # A gateway user keeps the live connection and gains the history; anyone else now
    # has a real portfolio to look at.
    if settings.broker_mode != "ibkr_readonly" or not _gateway_reachable():
        _activate_flex_mode(principal)
    log_audit_action(
        action="flex_report_imported",
        object_type="portfolio",
        object_id=source,
        actor_id=principal.user_id,
        metadata={"accounts": len(results), "transactions": sum(item.transactions for item in results)},
    )
    return {"status": "imported", "mode": settings.broker_mode, "accounts": [item.as_dict() for item in results]}


def _gateway_reachable() -> bool:
    from app.services.broker.ibkr_readonly import IBKRReadOnlyAdapter

    return IBKRReadOnlyAdapter().health_check().get("status") == "reachable"


@router.post("/flex/import", dependencies=[Depends(require_scope("portfolio:sync"))])
async def import_flex_file(request: Request, principal: Principal = Depends(get_current_principal)) -> dict[str, object]:
    """Import an Activity Flex report. The request body is the XML file itself."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_FLEX_BYTES:
            raise HTTPException(status_code=413, detail="The file is larger than 64 MB. Export a shorter period.")
        chunks.append(chunk)
    try:
        payload = b"".join(chunks).decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="The file is not text. Export the Flex Query as XML.") from exc
    if not payload.strip():
        raise HTTPException(status_code=422, detail="The file is empty.")
    return await run_in_threadpool(_finish_flex_import, payload, principal, source="flex_file")


@router.post("/flex/sync", dependencies=[Depends(require_scope("portfolio:sync"))])
def sync_flex_service(principal: Principal = Depends(get_current_principal)) -> dict[str, object]:
    """Download the saved Flex Query with the saved token and import it."""
    from app.services.broker.flex_query import configured_flex_query_id, download_flex_report

    try:
        payload = download_flex_report()
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail={"code": "FLEX_SYNC_FAILED", "message": str(exc)}) from exc
    return _finish_flex_import(payload, principal, source="ibkr_flex_query", query_id=configured_flex_query_id())


class FlexQueryIdRequest(BaseModel):
    query_id: str = Field(pattern=r"^\d{3,12}$")


@router.put("/flex/query-id", dependencies=[Depends(require_scope("configuration:write"))])
def save_flex_query_id(payload: FlexQueryIdRequest) -> dict[str, object]:
    from app.db.app_settings_repo import set_setting
    from app.services.broker.flex_query import FLEX_QUERY_ID_SETTING

    set_setting(settings.desktop_owner_id, FLEX_QUERY_ID_SETTING, payload.query_id)
    return {"query_id": payload.query_id}


@router.get("/flex/status")
def flex_status() -> dict[str, object]:
    from app.services.broker import flex_store
    from app.services.broker.flex_query import configured_flex_query_id, configured_flex_token
    from app.services.portfolio.ledger_coverage import load_ledger_coverage

    accounts = []
    for account_id in flex_store.imported_account_ids():
        record = flex_store.read_account_record(account_id) or {}
        coverage = load_ledger_coverage(account_id)
        accounts.append(
            {
                "account_id": account_id,
                "alias": record.get("alias"),
                "base_currency": record.get("base_currency"),
                "as_of": record.get("as_of"),
                "imported_at": record.get("imported_at"),
                "missing_sections": record.get("missing_sections", []),
                "covered_periods": coverage.covered_periods if coverage else [],
                "ledger_status": coverage.status if coverage else "missing",
            }
        )
    return {
        "token_configured": bool(configured_flex_token()),
        "query_id": configured_flex_query_id(),
        "accounts": accounts,
    }


@router.delete("/flex/imported", dependencies=[Depends(require_scope("configuration:write"))])
def delete_imported(principal: Principal = Depends(get_current_principal)) -> dict[str, object]:
    """Remove every imported Flex account from this device."""
    from app.services.broker.flex_store import delete_imported_accounts

    removed = delete_imported_accounts()
    log_audit_action(
        action="flex_data_deleted", object_type="portfolio", object_id="flex", actor_id=principal.user_id,
        metadata={"accounts": removed},
    )
    return {"removed_accounts": removed}


@router.get("/accounts/{account_id}/transactions")
def transactions(
    account_id: str,
    days: int = Query(default=365, ge=1, le=7300),
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
):
    ensure_account_access(account_id, principal)
    from app.services.portfolio.transaction_store import get_transactions as load_stored_transactions

    end_date = date.today()
    start_date = end_date - timedelta(days=days)
    try:
        stored = load_stored_transactions(account_id, start_date, end_date)
        if stored:
            return stored
        return adapter.get_transactions(account_id, end_date - timedelta(days=90), end_date)
    except Exception as exc:
        raise broker_not_configured_error(exc) from exc
