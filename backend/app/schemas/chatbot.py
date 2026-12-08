from enum import Enum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

from app.schemas.common import StrictRequestModel, trim_required_str

RequiredTrimmedStr = Annotated[str, BeforeValidator(trim_required_str)]


class ChatbotMatchType(str, Enum):
    FAQ = "faq"
    GREETING = "greeting"
    OUT_OF_SCOPE = "out_of_scope"
    FALLBACK = "fallback"


class ChatbotRouteLink(BaseModel):
    label: str
    path: str


class ChatbotSuggestionsResponse(BaseModel):
    greeting: str
    suggested_questions: list[str] = Field(default_factory=list)


class ChatbotQueryRequest(StrictRequestModel):
    message: RequiredTrimmedStr = Field(min_length=1, max_length=500)


class ChatbotQueryResponse(BaseModel):
    reply: str
    match_type: ChatbotMatchType
    matched: bool
    topic_id: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    suggested_routes: list[ChatbotRouteLink] = Field(default_factory=list)
    suggested_questions: list[str] = Field(default_factory=list)
