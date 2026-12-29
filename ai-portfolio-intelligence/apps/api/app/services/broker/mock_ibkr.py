"""Demo-mode broker adapter over the synthetic accounts (no network, no credentials)."""

from __future__ import annotations

from datetime import date

from app.schemas.domain import AccountSummary, BrokerAccount, OpenOrderReadOnly, Position, Transaction, utc_now
from app.services.broker.base import BrokerAdapter
from app.services.demo import accounts, market


class MockIBKRAdapter(BrokerAdapter):
    def __init__(self) -> None:
        self.account_id = accounts.US_ACCOUNT

    def get_accounts(self) -> list[BrokerAccount]:
        now = utc_now()
        return [
            BrokerAccount(
                id=account.account_id,
                account_number_hash=f"demo:{account.account_id}",
                account_alias=account.alias,
                account_type=account.account_type,
                base_currency=account.currency,
                status="connected_mock_readonly",
                last_sync_at=now,
            )
            for account in accounts.ACCOUNTS.values()
        ]

    def list_cached_accounts(self) -> list[BrokerAccount]:
        return self.get_accounts()

    def get_account_summary(self, account_id: str) -> AccountSummary:
        self._require(account_id)
        return accounts.demo_summary(account_id)

    def get_positions(self, account_id: str) -> list[Position]:
        self._require(account_id)
        return accounts.demo_positions(account_id)

    def get_transactions(self, account_id: str, start_date: date, end_date: date) -> list[Transaction]:
        self._require(account_id)
        return [row for row in accounts.demo_transactions(account_id) if start_date <= row.trade_date <= end_date]

    def get_open_orders_readonly(self, account_id: str) -> list[OpenOrderReadOnly]:
        return []

    def get_latest_price(self, symbol: str) -> float:
        price = market.close_on(symbol, market.last_session())
        if price is None:
            raise KeyError(f"No demo price for {symbol}")
        return price

    def health_check(self) -> dict[str, str]:
        return {
            "status": "healthy",
            "mode": "mock_ibkr_readonly",
            "trading": "disabled",
            "credential_storage": "no_ibkr_credentials_stored",
        }

    @staticmethod
    def _require(account_id: str) -> None:
        if account_id not in accounts.ACCOUNTS:
            raise KeyError(f"Unknown demo account {account_id}")
