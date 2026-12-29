"""Broker adapter backed by imported Flex reports: no gateway, no login, no socket."""

from __future__ import annotations

from datetime import date

from app.schemas.domain import AccountSummary, BrokerAccount, OpenOrderReadOnly, Position, Transaction
from app.services.broker import flex_store
from app.services.broker.base import BrokerAdapter


class FlexReportAdapter(BrokerAdapter):
    def get_accounts(self) -> list[BrokerAccount]:
        accounts = []
        for account_id in flex_store.imported_account_ids():
            record = flex_store.read_account_record(account_id)
            if record is None:
                continue
            accounts.append(
                BrokerAccount(
                    id=account_id,
                    broker_name="Interactive Brokers",
                    account_number_hash=f"ibkr:{account_id[-4:]}",
                    account_alias=record.get("alias") or f"IBKR {account_id[-4:]}",
                    account_type=record.get("account_type") or "IBKR",
                    base_currency=record["base_currency"],
                    status="imported_readonly",
                    last_sync_at=flex_store._as_of_timestamp(record),
                )
            )
        if not accounts:
            raise RuntimeError("No Flex report has been imported yet. Import one from Settings → Connect data.")
        return accounts

    def list_cached_accounts(self) -> list[BrokerAccount]:
        try:
            return self.get_accounts()
        except RuntimeError:
            return []

    def get_account_summary(self, account_id: str) -> AccountSummary:
        return flex_store.load_summary(account_id)

    def get_positions(self, account_id: str) -> list[Position]:
        return flex_store.load_positions(account_id)

    def get_transactions(self, account_id: str, start_date: date, end_date: date) -> list[Transaction]:
        from app.services.portfolio.transaction_store import get_transactions

        return get_transactions(account_id, start_date, end_date)

    def get_open_orders_readonly(self, account_id: str) -> list[OpenOrderReadOnly]:
        return []

    def get_latest_price(self, symbol: str) -> float:
        target = symbol.upper()
        for account_id in flex_store.imported_account_ids():
            for position in flex_store.load_positions(account_id):
                if position.symbol == target:
                    return position.market_price
        raise KeyError(f"{target} is not in the imported Flex reports")

    def health_check(self) -> dict[str, str]:
        accounts = flex_store.imported_account_ids()
        records = [flex_store.read_account_record(account_id) or {} for account_id in accounts]
        as_of = max((str(record.get("as_of") or "") for record in records), default="")
        return {
            "status": "healthy" if accounts else "not_connected",
            "mode": flex_store.FLEX_MODE,
            "accounts": str(len(accounts)),
            "as_of": as_of,
            "trading": "disabled",
            "credential_storage": "no_ibkr_credentials_stored",
        }
