from __future__ import annotations

import csv
import io
import math
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional

import httpx

from app.core.config import is_desktop_local, settings
from app.schemas.domain import Transaction
from app.services.secrets.secret_store import get_secret_store

FLEX_SEND_URL = "https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService/SendRequest"
FLEX_GET_URL = "https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService/GetStatement"
# IBKR rejects requests without a recognisable client string.
FLEX_HEADERS = {"User-Agent": "Java"}

FLEX_QUERY_ID_SETTING = "ibkr_flex_query_id"

# "Please try again shortly" codes, with how long to wait before asking again.
FLEX_RETRY_SECONDS = {
    "1001": 5.0,  # could not be generated at this time
    "1004": 5.0,  # incomplete
    "1005": 5.0,  # settlement data not ready
    "1006": 5.0,  # FIFO P/L data not ready
    "1007": 5.0,  # MTM P/L data not ready
    "1008": 5.0,  # MTM and FIFO P/L data not ready
    "1009": 5.0,  # server under heavy load
    "1018": 10.0,  # too many requests from this token
    "1019": 3.0,  # generation in progress
    "1021": 5.0,  # could not be retrieved at this time
}
FLEX_ERROR_HINTS = {
    "1010": "This is a legacy Flex Query. Recreate it as an Activity Flex Query.",
    "1012": "The Flex token has expired. Generate a new one in Client Portal and save it again.",
    "1013": "The Flex token is restricted to another IP address.",
    "1014": "The query ID is not valid. Copy it from the info icon next to your Activity Flex Query.",
    "1015": "The Flex token is not valid. Copy it again from Client Portal.",
}

ACTIVITY_TYPE_MAP = {
    "deposits": "deposit",
    "deposit": "deposit",
    "contributions": "contribution",
    "contribution": "contribution",
    "withdrawals": "withdrawal",
    "withdrawal": "withdrawal",
    "distributions": "distribution",
    "distribution": "distribution",
    "transfers in": "transfer_in",
    "transfer in": "transfer_in",
    "transfers out": "transfer_out",
    "transfer out": "transfer_out",
    "dividends": "dividend",
    "dividend": "dividend",
    "interest": "interest",
    "fees": "fee",
    "fee": "fee",
    "commissions": "fee",
    "commission": "fee",
    "trades": "buy",
    "trade": "buy",
    "buy": "buy",
    "sell": "sell",
    "corp actions": "corporate_action",
    "corporate actions": "corporate_action",
    "corporate action": "corporate_action",
    "fx": "fx",
    "forex": "fx",
}


@dataclass
class FlexParseResult:
    transactions: list[Transaction] = field(default_factory=list)
    rejected_rows: list[dict[str, Any]] = field(default_factory=list)
    imported_sections: list[str] = field(default_factory=list)
    report_period_start: Optional[date] = None
    report_period_end: Optional[date] = None
    query_id: Optional[str] = None
    generated_at: Optional[datetime] = None
    account_id: Optional[str] = None

    @property
    def rejected_row_count(self) -> int:
        return len(self.rejected_rows)


def configured_flex_token() -> str | None:
    if is_desktop_local():
        try:
            stored = get_secret_store().get("ibkr_flex_token")
        except RuntimeError:
            # A container or a bare Linux session has no keychain; the environment variable serves there.
            stored = None
        return stored or settings.ibkr_flex_token
    return settings.ibkr_flex_token


def flex_activity_query_configured() -> bool:
    return bool(configured_flex_token() and configured_flex_query_id())


def _normalize_key(value: str) -> str:
    return " ".join(value.strip().lower().replace("_", " ").split())


def _map_flex_action(row: dict[str, str]) -> str | None:
    activity = _normalize_key(row.get("ActivityType") or row.get("TransactionType") or row.get("Type") or "")
    description = _normalize_key(row.get("Description") or row.get("ActivityDescription") or "")

    # IBKR uses one type for both directions ("Deposits/Withdrawals") and describes tax
    # as a dividend, so the signed amount decides whenever the row has one.
    amount = _parse_strict_float(str(row.get("Amount") or row.get("NetCash") or ""))
    if amount is not None and activity not in {"withdrawal", "withdrawals"}:
        from app.services.broker.flex_statement import classify_cash_row

        signed_action = classify_cash_row(activity, amount)
        if signed_action is not None:
            return signed_action

    if activity in ACTIVITY_TYPE_MAP:
        return ACTIVITY_TYPE_MAP[activity]

    for token, action in ACTIVITY_TYPE_MAP.items():
        if token and token in activity:
            return action

    description_rules = [
        ("electronic fund transfer deposit", "deposit"),
        ("fund transfer in", "transfer_in"),
        ("fund transfer out", "transfer_out"),
        ("wire deposit", "deposit"),
        ("wire withdrawal", "withdrawal"),
        ("withdrawal", "withdrawal"),
        ("deposit", "deposit"),
        ("dividend", "dividend"),
        ("interest", "interest"),
        ("commission", "fee"),
        ("fee", "fee"),
        ("stock split", "corporate_action"),
        ("spinoff", "corporate_action"),
        ("merger", "corporate_action"),
    ]
    for phrase, action in description_rules:
        if phrase in description:
            return action

    return None


def _parse_float(value: str | None, default: float = 0.0) -> float:
    if value in (None, "", "N/A"):
        return default
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return default


def _parse_strict_float(value: str | None) -> float | None:
    if value in (None, "", "N/A"):
        return None
    try:
        parsed = float(str(value).replace(",", ""))
    except ValueError:
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _resolve_execution_action(row: dict[str, str], mapped_action: str) -> tuple[str | None, Optional[str]]:
    side = (row.get("BuySell") or row.get("Buy/Sell") or row.get("Side") or "").strip().upper()
    if side in {"B", "BUY"}:
        return "buy", None
    if side in {"S", "SELL"}:
        return "sell", None
    if mapped_action not in {"buy", "sell"}:
        return mapped_action, None
    quantity = _parse_strict_float(str(row.get("Quantity") or row.get("TradeQuantity") or ""))
    if quantity is None:
        return None, "invalid_numeric_field"
    return ("buy" if quantity > 0 else "sell"), None


def _parse_flex_date(value: str | None) -> Optional[date]:
    if not value:
        return None
    text = value.strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:10] if fmt == "%Y-%m-%d" else text[:8], fmt).date()
        except ValueError:
            continue
    return None


def _append_flex_transaction(
    result: FlexParseResult,
    account_id: str,
    row: dict[str, str],
    trade_day: date,
    action: str,
) -> None:
    quantity = _parse_strict_float(str(row.get("Quantity") or row.get("TradeQuantity") or ""))
    price = _parse_strict_float(str(row.get("Price") or row.get("TradePrice") or ""))
    amount = _parse_strict_float(str(row.get("Amount") or row.get("NetCash") or row.get("Proceeds") or ""))
    commission = _parse_strict_float(str(row.get("IBCommission") or row.get("Commission") or row.get("Comm/Fee") or ""))
    con_id = _parse_strict_float(str(row.get("Conid") or ""))
    if action in {"buy", "sell"} and quantity is None:
        result.rejected_rows.append({"reason": "invalid_numeric_field", "row": row})
        return
    quantity_value = abs(quantity) if quantity is not None else 1.0
    price_value = abs(price) if price is not None else 0.0
    amount_value = abs(amount) if amount is not None else 0.0
    commission_value = abs(commission) if commission is not None else 0.0
    if action in {"buy", "sell"} and price_value <= 0 and amount_value <= 0:
        result.rejected_rows.append({"reason": "invalid_numeric_field", "row": row})
        return
    resolved_price = price_value if price_value > 0 else (
        amount_value / quantity_value if quantity_value else amount_value
    )
    result.transactions.append(
        Transaction(
            account_id=account_id,
            symbol=str(row.get("Symbol") or row.get("UnderlyingSymbol") or "CASH").upper(),
            trade_date=trade_day,
            action=action,  # type: ignore[arg-type]
            quantity=quantity_value,
            price=resolved_price,
            commission=commission_value,
            currency=str(row.get("CurrencyPrimary") or row.get("Currency") or "USD"),
            # Interest can be paid or received; every other action name carries the direction.
            amount=amount if action == "interest" else amount_value or None,
            con_id=int(con_id) if con_id else None,
            source="ibkr_flex_query",
            transaction_id=row.get("TransactionID") or row.get("TradeID"),
            description=row.get("Description") or row.get("ActivityDescription"),
        )
    )


def _parse_flex_xml(account_id: str, payload: str, query_id: Optional[str] = None) -> FlexParseResult:
    """Ledger view of one account's statement (see flex_statement for the full parse)."""
    from app.services.broker.flex_statement import parse_flex_statements, select_statement

    statement = select_statement(parse_flex_statements(payload), account_id)
    if statement is None:
        return FlexParseResult(
            imported_sections=["flex_xml"],
            query_id=query_id,
            rejected_rows=[{"reason": "account_not_in_report"}],
        )
    return FlexParseResult(
        transactions=statement.transactions,
        rejected_rows=[{key: str(value) for key, value in row.items()} for row in statement.rejected_rows],
        imported_sections=["flex_xml"],
        report_period_start=statement.period_start,
        report_period_end=statement.period_end,
        query_id=query_id,
        generated_at=statement.generated_at,
        account_id=statement.account_id,
    )


def _parse_flex_csv(account_id: str, payload: str) -> FlexParseResult:
    if not payload.strip():
        return FlexParseResult(imported_sections=["flex_csv"])
    reader = csv.DictReader(io.StringIO(payload))
    result = FlexParseResult(imported_sections=["flex_csv"])
    for row in reader:
        account = row.get("AccountId") or row.get("ClientAccountID") or account_id
        if account and account != account_id:
            result.rejected_rows.append({"reason": "account_mismatch", "row": row})
            continue
        date_text = row.get("Date") or row.get("TradeDate") or row.get("ReportDate") or ""
        if not date_text:
            result.rejected_rows.append({"reason": "missing_date", "row": row})
            continue
        try:
            trade_day = datetime.strptime(date_text[:10], "%Y-%m-%d").date()
        except ValueError:
            parsed = _parse_flex_date(date_text)
            if parsed is None:
                result.rejected_rows.append({"reason": "invalid_date", "row": row})
                continue
            trade_day = parsed

        mapped_action = _map_flex_action(row)
        if mapped_action is None:
            result.rejected_rows.append({"reason": "unknown_activity_type", "row": row})
            continue
        action, reject_reason = _resolve_execution_action(row, mapped_action)
        if action is None:
            result.rejected_rows.append({"reason": reject_reason or "invalid_activity", "row": row})
            continue
        row_payload = {
            **row,
            "Symbol": (row.get("Symbol") or row.get("UnderlyingSymbol") or "CASH").upper(),
        }
        _append_flex_transaction(result, account_id, row_payload, trade_day, action)
    return result


class FlexServiceError(RuntimeError):
    def __init__(self, code: str | None, message: str) -> None:
        self.code = code
        hint = FLEX_ERROR_HINTS.get(code or "")
        super().__init__(f"{message} {hint}".strip() if hint else message)


def _flex_error(payload: str) -> tuple[str | None, str] | None:
    """Return (code, message) when the service answered with a status document."""
    root = ET.fromstring(payload)
    if root.tag == "FlexQueryResponse" or root.findtext("Status") == "Success":
        return None
    return root.findtext("ErrorCode"), root.findtext("ErrorMessage") or "IBKR Flex request failed."


def _request_flex_statement(
    token: str,
    query_id: str,
    timeout_seconds: float = 90.0,
    *,
    client: httpx.Client | None = None,
    sleep=time.sleep,
) -> str:
    """Run IBKR's two-step download: request a report, then poll until it is generated."""
    http = client or httpx.Client(timeout=30.0, headers=FLEX_HEADERS)
    deadline = time.monotonic() + timeout_seconds
    try:
        url, params, reference = FLEX_SEND_URL, {"t": token, "q": query_id, "v": "3"}, None
        while True:
            response = http.get(url, params=params)
            response.raise_for_status()
            text = response.text.lstrip("\ufeff \t\r\n")
            if reference is not None and (not text.startswith("<") or "<FlexQueryResponse" in text[:4096]):
                return text
            failure = _flex_error(text)
            if failure is None:
                reference = ET.fromstring(text).findtext("ReferenceCode")
                if not reference:
                    raise FlexServiceError(None, "IBKR accepted the request but returned no reference code.")
                url, params = FLEX_GET_URL, {"t": token, "q": reference, "v": "3"}
                delay = 1.0
            else:
                code, message = failure
                # "Warn" is IBKR's not-ready-yet status; some replies omit the code.
                waiting = code in FLEX_RETRY_SECONDS or (code is None and "<Status>Warn</Status>" in text)
                if not waiting:
                    raise FlexServiceError(code, message)
                delay = FLEX_RETRY_SECONDS.get(code or "", 5.0)
            if time.monotonic() + delay > deadline:
                raise FlexServiceError(None, "IBKR is still generating the report. Try again in a minute.")
            sleep(delay)
    except httpx.HTTPError as exc:
        # The request URL carries the token, so never let httpx's message reach a log or the UI.
        raise FlexServiceError(None, f"Could not reach the IBKR Flex service ({type(exc).__name__}).") from None
    finally:
        if client is None:
            http.close()


def configured_flex_query_id() -> str | None:
    from app.db.app_settings_repo import get_setting

    try:
        stored = get_setting(settings.desktop_owner_id, FLEX_QUERY_ID_SETTING)
    except Exception:  # noqa: BLE001 - an unreadable setting falls back to the environment
        stored = None
    if stored:
        return str(stored)
    return settings.ibkr_flex_activity_query_id or settings.ibkr_flex_query_id


def download_flex_report(query_id: Optional[str] = None) -> str:
    token = configured_flex_token()
    query = query_id or configured_flex_query_id()
    if not token or not query:
        raise RuntimeError("Save a Flex token and an Activity Flex Query ID first.")
    return _request_flex_statement(token, query)


def fetch_flex_cash_ledger(account_id: str, query_id: Optional[str] = None) -> FlexParseResult:
    from app.services.broker.flex_statement import is_flex_xml

    query = query_id or configured_flex_query_id()
    payload = download_flex_report(query)
    if is_flex_xml(payload):
        return _parse_flex_xml(account_id, payload, query_id=query)
    result = _parse_flex_csv(account_id, payload)
    result.query_id = query
    return result


def fetch_flex_transactions(account_id: str, query_id: Optional[str] = None) -> list[Transaction]:
    return fetch_flex_cash_ledger(account_id, query_id=query_id).transactions


def mock_flex_transactions(account_id: str) -> list[Transaction]:
    from app.services.demo.accounts import demo_transactions

    return demo_transactions(account_id)
