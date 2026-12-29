from typing import Any

from pydantic import ValidationError

from app.db.state_store import get_state_store
from app.schemas.domain import InvestorProfile, Position, Recommendation

NAMESPACE = "investor_profile"

DEFAULT_PROFILE: dict[str, Any] = {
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
    data = get_state_store().read_json(NAMESPACE, f"{user_id}:{account_id}", default=None)
    # The default is not saved: until the user confirms it, it must keep following the account.
    default = {**DEFAULT_PROFILE, "tax_residency": _default_residency(account_id)}
    try:
        return InvestorProfile.model_validate(data or default)
    except ValidationError:
        return InvestorProfile.model_validate(default)


def save_investor_profile(profile: InvestorProfile, account_id: str, *, user_id: str) -> None:
    """Save the investor profile for a tenant/account scope."""
    get_state_store().write_json(NAMESPACE, f"{user_id}:{account_id}", profile.model_dump())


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
