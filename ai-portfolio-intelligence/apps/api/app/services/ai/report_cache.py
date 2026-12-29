"""The latest AI report for each security and portfolio, kept in the local database."""

from __future__ import annotations

from threading import RLock
from typing import Any

from app.db.state_store import get_state_store
from app.services.tenant_scope import scoped_record_key

_NAMESPACE, _KEY = "ai_reports", "cache"
_lock = RLock()


def _load_reports() -> dict[str, dict[str, Any]]:
    data = get_state_store().read_json(_NAMESPACE, _KEY, default={})
    return data if isinstance(data, dict) else {}


def get_cached_report(
    symbol: str, *, user_id: str, account_id: str, report_type: str = "stock"
) -> dict[str, Any] | None:
    return _load_reports().get(scoped_record_key(user_id, account_id, symbol.upper(), report_type))


def set_cached_report(
    symbol: str, report: dict[str, Any], *, user_id: str, account_id: str, report_type: str = "stock"
) -> None:
    key = scoped_record_key(user_id, account_id, symbol.upper(), report_type)
    with _lock:
        get_state_store().write_json(_NAMESPACE, _KEY, {**_load_reports(), key: report})
