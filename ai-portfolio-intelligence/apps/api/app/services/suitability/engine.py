import json
import os

from app.core.paths import writable_data_dir
from app.schemas.domain import InvestorProfile, Position, Recommendation

DATA_DIR = writable_data_dir()
PROFILE_FILE = os.path.join(DATA_DIR, "investor_profile.json")

DEFAULT_PROFILE = {
    "objective": "Growth",
    "time_horizon_years": 10,
    "risk_tolerance": "High",
    "risk_capacity": "Medium",
    "liquidity_needs": 10000.0,
    "net_worth_range": "100k-500k",
    "tax_residency": "Canada",
    "account_type": "Tax-Free",
    "restrictions": []
}


def _default_residency(account_id: str) -> str:
    """Tax lots need a jurisdiction before the user has chosen one; the account currency is the best clue."""
    from app.core.config import settings

    currency = None
    if settings.broker_mode == "mock_ibkr_readonly":
        from app.services.demo.accounts import ACCOUNTS

        currency = ACCOUNTS[account_id].currency if account_id in ACCOUNTS else None
    elif settings.broker_mode == "flex_readonly":
        from app.services.broker.flex_store import read_account_record

        currency = (read_account_record(account_id) or {}).get("base_currency")
    else:
        from app.services.broker.ibkr_readonly import IBKRReadOnlyAdapter

        accounts = IBKRReadOnlyAdapter().list_cached_accounts()
        currency = next((item.base_currency for item in accounts if item.id == account_id), None)
    return {"USD": "US", "CAD": "Canada"}.get(currency or "", DEFAULT_PROFILE["tax_residency"])


def get_investor_profile(account_id: str, *, user_id: str) -> InvestorProfile:
    """Load the investor profile for a tenant/account scope."""
    from app.db.legacy_bridge import read_json_with_legacy

    record_key = f"{user_id}:{account_id}"
    profile_path = os.path.join(DATA_DIR, f"investor_profile_{record_key.replace(':', '_')}.json")
    data = read_json_with_legacy(
        "investor_profile",
        record_key,
        profile_path if os.path.exists(profile_path) else None,
        default=None,
    )
    if data is None:
        # Not saved: a default the user never confirmed must keep following the account.
        return InvestorProfile(**{**DEFAULT_PROFILE, "tax_residency": _default_residency(account_id)})

    try:
        return InvestorProfile(**data)
    except Exception:
        return InvestorProfile(**DEFAULT_PROFILE)


def save_investor_profile(profile: InvestorProfile, account_id: str, *, user_id: str) -> None:
    """Save the investor profile for a tenant/account scope."""
    from app.db.legacy_bridge import write_json_state

    record_key = f"{user_id}:{account_id}"
    write_json_state("investor_profile", record_key, profile.model_dump())
    os.makedirs(DATA_DIR, exist_ok=True)
    profile_path = os.path.join(DATA_DIR, f"investor_profile_{record_key.replace(':', '_')}.json")
    with open(profile_path, "w", encoding="utf-8") as f:
        json.dump(profile.model_dump(), f, indent=2)


def check_position_suitability(profile: InvestorProfile, position: Position) -> list[str]:
    """Verify if a holding is suitable based on the investor profile."""
    warnings = []

    # 1. Speculative assets vs. risk profile
    if position.is_speculative:
        if profile.risk_tolerance == "Low":
            warnings.append(
                f"Speculative asset {position.symbol} is unsuitable for Low Risk Tolerance."
            )
        if profile.risk_capacity == "Low":
            warnings.append(
                f"Speculative asset {position.symbol} is high risk for Low Risk Capacity."
            )
        if profile.objective == "Capital Preservation":
            warnings.append(
                f"Speculative asset {position.symbol} is unsuitable for Capital Preservation objective."
            )

    # 2. Speculative position concentration
    if position.is_speculative and position.portfolio_weight > 3.0:
        warnings.append(
            f"Speculative position {position.symbol} has excessive concentration ({position.portfolio_weight:.2f}% vs. max 3.0% limit)."
        )

    # 3. Restrictions check
    if position.symbol in profile.restrictions:
        warnings.append(f"Position {position.symbol} violates explicit investment restriction list.")

    # 4. Cash limits and time horizon
    if profile.time_horizon_years < 3 and position.is_speculative:
        warnings.append(
            f"Speculative asset {position.symbol} is unsuitable for short time horizon (< 3 years)."
        )

    return warnings


def check_recommendation_suitability(profile: InvestorProfile, rec: Recommendation) -> list[str]:
    """Verify if a recommendation aligns with suitability policy."""
    warnings = []
    
    if rec.action in (
        "Strong Add",
        "Add",
        "High heuristic score",
        "Supportive score",
    ):
        # Check if the symbol is in restrictions
        if rec.symbol in profile.restrictions:
            warnings.append(f"High-score interpretation for {rec.symbol} conflicts with restriction list.")
        
        # Low risk profile filter
        if profile.risk_tolerance == "Low" and rec.score is not None and rec.score < 50:
            warnings.append(f"Lower-scored asset {rec.symbol} may be unsuitable for low risk tolerance.")
            
    return warnings
