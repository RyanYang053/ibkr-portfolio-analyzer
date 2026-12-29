from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Any

# Map symbol -> (company_name, asset_class, exchange, currency, sector, industry, stock_type, is_etf, is_speculative)
SECURITIES_DB = {
    "QQQ": ("Invesco QQQ Trust", "ETF", "NASDAQ", "USD", "Technology", "Index ETF", "etf", True, False),
    "SPY": ("SPDR S&P 500 ETF Trust", "ETF", "NYSEARCA", "USD", "Diversified", "Index ETF", "etf", True, False),
    "MSFT": ("Microsoft Corporation", "STK", "NASDAQ", "USD", "Technology", "Software", "mega_cap_quality", False, False),
    "META": ("Meta Platforms", "STK", "NASDAQ", "USD", "Communication Services", "Internet", "mega_cap_quality", False, False),
    "GOOGL": ("Alphabet", "STK", "NASDAQ", "USD", "Communication Services", "Internet", "mega_cap_quality", False, False),
    "SOXX": ("iShares Semiconductor ETF", "ETF", "NASDAQ", "USD", "Technology", "Semiconductors", "etf", True, False),
    "SOFI": ("SoFi Technologies", "STK", "NASDAQ", "USD", "Financials", "Fintech", "fintech", False, False),
    "CRM": ("Salesforce", "STK", "NYSE", "USD", "Technology", "Software", "software", False, False),
    "CELH": ("Celsius Holdings", "STK", "NASDAQ", "USD", "Consumer Defensive", "Beverages", "consumer", False, False),
    "NKE": ("Nike", "STK", "NYSE", "USD", "Consumer Cyclical", "Apparel", "consumer", False, False),
    "IONQ": ("IonQ", "STK", "NYSE", "USD", "Technology", "Quantum Computing", "speculative_growth", False, True),
    "LAES": ("SEALSQ", "STK", "NASDAQ", "USD", "Technology", "Semiconductors", "speculative_growth", False, True),
    "INFQ": ("Infinite Acquisition Corp", "STK", "NASDAQ", "USD", "Technology", "Speculative", "speculative_growth", False, True),
    # Additional common assets
    "AMZN": ("Amazon.com Inc.", "STK", "NASDAQ", "USD", "Consumer Cyclical", "Internet Retail", "mega_cap_quality", False, False),
    "AAPL": ("Apple Inc.", "STK", "NASDAQ", "USD", "Technology", "Consumer Electronics", "mega_cap_quality", False, False),
    "NVDA": ("NVIDIA Corporation", "STK", "NASDAQ", "USD", "Technology", "Semiconductors", "mega_cap_quality", False, False),
    "TSLA": ("Tesla Inc.", "STK", "NASDAQ", "USD", "Consumer Cyclical", "Auto Manufacturers", "large_cap_growth", False, False),
}

REFERENCE_DIR = Path(__file__).resolve().parents[2] / "data" / "reference" / "financedatabase"

# FinanceDatabase uses GICS sector names; the rest of the app uses these.
_SECTOR_NAMES = {
    "Information Technology": "Technology",
    "Consumer Discretionary": "Consumer Cyclical",
    "Consumer Staples": "Consumer Defensive",
    "Health Care": "Healthcare",
    "Materials": "Basic Materials",
}
_SECTOR_WORDS = (
    ("semiconductor", "Technology"),
    ("technology", "Technology"),
    ("software", "Technology"),
    ("cybersecurity", "Technology"),
    ("health", "Healthcare"),
    ("biotech", "Healthcare"),
    ("pharma", "Healthcare"),
    ("bank", "Financials"),
    ("financial", "Financials"),
    ("energy", "Energy"),
    ("oil", "Energy"),
    ("utilit", "Utilities"),
    ("real estate", "Real Estate"),
    ("reit", "Real Estate"),
    ("industrial", "Industrials"),
    ("materials", "Basic Materials"),
    ("communication", "Communication Services"),
    ("consumer staples", "Consumer Defensive"),
    ("consumer discretionary", "Consumer Cyclical"),
)
_BOND_WORDS = ("bond", "treasury", "fixed income", "t-bill", "muni", "aggregate", "clo ", "mbs", "tips")
_COMMODITY_WORDS = ("gold", "silver", "commodity", "commodities", "bullion")
_CRYPTO_WORDS = ("bitcoin", "ethereum", "crypto")
_LISTING_SUFFIX = {"TSE": ".TO", "TSX": ".TO", "VENTURE": ".V", "LSE": ".L", "SEHK": ".HK", "ASX": ".AX"}


@lru_cache(maxsize=1)
def _reference_index() -> dict[str, dict[str, Any]]:
    """Symbol metadata from the vendored FinanceDatabase slice (offline, loaded once)."""
    index: dict[str, dict[str, Any]] = {}
    for filename, is_etf in (("equities_reference.csv", False), ("etfs_reference.csv", True)):
        path = REFERENCE_DIR / filename
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                symbol = (row.get("symbol") or "").strip().upper()
                if symbol and symbol not in index:
                    index[symbol] = {**row, "is_etf": is_etf}
    return index


def _etf_sector(name: str, category: str) -> str:
    """Classify a fund by what it holds.

    The dataset's own group column files broad index funds under single sectors (VOO as
    Financials, SCHD as Fixed Income), so the name and category decide instead. Anything
    that is not clearly one asset or one sector is Diversified.
    """
    text = f"{name} {category}".lower()
    if any(word in text for word in _CRYPTO_WORDS):
        return "Digital Assets"
    if any(word in text for word in _BOND_WORDS):
        return "Fixed Income"
    if any(word in text for word in _COMMODITY_WORDS) and "miner" not in text:
        return "Commodities"
    for word, sector in _SECTOR_WORDS:
        if word in text:
            return sector
    return "Diversified"


def _reference_row(symbol: str, currency: str | None, exchange: str | None) -> dict[str, Any] | None:
    index = _reference_index()
    # IBKR writes share classes with a space ("BRK B"); the dataset uses a dash.
    base = symbol.replace(" ", "-").replace(".", "-") if "." not in symbol[-3:] else symbol
    candidates = []
    suffix = _LISTING_SUFFIX.get((exchange or "").upper())
    if suffix:
        candidates.append(base + suffix)
    elif (currency or "").upper() == "CAD":
        candidates.append(base + ".TO")
    candidates += [symbol, base]
    for candidate in candidates:
        row = index.get(candidate)
        if row is None:
            continue
        listed = (row.get("currency") or "").upper()
        # The same ticker can be a different company on another exchange.
        if currency and listed and listed != currency.upper() and candidate == symbol:
            continue
        return row
    return None


def classify_security(
    symbol: str,
    sec_type: str = "STK",
    *,
    currency: str | None = None,
    exchange: str | None = None,
    is_etf: bool | None = None,
    name_hint: str | None = None,
) -> dict[str, Any]:
    """Describe an instrument, reporting "Unknown" when the reference data has no match.

    ``name_hint`` is the broker's own description, used for funds newer than the dataset.
    """
    sym = symbol.upper().strip()
    if sym in SECURITIES_DB:
        company, asset_class, listing, listed_currency, sector, industry, stock_type, etf, speculative = SECURITIES_DB[sym]
        if currency is None or currency.upper() == listed_currency:
            return {
                "company_name": company,
                "asset_class": asset_class,
                "exchange": listing,
                "currency": listed_currency,
                "sector": sector,
                "industry": industry,
                "stock_type": stock_type,
                "is_etf": etf,
                "is_speculative": speculative,
            }

    row = _reference_row(sym, currency, exchange) if sec_type in {"STK", "ETF"} or is_etf else None
    hint = (name_hint or "").strip()
    fund = bool(row["is_etf"]) if row else sec_type == "ETF" or (sec_type == "STK" and " ETF" in f" {hint.upper()}")
    if is_etf is not None:
        fund = is_etf
    name = (row.get("name") if row else None) or hint or sym
    if fund:
        category = (row.get("category") if row else None) or ""
        sector = _etf_sector(name, category)
        industry = category or "Exchange-traded fund"
    else:
        listed_sector = (row.get("sector") if row else None) or "Unknown"
        sector = _SECTOR_NAMES.get(listed_sector, listed_sector)
        industry = (row.get("industry") if row else None) or "Unknown"
    return {
        "company_name": name,
        "asset_class": "ETF" if fund and sec_type in {"STK", "ETF"} else sec_type,
        "exchange": exchange or (row.get("exchange") if row else "") or "",
        "currency": (currency or (row.get("currency") if row else None) or "USD").upper(),
        "sector": sector,
        "industry": industry,
        "stock_type": "etf" if fund else "unknown",
        "is_etf": fund,
        "is_speculative": False,
    }
