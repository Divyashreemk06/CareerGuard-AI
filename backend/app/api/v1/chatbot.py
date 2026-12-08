from fastapi import APIRouter, Depends

from app.api.deps import get_chatbot_service
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.chatbot import (
    ChatbotQueryRequest,
    ChatbotQueryResponse,
    ChatbotSuggestionsResponse,
)
from app.services.chatbot_service import ChatbotService

router = APIRouter(prefix="/chatbot", tags=["Chatbot"])


@router.get("/suggestions", response_model=ChatbotSuggestionsResponse)
def get_chatbot_suggestions(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    chatbot_service: ChatbotService = Depends(get_chatbot_service),
) -> ChatbotSuggestionsResponse:
    """Return initial greeting and suggested portal-help questions."""
    return chatbot_service.get_suggestions()


@router.post("/query", response_model=ChatbotQueryResponse)
def query_chatbot(
    payload: ChatbotQueryRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    chatbot_service: ChatbotService = Depends(get_chatbot_service),
) -> ChatbotQueryResponse:
    """Answer a portal-help question deterministically within per-user rate limits."""
    return chatbot_service.answer_query(current_user.id, payload.message)
