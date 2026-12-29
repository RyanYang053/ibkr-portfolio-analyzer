"""Parse IBKR Activity Flex Query XML into the app's own records.

One Flex file carries everything the analytics need: open positions, the daily net
asset value series, cash movements, trades and the FX rates IBKR booked them at. That
makes a downloaded report enough to use the app, with no gateway session running.

Rules that keep the numbers honest:

* Signs come from IBKR. ``Deposits/Withdrawals`` is one row type for both directions,
  ``Withholding Tax`` rows mention "dividend" in the description, and interest can be
  paid or received, so the amount's sign decides, never the wording alone.
* Nothing is guessed. A row that cannot be classified is reported in ``rejected_rows``
  and marks the ledger incomplete, which withholds returns instead of skewing them.
* ``fxRateToBase`` converts to the account's base currency, which need not be the tax
  currency, so it feeds the dated FX store and is never attached to a transaction.
* IBKR's own totals (``ChangeInNAV``) are kept so our figures can be checked against
  the broker's.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Iterable, Optional

from app.schemas.domain import Position, Transaction

FLEX_SOURCE = "ibkr_flex_query"

# Section containers. IBKR writes the container even when it has no rows, so its
# presence is what proves the section was included in the query.
SECTION_LABELS = {
    "OpenPositions": "Open Positions",
    "EquitySummaryInBase": "Net Asset Value (NAV) in Base",
    "CashTransactions": "Cash Transactions",
    "Trades": "Trades",
    "ChangeInNAV": "Change in NAV",
    "Transfers": "Transfers",
    "CorporateActions": "Corporate Actions",
    "ConversionRates": "Currency Conversion Rates",
}
REQUIRED_SECTIONS = ("OpenPositions", "EquitySummaryInBase", "CashTransactions", "Trades")

_NON_EQUITY_FX = {"CASH"}
_DERIVATIVES = {"OPT", "FOP", "FSFOP", "FSOPT", "WAR", "IOPT"}


class FlexParseError(ValueError):
    """The payload is not an IBKR Activity Flex statement."""


@dataclass(frozen=True)
class NavPoint:
    day: date
    total: float
    cash: float | None = None


@dataclass(frozen=True)
class BrokerNavChange:
    """IBKR's own summary of the period, used to check our arithmetic."""

    starting_value: float | None
    ending_value: float | None
    external_flows: float | None
    twr_percent: float | None


@dataclass
class FlexStatementData:
    account_id: str
    alias: str | None = None
    base_currency: str = "USD"
    base_currency_inferred: bool = False
    account_type: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    generated_at: datetime | None = None
    sections: list[str] = field(default_factory=list)
    transactions: list[Transaction] = field(default_factory=list)
    positions: list[Position] = field(default_factory=list)
    positions_as_of: date | None = None
    nav: list[NavPoint] = field(default_factory=list)
    fx_rates: dict[str, dict[str, float]] = field(default_factory=dict)
    nav_change: BrokerNavChange | None = None
    realized_pnl: float = 0.0
    rejected_rows: list[dict[str, object]] = field(default_factory=list)

    @property
    def missing_sections(self) -> list[str]:
        return [SECTION_LABELS[name] for name in REQUIRED_SECTIONS if name not in self.sections]


def number(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.strip().replace(",", "")
    if text in {"", "--", "N/A"}:
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def flex_date(value: str | None) -> date | None:
    """Accept every date layout a Flex Query can be configured to emit."""
    if not value:
        return None
    text = value.strip().split(";", 1)[0].split(",", 1)[0].split(" ", 1)[0].split("T", 1)[0]
    for layout in ("%Y%m%d", "%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d-%b-%y"):
        try:
            return datetime.strptime(text, layout).date()
        except ValueError:
            continue
    return None


def flex_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    for separator in (";", ",", "T", " "):
        if separator in text:
            head, tail = text.split(separator, 1)
            day = flex_date(head)
            clock = tail.strip().split(" ", 1)[0]
            for layout in ("%H%M%S", "%H:%M:%S"):
                try:
                    moment = datetime.strptime(clock, layout).time()
                except ValueError:
                    continue
                return datetime.combine(day, moment) if day else None
    day = flex_date(text)
    return datetime.combine(day, datetime.min.time()) if day else None


def classify_cash_row(activity_type: str, amount: float) -> str | None:
    """Map a CashTransaction ``type`` plus the amount's sign to a ledger action."""
    kind = " ".join(activity_type.lower().replace("&", "/").replace("_", " ").split()).replace(" / ", "/")
    credit = amount >= 0
    if kind in {"deposits/withdrawals", "deposits", "withdrawals", "deposit", "withdrawal"}:
        return "deposit" if credit else "withdrawal"
    # Tax first: IBKR describes withholding as "... CASH DIVIDEND ... - US TAX".
    if "withholding" in kind or kind.endswith(" tax"):
        return "withholding_tax_reversal" if credit else "withholding_tax"
    if "dividend" in kind:
        return "dividend" if credit else "dividend_reversal"
    if "interest" in kind:
        return "interest"
    if "fee" in kind or "commission" in kind or "price adjustment" in kind:
        return "fee_reversal" if credit else "fee"
    return None


def is_flex_xml(payload: str) -> bool:
    """IBKR sends Flex XML without an ``<?xml ...?>`` declaration."""
    head = payload.lstrip("\ufeff \t\r\n")[:4096]
    return head.startswith("<") and "<FlexQueryResponse" in head


def parse_flex_statements(payload: str | bytes) -> list[FlexStatementData]:
    """Parse every account statement in one Activity Flex XML file."""
    text = payload.decode("utf-8-sig") if isinstance(payload, bytes) else payload.lstrip("\ufeff")
    # Flex files never use a DTD. Refusing one closes off entity-expansion tricks in a
    # file that someone else may have handed to the user.
    if "<!DOCTYPE" in text[:4096] or "<!ENTITY" in text:
        raise FlexParseError("This file declares XML entities, which IBKR Flex reports never do.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise FlexParseError(f"This is not well-formed XML ({exc}). Export the Flex Query as XML.") from exc

    if root.tag == "FlexStatementResponse":
        message = root.findtext("ErrorMessage") or "IBKR returned an error instead of a statement."
        raise FlexParseError(message)
    if root.tag != "FlexQueryResponse":
        raise FlexParseError("This XML is not an IBKR Flex report (no FlexQueryResponse element).")
    if (root.get("type") or "").upper() == "TCF":
        raise FlexParseError("This is a Trade Confirmation Flex report. Export an Activity Flex Query instead.")

    statements = [_parse_statement(node) for node in root.iter("FlexStatement")]
    if not statements:
        raise FlexParseError("The Flex report contains no account statements.")
    return statements


def _parse_statement(node: ET.Element) -> FlexStatementData:
    account_id = (node.get("accountId") or "").strip()
    if not account_id:
        raise FlexParseError("A Flex statement has no accountId.")

    data = FlexStatementData(
        account_id=account_id,
        period_start=flex_date(node.get("fromDate")),
        period_end=flex_date(node.get("toDate")),
        generated_at=flex_datetime(node.get("whenGenerated")),
        sections=[name for name in SECTION_LABELS if node.find(name) is not None],
    )
    info = node.find("AccountInformation")
    if info is not None:
        data.alias = (info.get("acctAlias") or "").strip() or None
        data.account_type = (info.get("accountType") or "").strip() or None

    data.base_currency, data.base_currency_inferred = _base_currency(node, info)
    _collect_fx(node, data)
    _collect_nav(node, data)
    _collect_cash(node, data)
    _collect_trades(node, data)
    _collect_transfers(node, data)
    _collect_corporate_actions(node, data)
    _collect_positions(node, data)
    data.nav_change = _nav_change(node)
    data.transactions.sort(key=lambda txn: (txn.trade_date, txn.transaction_id or ""))
    return data


def _base_currency(node: ET.Element, info: ET.Element | None) -> tuple[str, bool]:
    if info is not None and (info.get("currency") or "").strip():
        return str(info.get("currency")).strip().upper(), False
    for rate in node.iter("ConversionRate"):
        target = (rate.get("toCurrency") or "").strip().upper()
        if target:
            return target, False
    # Rows booked in the base currency carry fxRateToBase="1".
    at_par: Counter[str] = Counter()
    for row in node.iter():
        currency = (row.get("currency") or "").strip().upper()
        if currency and number(row.get("fxRateToBase")) == 1.0:
            at_par[currency] += 1
    if at_par:
        return at_par.most_common(1)[0][0], len(at_par) > 1
    return "USD", True


def _collect_fx(node: ET.Element, data: FlexStatementData) -> None:
    base = data.base_currency

    def add(currency: str | None, day: date | None, rate: float | None) -> None:
        code = (currency or "").strip().upper()
        if not code or code in {base, "BASE_SUMMARY"} or day is None or rate is None or rate <= 0:
            return
        data.fx_rates.setdefault(f"{code}_{base}", {})[day.isoformat()] = rate

    for tag in ("CashTransaction", "Trade", "Transfer", "OpenPosition", "CorporateAction"):
        for row in node.iter(tag):
            add(row.get("currency"), _row_day(row), number(row.get("fxRateToBase")))
    # The dedicated section is authoritative, so it is applied last.
    for row in node.iter("ConversionRate"):
        if (row.get("toCurrency") or "").strip().upper() == base:
            add(row.get("fromCurrency"), flex_date(row.get("reportDate")), number(row.get("rate")))


def _collect_nav(node: ET.Element, data: FlexStatementData) -> None:
    points: dict[date, NavPoint] = {}
    for row in node.iter("EquitySummaryByReportDateInBase"):
        day = flex_date(row.get("reportDate"))
        total = number(row.get("total"))
        if day is None or total is None:
            continue
        points[day] = NavPoint(day=day, total=total, cash=number(row.get("cash")))
    data.nav = [points[day] for day in sorted(points)]


def _row_day(row: ET.Element) -> date | None:
    for name in ("tradeDate", "reportDate", "date", "dateTime", "settleDate"):
        parsed = flex_date(row.get(name))
        if parsed is not None:
            return parsed
    return None


def _con_id(value: str | None) -> int | None:
    parsed = number(value)
    return int(parsed) if parsed else None


def _reject(data: FlexStatementData, row: ET.Element, reason: str) -> None:
    kept = ("type", "symbol", "currency", "amount", "quantity", "reportDate", "tradeDate", "description")
    data.rejected_rows.append(
        {"section": row.tag, "reason": reason, **{key: row.get(key) for key in kept if row.get(key)}}
    )


def _detail_rows(rows: Iterable[ET.Element]) -> list[ET.Element]:
    """Drop the SUMMARY echo IBKR adds when a query selects both levels of detail."""
    listed = list(rows)
    levels = {(row.get("levelOfDetail") or "").upper() for row in listed}
    if "DETAIL" in levels and "SUMMARY" in levels:
        return [row for row in listed if (row.get("levelOfDetail") or "").upper() != "SUMMARY"]
    return listed


def _collect_cash(node: ET.Element, data: FlexStatementData) -> None:
    for row in _detail_rows(node.iter("CashTransaction")):
        amount = number(row.get("amount"))
        day = _row_day(row)
        if amount is None or day is None:
            _reject(data, row, "missing_amount_or_date")
            continue
        if amount == 0:
            continue
        action = classify_cash_row(row.get("type") or "", amount)
        if action is None:
            _reject(data, row, "unknown_activity_type")
            continue
        # Interest keeps its sign (paid is negative); every other action name already
        # encodes the direction, so those amounts are stored as magnitudes.
        signed = amount if action == "interest" else abs(amount)
        symbol = (row.get("symbol") or "").strip().upper()
        identity = row.get("transactionID")
        data.transactions.append(
            Transaction(
                account_id=data.account_id,
                symbol=symbol or "CASH",
                trade_date=day,
                effective_timestamp=_utc(flex_datetime(row.get("dateTime"))),
                settlement_date=flex_date(row.get("settleDate")),
                action=action,  # type: ignore[arg-type]
                quantity=1.0,
                price=abs(amount),
                currency=(row.get("currency") or data.base_currency).upper(),
                source=FLEX_SOURCE,
                con_id=_con_id(row.get("conid")),
                transaction_id=f"cash:{identity}" if identity else None,
                amount=signed,
                description=row.get("description"),
            )
        )


def _utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value is not None else None


def _collect_trades(node: ET.Element, data: FlexStatementData) -> None:
    trades = [
        row
        for row in node.iter("Trade")
        if (row.get("levelOfDetail") or "EXECUTION").upper() in {"EXECUTION", "TRADE", "DETAIL"}
    ]
    if not trades:
        # A query configured for orders only has <Order> rows instead of executions.
        trades = list(node.iter("Order"))

    for row in trades:
        day = flex_date(row.get("tradeDate")) or flex_date(row.get("dateTime")) or flex_date(row.get("reportDate"))
        quantity = number(row.get("quantity"))
        price = number(row.get("tradePrice"))
        if day is None or quantity is None or price is None:
            _reject(data, row, "missing_date_quantity_or_price")
            continue
        if quantity == 0:
            continue
        category = (row.get("assetCategory") or "STK").upper()
        currency = (row.get("currency") or data.base_currency).upper()
        commission = abs(number(row.get("ibCommission")) or 0.0) + abs(number(row.get("taxes")) or 0.0)
        commission_currency = (row.get("ibCommissionCurrency") or currency).upper()
        fx_to_base = number(row.get("fxRateToBase"))
        if commission and commission_currency != currency:
            if commission_currency == data.base_currency and fx_to_base:
                commission = commission / fx_to_base
            elif category not in _NON_EQUITY_FX:
                _reject(data, row, "commission_currency_not_convertible")
        realized = number(row.get("fifoPnlRealized"))
        if realized and fx_to_base:
            data.realized_pnl += realized * fx_to_base

        side = (row.get("buySell") or "").upper()
        if category in _NON_EQUITY_FX:
            action = "fx"
        elif side.startswith("BUY") or (not side and quantity > 0):
            action = "buy"
        else:
            action = "sell"
        multiplier = number(row.get("multiplier")) or 1.0
        execution = (row.get("ibExecID") or "").strip()
        trade_id = (row.get("transactionID") or row.get("tradeID") or "").strip()
        data.transactions.append(
            Transaction(
                account_id=data.account_id,
                symbol=(row.get("symbol") or "").strip().upper(),
                trade_date=day,
                trade_timestamp=_utc(flex_datetime(row.get("dateTime"))),
                settlement_date=flex_date(row.get("settleDateTarget")),
                action=action,  # type: ignore[arg-type]
                quantity=abs(quantity),
                price=abs(price),
                multiplier=multiplier,
                commission=commission,
                currency=currency,
                source=FLEX_SOURCE,
                con_id=_con_id(row.get("conid")),
                local_symbol=(row.get("symbol") or "").strip() or None,
                # ibExecID equals the gateway API's execId, so a trade seen through both
                # connections is stored once.
                transaction_id=execution or (f"trade:{trade_id}" if trade_id else None),
                # An FX conversion moves money between currencies inside the account; the
                # net effect on value is zero, and its commission is a fee.
                amount=-commission if action == "fx" else abs(quantity) * abs(price) * multiplier,
                description=row.get("description"),
            )
        )


def _collect_transfers(node: ET.Element, data: FlexStatementData) -> None:
    for row in _detail_rows(node.iter("Transfer")):
        day = _row_day(row)
        position_value = number(row.get("positionAmount")) or 0.0
        cash_value = number(row.get("cashTransfer")) or 0.0
        value = position_value + cash_value
        if day is None:
            _reject(data, row, "missing_date")
            continue
        if value == 0:
            continue
        direction = (row.get("direction") or "").upper()
        incoming = direction == "IN" or (direction not in {"IN", "OUT"} and value > 0)
        identity = row.get("transactionID")
        data.transactions.append(
            Transaction(
                account_id=data.account_id,
                symbol=(row.get("symbol") or "CASH").strip().upper() or "CASH",
                trade_date=day,
                action="transfer_in" if incoming else "transfer_out",
                quantity=abs(number(row.get("quantity")) or 1.0),
                price=abs(number(row.get("transferPrice")) or 0.0),
                currency=(row.get("currency") or data.base_currency).upper(),
                source=FLEX_SOURCE,
                con_id=_con_id(row.get("conid")),
                transaction_id=f"transfer:{identity}" if identity else None,
                amount=abs(value),
                description=row.get("description"),
            )
        )


def _collect_corporate_actions(node: ET.Element, data: FlexStatementData) -> None:
    for row in _detail_rows(node.iter("CorporateAction")):
        day = _row_day(row)
        if day is None:
            _reject(data, row, "missing_date")
            continue
        proceeds = number(row.get("proceeds")) or number(row.get("amount")) or 0.0
        identity = row.get("transactionID") or row.get("actionID")
        data.transactions.append(
            Transaction(
                account_id=data.account_id,
                symbol=(row.get("symbol") or "").strip().upper(),
                trade_date=day,
                action="corporate_action",
                quantity=abs(number(row.get("quantity")) or 0.0),
                currency=(row.get("currency") or data.base_currency).upper(),
                source=FLEX_SOURCE,
                con_id=_con_id(row.get("conid")),
                transaction_id=f"corp:{identity}" if identity else None,
                amount=proceeds,
                description=row.get("actionDescription") or row.get("description"),
            )
        )


def _collect_positions(node: ET.Element, data: FlexStatementData) -> None:
    from app.services.broker.securities import classify_security

    rows = [
        row for row in node.iter("OpenPosition") if (row.get("levelOfDetail") or "SUMMARY").upper() == "SUMMARY"
    ]
    if not rows:
        return
    dated = [flex_date(row.get("reportDate")) for row in rows]
    latest = max((day for day in dated if day is not None), default=data.period_end)
    data.positions_as_of = latest
    nav_total = data.nav[-1].total if data.nav else None
    observed = datetime.combine(latest or date.today(), datetime.min.time(), tzinfo=timezone.utc).replace(hour=21)

    for row, day in zip(rows, dated, strict=True):
        if day is not None and day != latest:
            continue
        quantity = number(row.get("position"))
        mark = number(row.get("markPrice"))
        if quantity is None or mark is None:
            _reject(data, row, "missing_quantity_or_mark")
            continue
        if quantity == 0:
            continue
        multiplier = number(row.get("multiplier")) or 1.0
        market_value = number(row.get("positionValue"))
        if market_value is None:
            market_value = quantity * mark * multiplier
        category = (row.get("assetCategory") or "STK").upper()
        currency = (row.get("currency") or data.base_currency).upper()
        rate = number(row.get("fxRateToBase")) or (1.0 if currency == data.base_currency else None)
        if rate is None:
            _reject(data, row, "missing_fx_rate")
            continue
        symbol = (row.get("symbol") or "").strip().upper()
        lookup = (row.get("underlyingSymbol") or symbol) if category in _DERIVATIVES else symbol
        info = classify_security(
            lookup,
            category,
            currency=currency,
            exchange=row.get("listingExchange"),
            is_etf=(row.get("subCategory") or "").upper() == "ETF" or None,
            name_hint=row.get("description") if category == "STK" else None,
        )
        cost = number(row.get("costBasisPrice"))
        unrealized = number(row.get("fifoPnlUnrealized"))
        if unrealized is None:
            unrealized = market_value - (cost or mark) * quantity * multiplier
        # Always our own ratio: percentOfNAV is rounded and measured against longs only.
        weight = market_value * rate / nav_total * 100.0 if nav_total else number(row.get("percentOfNAV")) or 0.0
        data.positions.append(
            Position(
                account_id=data.account_id,
                symbol=symbol,
                company_name=(row.get("description") or info["company_name"]).strip(),
                asset_class="ETF" if info["is_etf"] and category == "STK" else category,
                quantity=quantity,
                avg_cost=cost if cost is not None else mark,
                market_price=mark,
                market_value=market_value,
                unrealized_pnl=round(unrealized, 2),
                currency=currency,
                exchange=(row.get("listingExchange") or "").strip(),
                sector=info["sector"],
                industry=info["industry"],
                portfolio_weight=round(weight, 4),
                stock_type=info["stock_type"],
                is_etf=bool(info["is_etf"]),
                is_speculative=bool(info["is_speculative"]),
                updated_at=observed,
                con_id=_con_id(row.get("conid")),
                local_symbol=(row.get("symbol") or "").strip() or None,
                multiplier=multiplier,
                price_source="ibkr_flex_mark",
            )
        )


def _nav_change(node: ET.Element) -> BrokerNavChange | None:
    row = node.find(".//ChangeInNAV[@endingValue]")
    if row is None:
        return None
    parts = [number(row.get(name)) for name in ("depositsWithdrawals", "internalCashTransfers", "assetTransfers")]
    known = [value for value in parts if value is not None]
    return BrokerNavChange(
        starting_value=number(row.get("startingValue")),
        ending_value=number(row.get("endingValue")),
        external_flows=sum(known) if known else None,
        twr_percent=number(row.get("twr")),
    )


def select_statement(statements: list[FlexStatementData], account_id: str) -> Optional[FlexStatementData]:
    return next((item for item in statements if item.account_id == account_id), None)
