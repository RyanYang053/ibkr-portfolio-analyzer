"""Turn target weights into whole-share trades. It proposes; the user places any order."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping

from app.schemas.domain import Position

EPSILON = 1e-6


class RebalanceError(ValueError):
    """The request cannot be turned into a plan. The message is written for the user."""


@dataclass
class _Line:
    key: str
    symbol: str
    name: str
    unit_value: float  # base currency per share or contract
    quantity: float
    average_cost: float
    target: float  # base currency
    trade: int = 0

    @property
    def value(self) -> float:
        return self.unit_value * self.quantity

    @property
    def planned(self) -> float:
        return self.unit_value * (self.quantity + self.trade)


def position_key(position: Position) -> str:
    return f"{position.symbol.upper()}:{position.con_id}" if position.con_id is not None else position.symbol.upper()


def _affordable(line: _Line, budget: float) -> int:
    return max(0, math.floor(budget / line.unit_value + EPSILON))


def _buy(lines: Iterable[_Line], budget: float) -> float:
    """Spend ``budget`` where the shortfall is largest. Returns what is left.

    Money is first split in proportion to each shortfall, then the remainder goes share by
    share to whichever holding is still furthest below its target.
    """
    short = [line for line in lines if line.target - line.planned > EPSILON]
    needed = sum(line.target - line.planned for line in short)
    if needed <= 0 or budget <= 0:
        return budget
    scale = min(1.0, budget / needed)
    for line in short:
        shares = _affordable(line, (line.target - line.planned) * scale)
        line.trade += shares
        budget -= shares * line.unit_value
    while True:
        # Buying a share must bring the holding closer to its target, not past it by more.
        options = [
            line for line in short if line.unit_value <= budget + EPSILON and line.target - line.planned > line.unit_value / 2
        ]
        if not options:
            return budget
        best = max(options, key=lambda line: line.target - line.planned)
        best.trade += 1
        budget -= best.unit_value


def build_rebalance_plan(
    positions: list[Position],
    cash: float,
    base_currency: str,
    targets: Mapping[str, float],
    rate: Callable[[str], float],
    *,
    contribution: float = 0.0,
    allow_sells: bool = True,
    drift_band: float = 0.0,
) -> dict[str, Any]:
    """``targets`` maps position keys to percent of the total; whatever is left stays in cash."""
    if any(not math.isfinite(value) or value < 0 for value in targets.values()):
        raise RebalanceError("Target weights must be zero or more.")
    if not math.isfinite(contribution) or contribution < 0:
        raise RebalanceError("New money must be zero or more.")
    assigned = sum(targets.values())
    if assigned > 100.0 + 1e-6:
        raise RebalanceError(f"The targets add up to {assigned:.1f}%. They can be at most 100%.")

    lines: list[_Line] = []
    fixed_value = 0.0
    for position in positions:
        unit = position.market_price * (position.multiplier or 1.0) * rate(position.currency)
        key = position_key(position)
        if unit <= 0 or position.quantity < 0 or key not in targets:
            # Shorts, options without a target and unpriced rows are left alone.
            fixed_value += position.market_value * rate(position.currency)
            continue
        lines.append(
            _Line(
                key=key,
                symbol=position.symbol,
                name=position.company_name,
                unit_value=unit,
                quantity=position.quantity,
                average_cost=position.avg_cost * (position.multiplier or 1.0) * rate(position.currency),
                target=0.0,
            )
        )
    unknown = set(targets) - {line.key for line in lines}
    if unknown:
        raise RebalanceError(f"No priced long position for: {', '.join(sorted(unknown))}.")

    total = fixed_value + cash + contribution + sum(line.value for line in lines)
    if total <= 0:
        raise RebalanceError("The account value must be positive.")
    for line in lines:
        line.target = total * targets[line.key] / 100.0

    if allow_sells:
        for line in lines:
            excess = line.value - line.target
            if excess / total * 100.0 <= drift_band:
                continue
            # A target of zero closes the position, fractions included.
            shares = math.ceil(line.quantity) if targets[line.key] == 0 else round(excess / line.unit_value)
            line.trade = -min(shares, math.ceil(line.quantity))
    sold = sum(min(-line.trade, line.quantity) * line.unit_value for line in lines if line.trade < 0)
    cash_target = max(0.0, total * (100.0 - assigned) / 100.0 - fixed_value)
    budget = max(0.0, cash + contribution + sold - cash_target)
    # The band avoids needless trades between holdings; new money has to go somewhere.
    band = 0.0 if contribution > 0 else drift_band
    candidates = [line for line in lines if (line.target - line.value) / total * 100.0 > band and line.trade == 0]
    _buy(candidates, budget)

    rows: list[dict[str, Any]] = []
    bought = gains = 0.0
    for line in lines:
        quantity = max(float(line.trade), -line.quantity)
        amount = quantity * line.unit_value
        gain = -quantity * (line.unit_value - line.average_cost) if quantity < 0 else 0.0
        bought += max(amount, 0.0)
        gains += gain
        rows.append(
            {
                "key": line.key,
                "symbol": line.symbol,
                "name": line.name,
                "price": round(line.unit_value, 4),
                "quantity": round(line.quantity, 6),
                "current_percent": round(line.value / total * 100.0, 2),
                "target_percent": round(targets[line.key], 2),
                "trade_quantity": round(quantity, 6),
                "trade_value": round(amount, 2),
                "after_percent": round((line.value + amount) / total * 100.0, 2),
                "estimated_gain": round(gain, 2) if quantity < 0 else None,
            }
        )
    cash_after = cash + contribution + sold - bought
    before = sum(abs(row["current_percent"] - row["target_percent"]) for row in rows) / 2
    after = sum(abs(row["after_percent"] - row["target_percent"]) for row in rows) / 2
    return {
        "currency": base_currency,
        "total_value": round(total, 2),
        "contribution": round(contribution, 2),
        "allow_sells": allow_sells,
        "rows": sorted(rows, key=lambda row: -row["current_percent"]),
        "buy_value": round(bought, 2),
        "sell_value": round(sold, 2),
        "cash_before": round(cash, 2),
        "cash_after": round(cash_after, 2),
        "cash_after_percent": round(cash_after / total * 100.0, 2),
        "cash_target_percent": round(100.0 - assigned - fixed_value / total * 100.0, 2),
        "left_alone_percent": round(fixed_value / total * 100.0, 2),
        "estimated_realized_gain": round(gains, 2),
        "distance_before": round(before, 2),
        "distance_after": round(after, 2),
        "methodology": (
            "Whole shares at the latest price, before commissions and taxes. New purchases go first to the holdings "
            "furthest below target. Estimated gains use average cost. Nothing is sent to IBKR."
        ),
    }
