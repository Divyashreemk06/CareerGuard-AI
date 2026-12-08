from enum import Enum
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class UserRole(str, Enum):
    USER = "user"
    ADMIN = "admin"


class PostingType(str, Enum):
    JOB = "job"
    INTERNSHIP = "internship"


class MlLabel(str, Enum):
    LEGITIMATE = "legitimate"
    FAKE = "fake"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ExplanationStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class RedFlagCode(str, Enum):
    UPFRONT_FEE_REQUESTED = "UPFRONT_FEE_REQUESTED"
    SENSITIVE_DOCUMENTS_REQUESTED = "SENSITIVE_DOCUMENTS_REQUESTED"
    INSTANT_OFFER_NO_INTERVIEW = "INSTANT_OFFER_NO_INTERVIEW"
    GUARANTEED_INCOME_CLAIM = "GUARANTEED_INCOME_CLAIM"
    FREE_EMAIL_DOMAIN = "FREE_EMAIL_DOMAIN"
    MESSAGING_APP_CONTACT_ONLY = "MESSAGING_APP_CONTACT_ONLY"
    MISSING_COMPANY_INFO = "MISSING_COMPANY_INFO"
    SUSPICIOUS_URL = "SUSPICIOUS_URL"
    URGENCY_PRESSURE = "URGENCY_PRESSURE"
    VAGUE_DESCRIPTION = "VAGUE_DESCRIPTION"


class ReportReason(str, Enum):
    UPFRONT_FEE = "upfront_fee"
    IMPERSONATING_COMPANY = "impersonating_company"
    FAKE_OFFER_LETTER = "fake_offer_letter"
    PERSONAL_DATA_THEFT = "personal_data_theft"
    SUSPICIOUS_CONTACT = "suspicious_contact"
    OTHER = "other"


class ReportStatus(str, Enum):
    PENDING = "pending"
    UNDER_REVIEW = "under_review"
    VERIFIED = "verified"
    REJECTED = "rejected"


def trim_optional_str(value: Any) -> Any:
    """Trim strings and convert empty/whitespace-only strings to None."""
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return value


def trim_required_str(value: Any) -> Any:
    """Trim required string fields without converting to None."""
    if isinstance(value, str):
        return value.strip()
    return value


class StrictRequestModel(BaseModel):
    """Base request model rejecting unknown fields with 422 VALIDATION_ERROR."""

    model_config = ConfigDict(extra="forbid")


class ErrorDetail(BaseModel):
    field: str
    message: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=50)
    total_items: int = Field(ge=0)
    total_pages: int = Field(ge=0)
