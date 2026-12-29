"""Two fictional accounts whose every balance is derived from one ledger.

The ledger is a list of ordinary broker transactions. Cash, holdings, cost basis and each
day's net asset value are computed from it and the synthetic prices, so the demo obeys the
same accounting identities as a real account: returns, tax lots, dividends and P&L all
reconcile, because none of them is typed in by hand.
"""

from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from app.core.cache import shared_cache
from app.schemas.domain import AccountSummary, Position, Transaction
from app.services.demo import market

US_ACCOUNT = "MOCK-001"
CA_ACCOUNT = "MOCK-002"
LEDGER_SOURCE = "mock_flex_query"
OPENED = date(2024, 1, 2)

CON_IDS = {
    "SPY": 756733,
    "QQQ": 320227571,
    "AAPL": 265598,
    "MSFT": 272093,
    "GOOGL": 208813720,
    "AMZN": 3691937,
    "NVDA": 4815747,
    "META": 107113386,
}


@dataclass(frozen=True)
class DemoAccount:
    account_id: str
    alias: str
    account_type: str
    currency: str
    opening_deposit: float
    monthly_deposit: float
    opening_weights: dict[str, float]
    monthly_buys: tuple[str, ...]  # rotated month by month
    events: tuple[tuple[date, str, str, float], ...]  # (date, action, symbol, amount or share of holding)
    foreign_symbols: frozenset[str] = frozenset()  # USD holdings of a non-USD account


ACCOUNTS: dict[str, DemoAccount] = {
    US_ACCOUNT: DemoAccount(
        account_id=US_ACCOUNT,
        alias="Demo US Margin",
        account_type="Individual",
        currency="USD",
        opening_deposit=120_000.0,
        monthly_deposit=2_000.0,
        opening_weights={
            "SPY": 0.20,
            "QQQ": 0.10,
            "MSFT": 0.09,
            "AAPL": 0.08,
            "GOOGL": 0.07,
            "NVDA": 0.05,
            "JPM": 0.07,
            "COST": 0.05,
            "KO": 0.04,
            "SCHD": 0.07,
            "TLT": 0.05,
            "NKE": 0.03,
            "IONQ": 0.03,
        },
        monthly_buys=("SPY", "AMZN", "QQQ", "SCHD", "SPY", "META", "MSFT", "SPY", "GLD", "AMZN", "SPY", "XOM"),
        events=(
            (date(2024, 5, 14), "sell", "NVDA", 0.20),
            (date(2024, 11, 12), "sell", "NKE", 0.50),
            (date(2025, 1, 14), "withdrawal", "CASH", 9_000.0),
            (date(2025, 2, 11), "sell", "AAPL", 0.25),
            (date(2025, 6, 10), "deposit", "CASH", 15_000.0),
            (date(2025, 6, 12), "buy", "GLD", 7_500.0),
            (date(2025, 9, 9), "sell", "NVDA", 0.20),
            (date(2025, 12, 9), "sell", "NKE", 1.00),
            (date(2026, 3, 10), "sell", "IONQ", 0.35),
            (date(2026, 4, 14), "withdrawal", "CASH", 6_000.0),
            (date(2026, 8, 11), "sell", "TLT", 0.40),
        ),
    ),
    CA_ACCOUNT: DemoAccount(
        account_id=CA_ACCOUNT,
        alias="Demo Canadian Cash",
        account_type="Individual",
        currency="CAD",
        opening_deposit=70_000.0,
        monthly_deposit=1_000.0,
        opening_weights={"XIU": 0.28, "RY": 0.16, "ENB": 0.14, "SHOP": 0.10, "CNR": 0.09, "VTI": 0.18},
        monthly_buys=("XIU", "VTI", "RY", "XIU", "ENB", "VTI"),
        events=(
            (date(2025, 3, 11), "sell", "SHOP", 0.30),
            (date(2025, 10, 14), "sell", "CNR", 0.50),
            (date(2026, 5, 12), "withdrawal", "CASH", 5_000.0),
        ),
        foreign_symbols=frozenset({"VTI"}),
    ),
}


@dataclass
class DemoBooks:
    account: DemoAccount
    transactions: list[Transaction] = field(default_factory=list)
    days: list[date] = field(default_factory=list)
    nav: list[float] = field(default_factory=list)
    cash: list[float] = field(default_factory=list)
    holdings: list[dict[str, float]] = field(default_factory=list)
    average_cost: dict[str, float] = field(default_factory=dict)
    realized: float = 0.0
    flows: dict[date, float] = field(default_factory=dict)


class _Bookkeeper:
    def __init__(self, account: DemoAccount) -> None:
        self.account = account
        self.books = DemoBooks(account)
        self.cash = 0.0
        self.quantity: dict[str, float] = defaultdict(float)
        self.cost: dict[str, float] = defaultdict(float)
        self.random = random.Random(f"demo-ledger:{account.account_id}")
        self.sequence = 0

    def currency(self, symbol: str) -> str:
        return "USD" if symbol in self.account.foreign_symbols else self.account.currency

    def to_base(self, symbol: str, day: date) -> float:
        return market.demo_fx_rate(self.currency(symbol), self.account.currency, day)

    def price(self, symbol: str, day: date) -> float:
        price = market.close_on(symbol, day)
        assert price is not None
        return price

    def record(self, day: date, action: str, symbol: str, **values) -> None:
        self.sequence += 1
        self.books.transactions.append(
            Transaction(
                account_id=self.account.account_id,
                symbol=symbol,
                trade_date=day,
                action=action,  # type: ignore[arg-type]
                source=LEDGER_SOURCE,
                transaction_id=f"{self.account.account_id}:{self.sequence:05d}",
                con_id=CON_IDS.get(symbol),
                **values,
            )
        )

    def cash_event(self, day: date, action: str, amount: float, description: str) -> None:
        signed = -amount if action == "withdrawal" else amount
        self.cash += signed
        if action in {"deposit", "withdrawal"}:
            self.books.flows[day] = self.books.flows.get(day, 0.0) + signed
        self.record(
            day,
            action,
            "CASH",
            quantity=1.0,
            price=amount,
            amount=amount,
            currency=self.account.currency,
            description=description,
        )

    def trade(self, day: date, symbol: str, quantity: float) -> None:
        """Buy (positive) or sell (negative) whole shares near the closing price."""
        if quantity == 0:
            return
        price = round(self.price(symbol, day) * (1 + self.random.uniform(-0.003, 0.003)), 2)
        rate = self.to_base(symbol, day)
        commission = 1.0
        value = abs(quantity) * price
        if quantity > 0:
            self.cash -= (value + commission) * rate
            self.cost[symbol] += value + commission
        else:
            share = abs(quantity) / self.quantity[symbol]
            released = self.cost[symbol] * share
            self.cost[symbol] -= released
            self.books.realized += (value - commission - released) * rate
            self.cash += (value - commission) * rate
        self.quantity[symbol] += quantity
        self.record(
            day,
            "buy" if quantity > 0 else "sell",
            symbol,
            quantity=abs(quantity),
            price=price,
            commission=commission,
            amount=round(value, 2),
            currency=self.currency(symbol),
            local_symbol=symbol,
        )

    def buy_value(self, day: date, symbol: str, value_in_base: float) -> None:
        unit = self.price(symbol, day) * self.to_base(symbol, day)
        affordable = min(value_in_base, max(self.cash - 250.0, 0.0))
        self.trade(day, symbol, float(int(affordable / unit)))

    def pay_dividend(self, day: date, symbol: str, per_share: float) -> None:
        held = self.quantity[symbol]
        gross = round(held * per_share, 2)
        if gross <= 0:
            return
        rate = self.to_base(symbol, day)
        common = {"currency": self.currency(symbol), "quantity": held}
        self.cash += gross * rate
        self.record(
            day, "dividend", symbol, price=per_share, amount=gross, description=f"{symbol} cash dividend", **common
        )
        if symbol in self.account.foreign_symbols:
            tax = round(gross * 0.15, 2)
            self.cash -= tax * rate
            self.record(
                day, "withholding_tax", symbol, price=tax, amount=tax, description=f"{symbol} dividend - US tax", **common
            )

    def close_day(self, day: date) -> None:
        held = {symbol: quantity for symbol, quantity in self.quantity.items() if quantity > 1e-9}
        invested = sum(
            quantity * self.price(symbol, day) * self.to_base(symbol, day) for symbol, quantity in held.items()
        )
        self.books.days.append(day)
        self.books.cash.append(round(self.cash, 2))
        self.books.nav.append(round(invested + self.cash, 2))
        self.books.holdings.append(held)


@shared_cache(maxsize=8)
def _books_through(account_id: str, end: date) -> DemoBooks:
    account = ACCOUNTS[account_id]
    keeper = _Bookkeeper(account)
    days = [day for day in market.sessions() if OPENED <= day <= end]
    traded = {symbol for symbol in account.opening_weights} | set(account.monthly_buys)
    dividends: dict[date, list[tuple[str, float]]] = defaultdict(list)
    for symbol in sorted(traded):
        for day, per_share in market.dividend_sessions(symbol):
            dividends[day].append((symbol, per_share))
    pending = sorted(account.events)
    opening = list(account.opening_weights.items())
    months_seen: set[tuple[int, int]] = {(OPENED.year, OPENED.month)}

    for index, day in enumerate(days):
        if index == 0:
            keeper.cash_event(day, "deposit", account.opening_deposit, "Electronic fund transfer")
        # Two opening purchases a day during the first weeks.
        if index >= 1 and opening:
            for symbol, weight in opening[:2]:
                keeper.buy_value(day, symbol, account.opening_deposit * weight)
            del opening[:2]
        month = (day.year, day.month)
        if month not in months_seen and day.day >= 5:
            months_seen.add(month)
            elapsed = (day.year - OPENED.year) * 12 + day.month - OPENED.month
            keeper.cash_event(day, "deposit", account.monthly_deposit, "Electronic fund transfer")
            symbol = account.monthly_buys[(elapsed - 1) % len(account.monthly_buys)]
            keeper.buy_value(day, symbol, account.monthly_deposit * 1.15)
            interest = round(max(keeper.cash, 0.0) * 0.024 / 12, 2)
            if interest > 0:
                keeper.cash_event(day, "interest", interest, "Credit interest")
        for symbol, per_share in dividends.get(day, []):
            keeper.pay_dividend(day, symbol, per_share)
        while pending and pending[0][0] <= day:
            _, action, symbol, size = pending.pop(0)
            if action == "sell":
                keeper.trade(day, symbol, -float(round(keeper.quantity[symbol] * size)))
            elif action == "buy":
                keeper.buy_value(day, symbol, size)
            else:
                keeper.cash_event(day, action, size, "Electronic fund transfer")
        keeper.close_day(day)

    books = keeper.books
    books.average_cost = {
        symbol: keeper.cost[symbol] / quantity for symbol, quantity in keeper.quantity.items() if quantity > 1e-9
    }
    return books


def books_for(account_id: str) -> DemoBooks:
    return _books_through(account_id, market.last_session())


def demo_transactions(account_id: str) -> list[Transaction]:
    return list(books_for(account_id).transactions) if account_id in ACCOUNTS else []


def demo_positions(account_id: str) -> list[Position]:
    from app.services.broker.securities import classify_security

    books = books_for(account_id)
    account = books.account
    day = books.days[-1]
    nav = books.nav[-1]
    observed = datetime.now(timezone.utc)
    rows: list[Position] = []
    for symbol, quantity in books.holdings[-1].items():
        currency = "USD" if symbol in account.foreign_symbols else account.currency
        price = market.close_on(symbol, day) or 0.0
        cost = books.average_cost[symbol]
        value = round(quantity * price, 2)
        info = classify_security(symbol, "STK", currency=currency, exchange="TSE" if currency == "CAD" else None)
        if symbol == "XIU":  # not in the reference data
            info |= {"company_name": "iShares S&P/TSX 60 Index ETF", "sector": "Diversified", "industry": "Large Cap",
                     "is_etf": True, "stock_type": "etf", "asset_class": "ETF"}
        rows.append(
            Position(
                account_id=account_id,
                symbol=symbol,
                company_name=info["company_name"],
                asset_class=info["asset_class"],
                quantity=quantity,
                avg_cost=round(cost, 4),
                market_price=price,
                market_value=value,
                unrealized_pnl=round(value - cost * quantity, 2),
                currency=currency,
                exchange=info["exchange"],
                sector=info["sector"],
                industry=info["industry"],
                portfolio_weight=round(value * market.demo_fx_rate(currency, account.currency, day) / nav * 100, 4),
                stock_type=info["stock_type"],
                is_etf=info["is_etf"],
                is_speculative=info["is_speculative"],
                updated_at=observed,
                con_id=CON_IDS.get(symbol),
                local_symbol=symbol,
                price_source="mock_broker",
            )
        )
    return sorted(rows, key=lambda row: -row.portfolio_weight)


def demo_summary(account_id: str) -> AccountSummary:
    books = books_for(account_id)
    account = books.account
    nav, cash, day = books.nav[-1], books.cash[-1], books.days[-1]
    unrealized = sum(
        row.unrealized_pnl * market.demo_fx_rate(row.currency, account.currency, day)
        for row in demo_positions(account_id)
    )
    margin = round((nav - cash) * 0.25, 2)
    return AccountSummary(
        account_id=account_id,
        net_liquidation=nav,
        cash=cash,
        buying_power=round((nav - margin) * 2, 2),
        margin_requirement=margin,
        excess_liquidity=round(nav - margin, 2),
        total_unrealized_pnl=round(unrealized, 2),
        total_realized_pnl=round(books.realized, 2),
        base_currency=account.currency,
        data_timestamp=datetime.now(timezone.utc),
    )


@shared_cache(maxsize=8)
def _history_through(account_id: str, end: date):
    from app.services.portfolio.pnl_tracker import PortfolioPnLSnapshot, PositionPnL

    books = _books_through(account_id, end)
    account = books.account
    rows: list[PortfolioPnLSnapshot] = []
    for index, day in enumerate(books.days):
        nav = books.nav[index]
        previous = books.nav[index - 1] if index else None
        flow = books.flows.get(day, 0.0) if index else 0.0
        before = books.days[index - 1] if index else None
        positions: list[PositionPnL] = []
        for symbol, quantity in books.holdings[index].items():
            currency = "USD" if symbol in account.foreign_symbols else account.currency
            price = market.close_on(symbol, day) or 0.0
            old = market.close_on(symbol, before) if before else None
            positions.append(
                PositionPnL(
                    symbol=symbol,
                    con_id=CON_IDS.get(symbol),
                    currency=currency,
                    quantity=quantity,
                    market_price=price,
                    market_value=round(quantity * price, 2),
                    base_market_value=round(
                        quantity * price * market.demo_fx_rate(currency, account.currency, day), 2
                    ),
                    unrealized_pnl=0.0,
                    daily_pnl=round(quantity * (price - old), 2) if old else None,
                    daily_pnl_percent=round((price / old - 1) * 100, 4) if old else None,
                )
            )
        rows.append(
            PortfolioPnLSnapshot(
                date=day.isoformat(),
                timestamp=datetime(day.year, day.month, day.day, 21, 0, tzinfo=timezone.utc).isoformat(),
                net_liquidation=nav,
                cash=books.cash[index],
                buying_power=None,
                margin_requirement=None,
                daily_pnl=round(nav - previous, 2) if previous else 0.0,
                daily_pnl_percent=round((nav / previous - 1) * 100, 4) if previous else 0.0,
                positions=positions,
                is_mock=True,
                external_cash_flow=round(flow, 2),
                investment_return_percent=(
                    round(((nav - flow) / previous - 1) * 100, 6) if previous else None
                ),
                data_quality={
                    "daily_pnl": "account_value_change_not_cash_flow_adjusted",
                    "investment_return": "cash_flow_adjusted",
                    "valuation": "synthetic_demo",
                },
            )
        )
    return tuple(rows)


def demo_history(account_id: str):
    return list(_history_through(account_id, market.last_session())) if account_id in ACCOUNTS else []


def demo_coverage(account_id: str):
    from app.services.portfolio.ledger_coverage import build_ledger_coverage

    if account_id not in ACCOUNTS:
        return None
    today = date.today()
    return build_ledger_coverage(
        account_id,
        demo_transactions(account_id),
        ["mock_flex_cash_ledger"],
        period_start=OPENED - timedelta(days=1),
        period_end=max(today, market.last_session()),
        flex_statement_account_id=account_id,
    )
