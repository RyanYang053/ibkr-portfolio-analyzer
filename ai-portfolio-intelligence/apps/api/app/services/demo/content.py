"""Synthetic company data for demo mode: fundamentals, news and events."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Any

from app.schemas.domain import FundamentalSnapshot, recent_mock_date
from app.services.demo import market

# revenue growth, gross margin, operating margin, FCF ($bn), cash ($bn), debt ($bn),
# forward P/E, EV/sales, FCF yield, return on equity
_COMPANIES: dict[str, tuple[float, float, float, float, float, float, float, float, float, float]] = {
    "AAPL": (0.05, 0.46, 0.31, 105.0, 62.0, 101.0, 29.0, 8.1, 0.031, 1.45),
    "MSFT": (0.15, 0.69, 0.45, 72.0, 78.0, 67.0, 31.0, 12.4, 0.022, 0.34),
    "NVDA": (0.42, 0.74, 0.61, 66.0, 43.0, 10.0, 33.0, 21.5, 0.021, 1.02),
    "GOOGL": (0.12, 0.58, 0.32, 71.0, 95.0, 28.0, 21.0, 6.6, 0.034, 0.32),
    "META": (0.17, 0.82, 0.42, 52.0, 70.0, 49.0, 24.0, 9.2, 0.035, 0.36),
    "AMZN": (0.11, 0.49, 0.11, 47.0, 101.0, 135.0, 32.0, 3.3, 0.021, 0.23),
    "COST": (0.08, 0.13, 0.04, 7.6, 13.0, 8.0, 48.0, 1.5, 0.018, 0.31),
    "UNH": (0.09, 0.20, 0.07, 19.0, 28.0, 76.0, 18.0, 1.2, 0.042, 0.20),
    "KO": (0.04, 0.60, 0.29, 9.8, 14.0, 45.0, 23.0, 6.7, 0.034, 0.41),
    "XOM": (-0.03, 0.31, 0.13, 32.0, 24.0, 42.0, 13.0, 1.5, 0.066, 0.13),
    "NKE": (-0.08, 0.44, 0.08, 4.1, 9.2, 12.0, 27.0, 2.2, 0.036, 0.25),
    "IONQ": (0.86, 0.52, -3.10, -0.13, 0.36, 0.02, 0.0, 85.0, -0.012, -0.61),
    "SHOP": (0.26, 0.51, 0.15, 1.7, 5.1, 1.1, 68.0, 13.8, 0.012, 0.15),
    "CNR": (0.02, 0.43, 0.38, 3.2, 0.5, 20.0, 18.0, 7.9, 0.034, 0.24),
    "ENB": (0.06, 0.35, 0.19, 5.9, 2.1, 98.0, 19.0, 4.4, 0.047, 0.10),
}
_BANKS = {"JPM": (0.07, 0.17, 2.6, 0.031, 13.0), "RY": (0.06, 0.15, 2.0, 0.028, 13.5)}
_BILLION = 1_000_000_000


def demo_fundamentals(symbol: str) -> FundamentalSnapshot:
    from app.services.broker.securities import classify_security

    name = symbol.upper()
    info = classify_security(name)
    base: dict[str, Any] = {"symbol": name, "period": "TTM", "report_date": recent_mock_date(42)}
    if name in _BANKS:
        growth, roe, price_to_book, margin, multiple = _BANKS[name]
        return FundamentalSnapshot(
            **base, revenue_growth_yoy=growth, gross_margin=0.62, operating_margin=0.38, free_cash_flow=0.0,
            cash=560 * _BILLION, total_debt=390 * _BILLION, pe_forward=multiple, ev_sales=None, fcf_yield=None,
            price_to_tangible_book=price_to_book, return_on_equity=roe, net_interest_margin=margin,
        )
    row = _COMPANIES.get(name)
    if row is None:
        # Any other symbol gets stable, sector-neutral figures drawn from its own name.
        generator = random.Random(f"demo-fundamentals:{name}")
        growth, gross = generator.uniform(-0.04, 0.16), generator.uniform(0.28, 0.62)
        row = (growth, gross, gross * generator.uniform(0.25, 0.5), generator.uniform(0.4, 9.0),
               generator.uniform(1.0, 20.0), generator.uniform(1.0, 30.0), generator.uniform(13, 32),
               generator.uniform(1.2, 7.5), generator.uniform(0.02, 0.06), generator.uniform(0.08, 0.28))
    growth, gross, operating, cash_flow, cash, debt, multiple, sales_multiple, cash_yield, roe = row
    snapshot = FundamentalSnapshot(
        **base,
        revenue_growth_yoy=round(growth, 4),
        gross_margin=round(gross, 4),
        operating_margin=round(operating, 4),
        free_cash_flow=round(cash_flow * _BILLION),
        cash=round(cash * _BILLION),
        total_debt=round(debt * _BILLION),
        pe_forward=round(multiple, 1) or None,
        ev_sales=round(sales_multiple, 1),
        fcf_yield=round(cash_yield, 4),
        return_on_equity=round(roe, 4),
    )
    extras = {
        "Financials": {"price_to_tangible_book": 1.3, "return_on_equity": 0.14, "net_interest_margin": 0.032},
        "Real Estate": {"ffo_per_share": 4.2, "occupancy_rate": 0.96},
        "Utilities": {"rate_base_growth": 0.03, "allowed_roe": 0.10},
    }
    return snapshot.model_copy(update=extras.get(info["sector"], {}))


def demo_news(symbol: str) -> list[dict[str, object]]:
    """Headlines that only describe the synthetic price series, never real companies' affairs."""
    name = symbol.upper()
    end = market.last_session()
    try:
        bars = market.price_history(name, end - timedelta(days=45), end)
    except KeyError:
        return []
    if len(bars) < 22:
        return []
    closes = [float(bar["close"]) for bar in bars]
    month = (closes[-1] / closes[-22] - 1) * 100
    largest = max(range(len(closes) - 10, len(closes)), key=lambda index: abs(closes[index] / closes[index - 1] - 1))
    move = (closes[largest] / closes[largest - 1] - 1) * 100
    stamp = datetime(end.year, end.month, end.day, 21, 5, tzinfo=timezone.utc)
    items = [
        (f"{name} {'gained' if month >= 0 else 'lost'} {abs(month):.1f}% over the past month in the demo market",
         f"The synthetic close moved from {closes[-22]:.2f} to {closes[-1]:.2f}.", 0),
        (f"Largest recent move for {name}: {move:+.1f}% on {bars[largest]['date']}",
         "Demo headline generated from the synthetic price series.", 1),
    ]
    paid = [row for row in market.dividend_sessions(name) if (end - row[0]).days <= 40]
    if paid:
        day, amount = paid[-1]
        items.append((f"{name} went ex-dividend on {day.isoformat()}", f"{amount:.4f} per share in the demo ledger.", 2))
    return [
        {
            "symbol": name,
            "title": title,
            "summary": summary,
            "link": "",
            "providerPublishTime": int((stamp - timedelta(hours=9 * offset)).timestamp()),
            "source": "mock_news",
        }
        for title, summary, offset in items
    ]
