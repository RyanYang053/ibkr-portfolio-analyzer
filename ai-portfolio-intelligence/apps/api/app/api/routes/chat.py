"""Questions about the portfolio."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.account_deps import resolve_authorized_account_ids
from app.api.auth_deps import Principal, get_current_principal
from app.api.deps import get_broker_adapter
from app.core.audit import log_audit_action
from app.services.ai.assistant import answer
from app.services.broker.base import BrokerAdapter

router = APIRouter(prefix="/ai/chat", tags=["ai"], dependencies=[Depends(get_current_principal)])


class ChatMessage(BaseModel):
    role: Literal["user", "model"]
    content: str = Field(max_length=20_000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    tagged_symbols: list[str] = Field(default_factory=list, max_length=4)
    history: list[ChatMessage] = Field(default_factory=list, max_length=50)
    # None: money amounts are sent to a model on this computer but not to a cloud service.
    share_amounts: Optional[bool] = None


@router.post("")
def chat(
    payload: ChatRequest,
    account_id: Optional[str] = None,
    adapter: BrokerAdapter = Depends(get_broker_adapter),
    principal: Principal = Depends(get_current_principal),
) -> dict[str, object]:
    resolve_authorized_account_ids(adapter, principal, account_id)
    result = answer(
        payload.message,
        account_id or "all",
        history=[item.model_dump() for item in payload.history],
        symbols=[symbol.strip().upper()[:12] for symbol in payload.tagged_symbols if symbol.strip()],
        share_amounts=payload.share_amounts,
    )
    log_audit_action(
        action="ai_question_answered",
        object_type="portfolio",
        actor_id=principal.user_id,
        metadata={"provider": result["provider"], "amounts_shared": result["amounts_shared"]},
    )
    return result
