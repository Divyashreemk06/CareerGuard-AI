from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    EmailStr,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

from app.schemas.common import (
    ExplanationStatus,
    MlLabel,
    PostingType,
    RedFlagCode,
    RiskLevel,
    Severity,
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


class RedFlagSchema(BaseModel):
    code: RedFlagCode
    severity: Severity
    message: str
    evidence: str | None = Field(default=None, max_length=300)


class ExplanationSchema(BaseModel):
    status: ExplanationStatus
    summary: str | None = None
    recommendations: list[str] = Field(default_factory=list)


class FeedbackSchema(BaseModel):
    is_correct: bool
    comment: str | None = None
    updated_at: datetime


class FeedbackUpsertRequest(StrictRequestModel):
    is_correct: bool
    comment: OptionalTrimmedStr = Field(default=None, max_length=1000)


class MlResultSchema(BaseModel):
    label: MlLabel
    fake_probability: float = Field(
        ge=0.0,
        le=1.0,
        description="Backward-compatible alias of ml_risk_score (uncalibrated SVM margin score).",
    )
    ml_risk_score: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Uncalibrated score [0.0, 1.0] derived from LinearSVC decision_function().",
    )
    is_calibrated_probability: bool = False
    model_version: str

    @model_validator(mode="after")
    def _sync_risk_score(self) -> "MlResultSchema":
        if self.ml_risk_score is None:
            self.ml_risk_score = self.fake_probability
        return self


class AnalysisCreateRequest(StrictRequestModel):
    posting_type: PostingType
    job_title: RequiredTrimmedStr = Field(min_length=3, max_length=200)
    company_name: OptionalTrimmedStr = Field(default=None, max_length=200)
    location: OptionalTrimmedStr = Field(default=None, max_length=200)
    salary_text: OptionalTrimmedStr = Field(default=None, max_length=100)
    contact_email: Annotated[EmailStr | None, BeforeValidator(trim_optional_str)] = Field(
        default=None, max_length=254
    )
    contact_phone: OptionalTrimmedStr = Field(default=None, max_length=30)
    posting_url: OptionalHttpUrl = None
    description: RequiredTrimmedStr = Field(min_length=30, max_length=10000)
    extracted_text: OptionalTrimmedStr = Field(default=None, max_length=10000)
    company_profile: OptionalTrimmedStr = Field(default=None, max_length=5000)
    requirements: OptionalTrimmedStr = Field(default=None, max_length=5000)
    benefits: OptionalTrimmedStr = Field(default=None, max_length=5000)
    department: OptionalTrimmedStr = Field(default=None, max_length=200)
    industry: OptionalTrimmedStr = Field(default=None, max_length=200)
    function: OptionalTrimmedStr = Field(default=None, max_length=200)
    employment_type: OptionalTrimmedStr = Field(default=None, max_length=100)
    required_education: OptionalTrimmedStr = Field(default=None, max_length=200)
    required_experience: OptionalTrimmedStr = Field(default=None, max_length=200)
    save_to_history: bool = True

    @model_validator(mode="before")
    @classmethod
    def populate_description_from_extracted_text(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        desc = data.get("description")
        extracted = data.get("extracted_text")
        has_manual_desc = isinstance(desc, str) and bool(desc.strip())
        if not has_manual_desc and isinstance(extracted, str) and extracted.strip():
            merged = dict(data)
            merged["description"] = extracted
            return merged
        return data

    @field_validator("posting_url")
    @classmethod
    def check_url_length(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is not None and len(str(value)) > 2048:
            raise ValueError("URL must be at most 2048 characters.")
        return value


class AnalysisResponse(BaseModel):
    id: UUID
    posting_type: PostingType
    job_title: str
    company_name: str | None = None
    location: str | None = None
    salary_text: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    posting_url: str | None = None
    description: str
    ml_result: MlResultSchema
    risk_level: RiskLevel
    red_flags: list[RedFlagSchema]
    explanation: ExplanationSchema
    feedback: FeedbackSchema | None = None
    saved_to_history: bool = True
    created_at: datetime


class ExtractedPostingFieldsSchema(BaseModel):
    posting_type: PostingType | None = None
    job_title: str | None = Field(default=None, max_length=200)
    company_name: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    salary_text: str | None = Field(default=None, max_length=100)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=30)
    posting_url: str | None = Field(default=None, max_length=2048)


class PostingDocumentExtractResponse(BaseModel):
    file_name: str
    file_type: str
    extraction_status: str
    extraction_note: str | None = None
    extracted_text: str | None = None
    extracted_fields: ExtractedPostingFieldsSchema | None = None


class AnalysisSummaryResponse(BaseModel):
    id: UUID
    posting_type: PostingType
    job_title: str
    company_name: str | None = None
    ml_label: MlLabel
    fake_probability: float = Field(
        ge=0.0,
        le=1.0,
        description="Backward-compatible alias of ml_risk_score (uncalibrated SVM margin score).",
    )
    ml_risk_score: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Uncalibrated score [0.0, 1.0] derived from LinearSVC decision_function().",
    )
    is_calibrated_probability: bool = False
    risk_level: RiskLevel
    red_flag_count: int = Field(ge=0)
    has_feedback: bool
    created_at: datetime

    @model_validator(mode="after")
    def _sync_risk_score(self) -> "AnalysisSummaryResponse":
        if self.ml_risk_score is None:
            self.ml_risk_score = self.fake_probability
        return self


class ExplanationRetryResponse(BaseModel):
    explanation: ExplanationSchema
