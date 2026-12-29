"""Write the demo accounts as an IBKR Activity Flex report.

The file has the same elements and attributes as a real report, so it doubles as the
sample users can import and as the end-to-end fixture for the importer: importing it must
reproduce the demo's own values.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date

from app.services.demo import market
from app.services.demo.accounts import ACCOUNTS, books_for, demo_positions

SAMPLE_IDS = {"MOCK-001": "U0000001", "MOCK-002": "U0000002"}
_CASH_TYPES = {
    "deposit": "Deposits/Withdrawals",
    "withdrawal": "Deposits/Withdrawals",
    "dividend": "Dividends",
    "withholding_tax": "Withholding Tax",
    "interest": "Broker Interest Received",
}


def _text(value: float) -> str:
    return f"{value:.10g}"


def _day(value: date) -> str:
    return value.strftime("%Y%m%d")


def demo_flex_xml(start: date | None = None, end: date | None = None) -> str:
    root = ET.Element("FlexQueryResponse", queryName="Portfolio Analyzer sample", type="AF")
    statements = ET.SubElement(root, "FlexStatements", count=str(len(ACCOUNTS)))
    for account_id, account in ACCOUNTS.items():
        books = books_for(account_id)
        first, last = start or books.days[0], min(end or books.days[-1], books.days[-1])
        _statement(statements, account_id, account, books, first, last)
    ET.indent(root, space=" ")
    # IBKR sends no XML declaration.
    return ET.tostring(root, encoding="unicode") + "\n"


def _statement(parent: ET.Element, account_id: str, account, books, first: date, last: date) -> None:
    sample_id, base = SAMPLE_IDS[account_id], account.currency
    node = ET.SubElement(
        parent, "FlexStatement", accountId=sample_id, fromDate=_day(first), toDate=_day(last), period="Custom",
        whenGenerated=f"{_day(last)};220000",
    )
    ET.SubElement(node, "AccountInformation", accountId=sample_id, acctAlias=f"{account.alias} (sample)", currency=base,
                  accountType=account.account_type)
    days = [index for index, day in enumerate(books.days) if first <= day <= last]
    # Like IBKR, open the series with the balance before the period starts.
    if days and days[0] > 0:
        days.insert(0, days[0] - 1)

    def rate(currency: str, day: date) -> str:
        return _text(market.demo_fx_rate(currency, base, day))

    flows = sum(value for day, value in books.flows.items() if first <= day <= last)
    opening = books.nav[days[0]] if books.days[days[0]] < first else 0.0
    change = ET.SubElement(
        node, "ChangeInNAV", accountId=sample_id, currency=base, fromDate=_day(first), toDate=_day(last),
        startingValue=_text(opening), depositsWithdrawals=_text(flows), assetTransfers="0",
        endingValue=_text(books.nav[days[-1]]),
    )
    growth = 1.0
    for before, after in zip(days, days[1:], strict=False):
        growth *= (books.nav[after] - books.flows.get(books.days[after], 0.0)) / books.nav[before]
    change.set("twr", _text(round((growth - 1) * 100, 6)))

    summary = ET.SubElement(node, "EquitySummaryInBase")
    for index in days:
        ET.SubElement(
            summary, "EquitySummaryByReportDateInBase", accountId=sample_id, reportDate=_day(books.days[index]),
            cash=_text(books.cash[index]), stock=_text(books.nav[index] - books.cash[index]),
            total=_text(books.nav[index]),
        )

    in_period = [txn for txn in books.transactions if first <= txn.trade_date <= last]
    trades = ET.SubElement(node, "Trades")
    cash = ET.SubElement(node, "CashTransactions")
    for number, txn in enumerate(in_period, start=1):
        identity = f"{sample_id[-1]}{txn.transaction_id.split(':')[-1]}"
        common = {"accountId": sample_id, "currency": txn.currency, "fxRateToBase": rate(txn.currency, txn.trade_date)}
        if txn.symbol != "CASH":
            common |= {"assetCategory": "STK", "symbol": txn.symbol, "conid": str(txn.con_id or "")}
        if txn.action in {"buy", "sell"}:
            sign = 1 if txn.action == "buy" else -1
            value = txn.quantity * txn.price
            ET.SubElement(
                trades, "Trade", **common, multiplier="1", tradeDate=_day(txn.trade_date),
                dateTime=f"{_day(txn.trade_date)};15{number % 60:02d}00", quantity=_text(sign * txn.quantity),
                tradePrice=_text(txn.price), proceeds=_text(-sign * value), ibCommission=_text(-txn.commission),
                ibCommissionCurrency=txn.currency, netCash=_text(-sign * value - txn.commission),
                buySell="BUY" if sign > 0 else "SELL", transactionID=identity, levelOfDetail="EXECUTION",
            )
            continue
        negative = txn.action in {"withdrawal", "withholding_tax"}
        description = txn.description or ""
        if txn.action in {"dividend", "withholding_tax"}:
            description = f"{txn.symbol} CASH DIVIDEND {txn.currency} {_text(txn.price)} PER SHARE"
            if negative:
                description += " - US TAX"
        ET.SubElement(
            cash, "CashTransaction", **common, description=description, type=_CASH_TYPES[txn.action],
            amount=_text(-txn.amount if negative else txn.amount), reportDate=_day(txn.trade_date),
            dateTime=_day(txn.trade_date), transactionID=identity, levelOfDetail="DETAIL",
        )

    positions = ET.SubElement(node, "OpenPositions")
    if last == books.days[-1]:
        for row in demo_positions(account_id):
            ET.SubElement(
                positions, "OpenPosition", accountId=sample_id, currency=row.currency,
                fxRateToBase=rate(row.currency, last), assetCategory="STK",
                subCategory="ETF" if row.is_etf else "COMMON", symbol=row.symbol, description=row.company_name,
                conid=str(row.con_id or ""), listingExchange="TSE" if row.currency == "CAD" else "NASDAQ",
                reportDate=_day(last), multiplier="1", position=_text(row.quantity), markPrice=_text(row.market_price),
                positionValue=_text(row.market_value), costBasisPrice=_text(row.avg_cost),
                costBasisMoney=_text(row.avg_cost * row.quantity), fifoPnlUnrealized=_text(row.unrealized_pnl),
                levelOfDetail="SUMMARY",
            )
    conversions = ET.SubElement(node, "ConversionRates")
    other = "CAD" if base == "USD" else "USD"
    for index in days:
        day = books.days[index]
        ET.SubElement(conversions, "ConversionRate", reportDate=_day(day), fromCurrency=other, toCurrency=base,
                      rate=rate(other, day))
    ET.SubElement(node, "Transfers")
    ET.SubElement(node, "CorporateActions")
