from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Optional

from app.schemas.domain import Transaction
from app.services.portfolio.corporate_actions import parse_corporate_action
from app.services.tax.models import RealizedTaxLot, TaxAttributionReport, TaxLotMethod, TaxLotSnapshot

SUPERFICIAL_LOSS_WINDOW_DAYS = 30
# Income and cash movements never change a holding's cost base.
CASH_ONLY_ACTIONS = frozenset(
    {
        "deposit",
        "withdrawal",
        "contribution",
        "fx",
        "fee",
        "fee_reversal",
        "interest",
        "interest_reversal",
        "dividend",
        "dividend_reversal",
        "withholding_tax",
        "withholding_tax_reversal",
        "cash_in_lieu",
    }
)


@dataclass
class _AcbPool:
    quantity: float = 0.0
    total_cost_cad: float = 0.0


def superficial_loss_blocked_symbols(report: TaxAttributionReport) -> tuple[str, ...]:
    raw = report.data_quality.get("superficial_loss_blocked_symbols", "")
    if not raw:
        return ()
    return tuple(part.strip().upper() for part in raw.split(",") if part.strip())


def _convert_to_cad(
    amount: float,
    currency: str,
    trade_date: date,
    fx_resolver: Optional[Callable[..., float]],
    txn_fx_rate: float | None,
) -> tuple[float | None, str | None]:
    native = (currency or "CAD").upper()
    if native == "CAD":
        return amount, None
    if txn_fx_rate is not None and txn_fx_rate > 0:
        return amount * txn_fx_rate, "transaction_reported_fx"
    if fx_resolver is None:
        return None, "withheld_mixed_currency"
    try:
        rate = float(fx_resolver(native, "CAD", trade_date))
    except TypeError:
        return None, "withheld_mixed_currency"
    if rate <= 0:
        return None, "withheld_mixed_currency"
    return amount * rate, "transaction_date_fx"


def _description(txn: Transaction) -> str:
    return (txn.description or "").lower()


def _is_return_of_capital(txn: Transaction) -> bool:
    return txn.action in {"distribution", "dividend", "corporate_action"} and "return of capital" in _description(txn)


def _is_reinvested_distribution(txn: Transaction) -> bool:
    if txn.action not in {"dividend", "distribution"}:
        return False
    description = _description(txn)
    return any(token in description for token in ("reinvest", "drip", "reinvested"))


def _balance_on(transactions: list[Transaction], symbol: str, day: date) -> float:
    """Shares held at the end of ``day``, including the effect of splits."""
    held = 0.0
    for txn in transactions:
        if txn.symbol.upper() != symbol or txn.trade_date > day:
            continue
        if txn.action == "buy":
            held += abs(txn.quantity)
        elif txn.action == "sell":
            held -= abs(txn.quantity)
        elif txn.action == "corporate_action":
            action = parse_corporate_action(txn)
            if action and action.action_type == "split":
                held *= action.ratio
    return max(held, 0.0)


@dataclass(frozen=True)
class _SuperficialLoss:
    denied_fraction: float
    own_share: float  # part of the denied loss that returns to this account's own ACB


def _superficial_loss(
    symbol: str,
    sold_on: date,
    quantity_sold: float,
    own: list[Transaction],
    affiliated: list[Transaction],
) -> _SuperficialLoss | None:
    """Apply CRA's rule: denied fraction = min(sold, acquired, still held) / sold.

    "Acquired" counts purchases from 30 days before to 30 days after the sale, and "still
    held" is the balance at the end of that window, both including affiliated accounts.
    """
    start = sold_on - timedelta(days=SUPERFICIAL_LOSS_WINDOW_DAYS)
    end = sold_on + timedelta(days=SUPERFICIAL_LOSS_WINDOW_DAYS)

    def inside(rows: list[Transaction]) -> list[Transaction]:
        return [txn for txn in rows if txn.symbol.upper() == symbol and start <= txn.trade_date <= end]

    acquired = sum(abs(txn.quantity) for txn in inside(own + affiliated) if txn.action == "buy")
    own_balance = _balance_on(own, symbol, end)
    affiliated_balance = max(
        sum(
            abs(txn.quantity) if txn.action == "buy" else -abs(txn.quantity)
            for txn in inside(affiliated)
            if txn.action in {"buy", "sell"}
        ),
        0.0,
    )
    denied_quantity = min(quantity_sold, acquired, own_balance + affiliated_balance)
    if denied_quantity <= 1e-9:
        return None
    return _SuperficialLoss(
        denied_fraction=denied_quantity / quantity_sold,
        own_share=min(1.0, own_balance / denied_quantity),
    )


def build_canadian_acb_report(
    account_id: str,
    transactions: list[Transaction],
    *,
    period_start: date | None = None,
    period_end: date | None = None,
    fx_resolver: Optional[Callable[..., float]] = None,
    affiliated_accounts: list[str] | None = None,
    affiliated_transactions: list[Transaction] | None = None,
) -> TaxAttributionReport:
    pools: dict[tuple[str, int | None], _AcbPool] = defaultdict(_AcbPool)
    realized: list[RealizedTaxLot] = []
    # Denied losses waiting for the repurchase that will carry them (nothing was held then).
    carried: dict[tuple[str, int | None], float] = defaultdict(float)
    blocked_symbols: set[str] = set()
    fx_status: str | None = None
    superficial_adjustments = 0
    roc_adjustments = 0
    reinvest_adjustments = 0
    unsupported_events = 0
    affiliated_txns = sorted(affiliated_transactions or [], key=lambda item: item.trade_date)
    # A sale just before period_end can be affected by purchases just after it.
    everything = sorted(transactions, key=lambda item: item.trade_date)

    # Superficial-loss completeness requires affiliated household data. Missing or
    # incomplete affiliated coverage is fail-closed provisional — not filing-ready.
    if affiliated_accounts and affiliated_txns:
        methodology_status = "affiliated_accounts_applied"
        affiliated_detail = "affiliated_accounts_applied"
    elif affiliated_accounts:
        methodology_status = "provisional_affiliated_data_required"
        affiliated_detail = "provisional_affiliated_accounts_missing_transactions"
    else:
        methodology_status = "provisional_affiliated_data_required"
        affiliated_detail = "provisional_no_affiliated_accounts"

    ordered = sorted(
        (txn for txn in transactions if period_end is None or txn.trade_date <= period_end),
        key=lambda item: (item.trade_date, item.transaction_id or "", item.symbol, item.action),
    )

    for txn in ordered:
        key = (txn.symbol.upper(), txn.con_id)
        if txn.action in {"transfer", "transfer_in", "transfer_out"}:
            unsupported_events += 1
            continue

        if _is_return_of_capital(txn):
            pool = pools[key]
            if pool.quantity <= 1e-9:
                unsupported_events += 1
                continue
            amount = abs(txn.amount) if txn.amount is not None else abs(txn.quantity * txn.price)
            converted, status = _convert_to_cad(amount, txn.currency, txn.trade_date, fx_resolver, txn.fx_rate)
            if converted is None:
                fx_status = status
                continue
            if status:
                fx_status = status
            pool.total_cost_cad = max(0.0, pool.total_cost_cad - converted)
            roc_adjustments += 1
            continue

        if _is_reinvested_distribution(txn):
            pool = pools[key]
            amount = abs(txn.amount) if txn.amount is not None else abs(txn.quantity * txn.price)
            converted, status = _convert_to_cad(amount, txn.currency, txn.trade_date, fx_resolver, txn.fx_rate)
            if converted is None:
                fx_status = status
                continue
            if status:
                fx_status = status
            pool.total_cost_cad += converted
            reinvest_adjustments += 1
            continue

        if txn.action == "corporate_action":
            action = parse_corporate_action(txn)
            if action and action.action_type in {"split", "split_bonus"}:
                ratio = action.ratio if action.action_type == "split" else 2.0
                pool = pools[key]
                if pool.quantity > 0:
                    pool.quantity *= ratio
            elif _is_return_of_capital(txn):
                pass
            else:
                unsupported_events += 1
            continue

        if txn.action == "buy":
            notional = txn.price * txn.multiplier + (txn.commission / abs(txn.quantity) if txn.quantity else 0.0)
            converted, status = _convert_to_cad(
                notional * abs(txn.quantity),
                txn.currency,
                txn.trade_date,
                fx_resolver,
                txn.fx_rate,
            )
            if converted is None:
                fx_status = status
                continue
            if status:
                fx_status = status
            pool = pools[key]
            pool.quantity += abs(txn.quantity)
            pool.total_cost_cad += converted + carried.pop(key, 0.0)
            continue

        if txn.action != "sell":
            if txn.action in CASH_ONLY_ACTIONS:
                continue
            unsupported_events += 1
            continue

        # Sales before the period still use up shares and cost; they are just not reported.
        reported = period_start is None or txn.trade_date >= period_start

        pool = pools[key]
        if pool.quantity <= 1e-9:
            if not reported:
                continue
            realized.append(
                RealizedTaxLot(
                    symbol=txn.symbol.upper(),
                    tax_realized_gain_loss=None,
                    short_term_gain_loss=None,
                    long_term_gain_loss=None,
                    quantity_sold=abs(txn.quantity),
                    proceeds=None,
                    cost_basis=None,
                    holding_period_days=0,
                    method=TaxLotMethod.ACB,
                    jurisdiction="CA",
                    methodology_status=methodology_status,
                )
            )
            continue

        acb_per_share = pool.total_cost_cad / pool.quantity
        matched = min(abs(txn.quantity), pool.quantity)
        proceeds_per_share = txn.price * txn.multiplier - (txn.commission / abs(txn.quantity) if txn.quantity else 0.0)
        proceeds, status = _convert_to_cad(
            proceeds_per_share,
            txn.currency,
            txn.trade_date,
            fx_resolver,
            txn.fx_rate,
        )
        if proceeds is None:
            fx_status = status
            continue
        if status:
            fx_status = status
        cost = matched * acb_per_share
        gain = matched * proceeds - cost
        pool.quantity -= matched
        pool.total_cost_cad -= cost

        denied = 0.0
        if gain < 0:
            superficial = _superficial_loss(txn.symbol.upper(), txn.trade_date, matched, everything, affiliated_txns)
            if superficial is not None:
                denied = -gain * superficial.denied_fraction
                gain += denied
                returned = denied * superficial.own_share
                if pool.quantity > 1e-9:
                    pool.total_cost_cad += returned
                else:
                    carried[key] += returned
                if reported:
                    superficial_adjustments += 1
                    blocked_symbols.add(txn.symbol.upper())
        if not reported:
            continue
        realized.append(
            RealizedTaxLot(
                symbol=txn.symbol.upper(),
                tax_realized_gain_loss=round(gain, 2),
                short_term_gain_loss=None,
                long_term_gain_loss=None,
                quantity_sold=round(matched, 6),
                proceeds=round(matched * proceeds, 2),
                cost_basis=round(cost - denied, 2),
                holding_period_days=0,
                method=TaxLotMethod.ACB,
                jurisdiction="CA",
                methodology_status="provisional_superficial_loss_adjusted" if denied else methodology_status,
            )
        )

    open_lots = [
        TaxLotSnapshot(
            account_id=account_id,
            symbol=symbol,
            con_id=con_id,
            quantity=round(pool.quantity, 6),
            cost_basis_per_share=round(pool.total_cost_cad / pool.quantity, 6) if pool.quantity > 0 else 0.0,
            acquired_date=period_end or date.today(),
            currency="CAD",
            jurisdiction="CA",
            method=TaxLotMethod.ACB,
        )
        for (symbol, con_id), pool in pools.items()
        if pool.quantity > 1e-9
    ]

    if fx_status == "withheld_mixed_currency":
        status = "incomplete"
        total = None
    elif realized or open_lots:
        status = "provisional"
        total = round(sum(item.tax_realized_gain_loss or 0.0 for item in realized), 2)
    else:
        status = "missing"
        total = None

    data_quality = {
        "status": status,
        "tax_lot_method": "acb",
        "tax_labeling_jurisdiction": "CA",
        "tax_compliance_status": methodology_status,
        "affiliated_data_detail": affiliated_detail,
        "superficial_loss_adjustments": str(superficial_adjustments),
        "return_of_capital_adjustments": str(roc_adjustments),
        "reinvested_distribution_adjustments": str(reinvest_adjustments),
        "unsupported_event_count": str(unsupported_events),
    }
    if blocked_symbols:
        data_quality["superficial_loss_blocked_symbols"] = ",".join(sorted(blocked_symbols))
    if fx_status:
        data_quality["fx_conversion"] = fx_status
    if affiliated_accounts:
        data_quality["affiliated_account_count"] = str(len(affiliated_accounts))
        data_quality["affiliated_transaction_count"] = str(len(affiliated_txns))
    if methodology_status == "provisional_affiliated_data_required":
        data_quality["filing_ready"] = "false"
        data_quality["professional_language_allowed"] = "false"

    methodology = (
        "Canadian taxable reporting uses pooled adjusted cost base (ACB) in CAD with superficial-loss, "
        "return-of-capital, and reinvested-distribution adjustments."
    )
    if methodology_status == "affiliated_accounts_applied":
        methodology += (
            " Affiliated-account acquisitions inside the +/-30 day window are included when resolving "
            "superficial losses."
        )
    else:
        methodology += (
            " Filing-ready language is withheld until affiliated-account household linkages and ledgers "
            "are complete for superficial-loss review. Option assignment/exercise and comprehensive "
            "corporate actions remain provisional."
        )

    return TaxAttributionReport(
        account_id=account_id,
        jurisdiction="CA",
        method=TaxLotMethod.ACB,
        methodology_status=methodology_status,
        reporting_currency="CAD",
        open_lots=open_lots,
        realized_lots=realized,
        total_tax_realized_gain_loss=total,
        total_short_term=None,
        total_long_term=None,
        unmatched_sell_quantity=round(
            sum(item.quantity_sold for item in realized if item.tax_realized_gain_loss is None),
            6,
        ),
        data_quality=data_quality,
        methodology=methodology,
        period_start=period_start,
        period_end=period_end,
    )
