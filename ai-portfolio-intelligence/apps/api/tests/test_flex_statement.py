"""Flex reports: real IBKR layout in, correct signs, identities and history out."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.broker import flex_query, flex_store
from app.services.broker.flex_statement import FlexParseError, classify_cash_row, flex_date, parse_flex_statements
from app.services.demo.flex_export import demo_flex_xml
from app.services.portfolio.ledger_coverage import external_cash_flow_amount, load_ledger_coverage
from app.services.portfolio.transaction_store import get_transactions

REPORT = """<FlexQueryResponse queryName="Demo" type="AF"><FlexStatements count="2">
<FlexStatement accountId="U1" fromDate="20260105" toDate="20260630" period="Custom" whenGenerated="20260701;120000">
 <AccountInformation accountId="U1" acctAlias="Main" currency="USD"/>
 <ChangeInNAV startingValue="0" endingValue="7985.57" depositsWithdrawals="6000" twr="1.5"/>
 <EquitySummaryInBase>
  <EquitySummaryByReportDateInBase reportDate="20260102" cash="0" total="0"/>
  <EquitySummaryByReportDateInBase reportDate="20260105" cash="7998.95" total="9998.95"/>
  <EquitySummaryByReportDateInBase reportDate="20260119" cash="7998.95" total="9998.95"/>
  <EquitySummaryByReportDateInBase reportDate="20260120" cash="7998.95" total="10100"/>
 </EquitySummaryInBase>
 <Trades>
  <Trade accountId="U1" currency="USD" fxRateToBase="1" assetCategory="STK" symbol="AAPL" conid="265598"
   tradeDate="20260105" dateTime="20260105;101500" quantity="10" tradePrice="200" ibCommission="-1.05"
   ibCommissionCurrency="USD" buySell="BUY" transactionID="1" ibExecID="0000e0d5.1" levelOfDetail="EXECUTION"/>
  <Trade accountId="U1" currency="CAD" fxRateToBase="0.73" assetCategory="CASH" symbol="USD.CAD" tradeDate="20260106"
   quantity="1000" tradePrice="1.37" ibCommission="-2" ibCommissionCurrency="USD" buySell="BUY" transactionID="2"
   levelOfDetail="EXECUTION"/>
  <Trade accountId="U1" currency="USD" fxRateToBase="1" assetCategory="OPT" symbol="AAPL  260320C00210000" conid="9"
   tradeDate="20260107" quantity="-1" tradePrice="5.5" multiplier="100" ibCommission="-0.7" buySell="SELL"
   transactionID="3" levelOfDetail="EXECUTION"/>
 </Trades>
 <CashTransactions>
  <CashTransaction currency="USD" fxRateToBase="1" amount="10000" type="Deposits/Withdrawals" transactionID="10"
   description="CASH RECEIPTS / ELECTRONIC FUND TRANSFERS" reportDate="20260105"/>
  <CashTransaction currency="USD" fxRateToBase="1" amount="-4000" type="Deposits/Withdrawals" transactionID="11"
   description="DISBURSEMENT INITIATED BY OWNER" reportDate="20260210"/>
  <CashTransaction currency="USD" symbol="AAPL" amount="2.5" type="Dividends" transactionID="12"
   description="AAPL(US0378331005) CASH DIVIDEND USD 0.25 PER SHARE" reportDate="20260215"/>
  <CashTransaction currency="USD" symbol="AAPL" amount="-0.38" type="Withholding Tax" transactionID="13"
   description="AAPL(US0378331005) CASH DIVIDEND USD 0.25 PER SHARE - US TAX" reportDate="20260215"/>
  <CashTransaction currency="USD" amount="-12.5" type="Broker Interest Paid" transactionID="14"
   description="USD DEBIT INT FOR JAN-2026" reportDate="20260203"/>
 </CashTransactions>
 <OpenPositions>
  <OpenPosition currency="USD" fxRateToBase="1" assetCategory="STK" symbol="AAPL" conid="265598" description="APPLE INC"
   reportDate="20260630" position="10" markPrice="210" positionValue="2100" costBasisPrice="200.105"
   fifoPnlUnrealized="98.95" levelOfDetail="SUMMARY"/>
  <OpenPosition currency="USD" fxRateToBase="1" assetCategory="STK" symbol="AAPL" conid="265598" description="APPLE INC"
   reportDate="20260630" position="10" markPrice="210" positionValue="2100" costBasisPrice="200.105"
   levelOfDetail="LOT"/>
 </OpenPositions>
</FlexStatement>
<FlexStatement accountId="U2" fromDate="20260105" toDate="20260630"><CashTransactions/></FlexStatement>
</FlexStatements></FlexQueryResponse>"""


@pytest.fixture(autouse=True)
def restore_mode():
    mode = settings.broker_mode
    yield
    settings.broker_mode = mode


def _first():
    return parse_flex_statements(REPORT)[0]


def test_report_without_xml_declaration_is_recognised_as_xml():
    result = flex_query._parse_flex_xml("U1", REPORT)
    assert len(result.transactions) == 8
    assert result.rejected_rows == []
    # The other account in the file is not an error for this one.
    assert flex_query._parse_flex_xml("U2", REPORT).rejected_rows == []


def test_withdrawals_are_outflows_even_though_ibkr_uses_one_type_for_both():
    flows = {txn.trade_date: external_cash_flow_amount(txn) for txn in _first().transactions}
    assert flows[date(2026, 1, 5)] == 10_000
    assert flows[date(2026, 2, 10)] == -4_000


def test_withholding_tax_is_not_income_and_paid_interest_is_negative():
    by_id = {txn.transaction_id: txn for txn in _first().transactions}
    assert (by_id["cash:12"].action, by_id["cash:12"].amount) == ("dividend", 2.5)
    assert (by_id["cash:13"].action, by_id["cash:13"].amount) == ("withholding_tax", 0.38)
    assert (by_id["cash:14"].action, by_id["cash:14"].amount) == ("interest", -12.5)


def test_trades_keep_commission_contract_id_multiplier_and_api_execution_id():
    stock, conversion, option = [txn for txn in _first().transactions if txn.action in {"buy", "sell", "fx"}]
    assert (stock.commission, stock.con_id, stock.transaction_id) == (1.05, 265598, "0000e0d5.1")
    assert conversion.action == "fx"
    assert external_cash_flow_amount(conversion) == 0
    assert (option.action, option.multiplier, option.amount) == ("sell", 100, 550)


@pytest.mark.parametrize(
    ("kind", "amount", "action"),
    [
        ("Deposits & Withdrawals", 5, "deposit"),
        ("Deposits & Withdrawals", -5, "withdrawal"),
        ("Payment In Lieu Of Dividends", 5, "dividend"),
        ("Dividends", -5, "dividend_reversal"),
        ("Withholding Tax", 5, "withholding_tax_reversal"),
        ("Bond Interest Received", 5, "interest"),
        ("Other Fees", -5, "fee"),
        ("Other Fees", 5, "fee_reversal"),
        ("Something New", 5, None),
    ],
)
def test_cash_row_classification(kind, amount, action):
    assert classify_cash_row(kind, amount) == action


@pytest.mark.parametrize("text", ["20260105", "2026-01-05", "01/05/2026", "20260105;101500", "2026-01-05, 10:15:00"])
def test_every_configurable_date_format(text):
    assert flex_date(text) == date(2026, 1, 5)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("not xml", "not well-formed"),
        ("<html/>", "not an IBKR Flex report"),
        ('<!DOCTYPE x [<!ENTITY a "b">]><FlexQueryResponse/>', "XML entities"),
        ("<FlexStatementResponse><Status>Fail</Status><ErrorMessage>Token has expired.</ErrorMessage>"
         "</FlexStatementResponse>", "Token has expired"),
        ('<FlexQueryResponse type="AF"><FlexStatements/></FlexQueryResponse>', "no account statements"),
    ],
)
def test_wrong_files_are_refused_with_a_reason(payload, message):
    with pytest.raises(FlexParseError, match=message):
        parse_flex_statements(payload)


def test_import_records_history_from_the_first_funded_session():
    result = flex_store.import_flex_report(REPORT)[0]
    assert result.positions == 1  # the LOT row repeats the SUMMARY row
    from app.services.portfolio.pnl_tracker import get_pnl_history

    history = get_pnl_history("U1")
    # Unfunded days and the MLK holiday row are dropped.
    assert [row.date for row in history] == ["2026-01-05", "2026-01-20"]
    coverage = load_ledger_coverage("U1")
    assert coverage is not None and coverage.status == "completed"
    # An empty but present cash section is a complete ledger with nothing in it.
    other = load_ledger_coverage("U2")
    assert other is not None and other.status == "completed"


def test_importing_the_same_file_twice_changes_nothing():
    flex_store.import_flex_report(REPORT)
    before = get_transactions("U1")
    flex_store.import_flex_report(REPORT)
    assert get_transactions("U1") == before


def test_unclassified_row_withholds_the_ledger_instead_of_guessing():
    strange = REPORT.replace('type="Broker Interest Paid"', 'type="Mystery"')
    result = flex_store.import_flex_report(strange)[0]
    assert len(result.rejected_rows) == 1
    coverage = load_ledger_coverage("U1")
    assert coverage is not None and coverage.status == "partial"


def test_split_files_in_any_order_reproduce_the_original_portfolio(monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    client = TestClient(app)
    query = {"account_id": "all"}
    expected = client.get("/portfolio/performance/report", params=query).json()

    for part in (demo_flex_xml(date(2025, 7, 1)), demo_flex_xml(date(2024, 1, 2), date(2025, 6, 30))):
        response = client.post("/broker/flex/import", content=part)
        assert response.status_code == 200, response.text
        assert all(not account["warnings"] for account in response.json()["accounts"])
    assert settings.broker_mode == "flex_readonly"

    actual = client.get("/portfolio/performance/report", params=query).json()
    assert actual["value_bridge"] == expected["value_bridge"]
    for name in ("time_weighted_return", "money_weighted_return_annualized", "max_drawdown", "sharpe_ratio"):
        assert actual["summary"][name] == expected["summary"][name], name
    status = client.get("/broker/flex/status").json()
    assert [len(account["covered_periods"]) for account in status["accounts"]] == [1, 1]

    check = client.get("/portfolio/performance/report", params={"account_id": "U0000001"}).json()["broker_check"]
    assert check["agrees"] and abs(check["difference_percent"]) < 0.001


def test_a_gap_between_files_is_not_papered_over(monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    parts = [demo_flex_xml(date(2024, 1, 2), date(2024, 6, 28)), demo_flex_xml(date(2025, 1, 2))]
    for part in parts:
        flex_store.import_flex_report(part)
    coverage = load_ledger_coverage("U0000001")
    assert coverage is not None
    assert len(coverage.covered_periods) == 2
    assert coverage.coverage_start is not None and coverage.coverage_start >= date(2024, 12, 31)


def _service(replies: list[str]) -> httpx.Client:
    queue = iter(replies)
    return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text=next(queue))))


def _status(status: str, code: str = "", message: str = "", reference: str = "") -> str:
    return (
        f"<FlexStatementResponse timestamp='28 August, 2026 10:37 AM EDT'><Status>{status}</Status>"
        f"<ErrorCode>{code}</ErrorCode><ErrorMessage>{message}</ErrorMessage>"
        f"<ReferenceCode>{reference}</ReferenceCode></FlexStatementResponse>"
    )


def test_service_waits_while_ibkr_generates_the_report():
    pauses: list[float] = []
    client = _service(
        [
            _status("Warn", "1018", "Too many requests"),
            _status("Success", reference="42"),
            _status("Warn", "1019", "Statement generation in progress."),
            REPORT,
        ]
    )
    assert flex_query._request_flex_statement("t", "1", client=client, sleep=pauses.append) == REPORT
    assert pauses == [10.0, 1.0, 3.0]


def test_service_errors_explain_what_to_do():
    client = _service([_status("Fail", "1012", "Token has expired.")])
    with pytest.raises(flex_query.FlexServiceError, match="Generate a new one") as caught:
        flex_query._request_flex_statement("t", "1", client=client, sleep=lambda _: None)
    assert caught.value.code == "1012"


def test_network_errors_never_reveal_the_token():
    def refuse(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(refuse))
    with pytest.raises(flex_query.FlexServiceError) as caught:
        flex_query._request_flex_statement("SECRET-TOKEN", "1", client=client, sleep=lambda _: None)
    assert "SECRET-TOKEN" not in str(caught.value)
    assert caught.value.__suppress_context__


def test_import_endpoint_rejects_bad_files():
    client = TestClient(app)
    assert client.post("/broker/flex/import", content="").status_code == 422
    assert client.post("/broker/flex/import", content=b"\xff\xfe\x00").status_code == 422
    answer = client.post("/broker/flex/import", content="hello")
    assert answer.status_code == 422 and answer.json()["detail"]["code"] == "FLEX_REPORT_INVALID"
