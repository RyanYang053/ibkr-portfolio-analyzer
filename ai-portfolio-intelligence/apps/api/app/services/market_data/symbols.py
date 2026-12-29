"""Translate broker symbols to market-data symbols.

IBKR identifies a listing by symbol, exchange and currency; quote services put the
exchange into the ticker. Looking up the bare symbol returns the US listing, which can be
a different company (``CNR`` is Canadian National in Toronto and a coal producer in New
York), so every price lookup for a held position goes through here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.schemas.domain import Position

_EXCHANGE_SUFFIX = {
    "TSE": ".TO", "TSX": ".TO", "VENTURE": ".V", "TSXV": ".V", "AEQLIT": ".NE", "NEOE": ".NE", "CSE": ".CN",
    "LSE": ".L", "LSEETF": ".L",
    "IBIS": ".DE", "IBIS2": ".DE", "XETRA": ".DE", "FWB": ".F",
    "AEB": ".AS", "SBF": ".PA", "ENEXT.BE": ".BR", "BVL": ".LS", "BVME": ".MI", "BVME.ETF": ".MI", "BM": ".MC",
    "EBS": ".SW", "SFB": ".ST", "OSE": ".OL", "CPH": ".CO", "HEX": ".HE", "VSE": ".VI",
    "SEHK": ".HK", "TSEJ": ".T", "ASX": ".AX", "SGX": ".SI", "KSE": ".KS", "NSE": ".NS",
}
# Used only when the exchange is unknown, for currencies with one dominant exchange.
_CURRENCY_SUFFIX = {"CAD": ".TO", "GBP": ".L", "HKD": ".HK", "JPY": ".T", "AUD": ".AX", "CHF": ".SW", "SEK": ".ST",
                    "NOK": ".OL", "DKK": ".CO", "SGD": ".SI", "INR": ".NS"}


def market_symbol(symbol: str, currency: str | None = None, exchange: str | None = None) -> str:
    base = symbol.strip().upper()
    if not base or "=" in base or base.startswith("^"):
        return base
    suffix = _EXCHANGE_SUFFIX.get((exchange or "").upper())
    if suffix is None and (currency or "USD").upper() != "USD":
        suffix = _CURRENCY_SUFFIX.get((currency or "").upper())
    # Share classes: IBKR "BRK B" or "BRK.B", quote services "BRK-B".
    if suffix is None:
        return base.replace(" ", "-").replace(".", "-") if len(base.rsplit(".", 1)[-1]) == 1 else base.replace(" ", "-")
    if base.endswith(suffix):
        return base
    if suffix == ".HK" and base.isdigit():
        base = base.zfill(4)
    return base.replace(" ", "-").replace(".", "-") + suffix


def quote_unit(currency: str | None) -> float:
    """London, Johannesburg and Tel Aviv quote in hundredths of the currency IBKR uses."""
    return 0.01 if currency in {"GBp", "GBX", "ZAc", "ILA"} else 1.0


def position_market_symbol(position: Position) -> str:
    return market_symbol(position.symbol, position.currency, position.exchange)


def bare_symbol(symbol: str) -> str:
    """Remove a known exchange suffix (``CNR.TO`` to ``CNR``)."""
    name = symbol.strip().upper()
    for suffix in sorted(set(_EXCHANGE_SUFFIX.values()), key=len, reverse=True):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name
