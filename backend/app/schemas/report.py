from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

from app.schemas.common import (
    ReportReason,
    ReportStatus,
    StrictRequestModel,
    trim_optional_str,
    trim_required_str,
)

OptionalTrimmedStr = Annotated[str | None, BeforeValidator(trim_optional_str)]
RequiredTrimmedStr = Annotated[str, BeforeValidator(trim_required_str)]


def _normalize_optional_http_url(value: Any) -> Any:
    cleaned = trim_optional_str(value)
    if cleaned is not None and isinstance(cleaned, str) and len(cleaned) > 2048:
        raise ValueError("URL must be at most 2048 characters.")
    return cleaned


OptionalHttpUrl = Annotated[HttpUrl | None, BeforeValidator(_normalize_optional_http_url)]


class ReportCreateRequest(StrictRequestModel):
    analysis_id: UUID | None = None
    company_name: OptionalTrimmedStr = Field(default=None, max_length=200)
    posting_url: OptionalHttpUrl = None
    reason: ReportReason
    description: RequiredTrimmedStr = Field(min_length=10, max_length=2000)

    @field_validator("posting_url")
    @classmethod
    def check_url_length(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is not None and len(str(value)) > 2048:
            raise ValueError("URL must be at most 2048 characters.")
        return value

    @model_validator(mode="after")
    def require_target_identifier(self) -> "ReportCreateRequest":
        if not (self.analysis_id or self.company_name or self.posting_url):
            raise ValueError(
                "At least one of analysis_id, company_name, or posting_url must be provided."
            )
        return self


class ReportResponse(BaseModel):
    id: UUID
    analysis_id: UUID | None = None
    company_name: str | None = None
    posting_url: str | None = None
    reason: ReportReason
    description: str
    status: ReportStatus
    admin_notes: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ReporterSummary(BaseModel):
    id: UUID
    full_name: str | None = None


class AdminReportResponse(ReportResponse):
    reporter: ReporterSummary
    reviewed_by: UUID | None = None


class AdminReportUpdateRequest(StrictRequestModel):
    status: ReportStatus | None = None
    admin_notes: OptionalTrimmedStr = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "AdminReportUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one of status or admin_notes must be provided.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status cannot be null when provided.")
        return self
