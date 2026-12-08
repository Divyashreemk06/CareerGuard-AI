from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import StrictRequestModel


class ResumeFileType(str, Enum):
    PDF = "pdf"
    DOCX = "docx"


class ExtractionStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    SCANNED_OR_EMPTY = "scanned_or_empty"
    FAILED = "failed"


class ParsedPersonalInfo(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone_number: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None


class ParsedEducationEntry(BaseModel):
    institution_name: str | None = None
    degree: str | None = None
    specialization: str | None = None
    graduation_year: int | None = None
    cgpa_or_percentage: str | None = None


class ParsedSkillsInfo(BaseModel):
    programming_languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    databases: list[str] = Field(default_factory=list)
    development_tools: list[str] = Field(default_factory=list)
    cloud_platforms: list[str] = Field(default_factory=list)
    other_skills: list[str] = Field(default_factory=list)


class ParsedExperienceEntry(BaseModel):
    company_name: str | None = None
    job_title: str | None = None
    duration: str | None = None
    responsibilities: list[str] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list)


class ParsedProjectEntry(BaseModel):
    project_name: str | None = None
    description: str | None = None
    technologies_used: list[str] = Field(default_factory=list)
    project_url: str | None = None


class ParsedCertificationEntry(BaseModel):
    certification_name: str | None = None
    issuing_organization: str | None = None
    completion_date: str | None = None


class ParsedProfileAutofill(BaseModel):
    """Extracted fields mapped directly to CareerGuard AI `ProfileUpdateRequest` fields."""

    full_name: str | None = None
    phone_number: str | None = None
    college_name: str | None = None
    degree: str | None = None
    department: str | None = None
    academic_year: str | None = None
    semester: str | None = None
    usn: str | None = None
    graduation_year: int | None = None
    career_objective: str | None = None
    career_interests: list[str] = Field(default_factory=list)
    technical_skills: list[str] = Field(default_factory=list)
    programming_languages: list[str] = Field(default_factory=list)
    specialization: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None


class ParsedResumeSchema(BaseModel):
    personal_info: ParsedPersonalInfo = Field(default_factory=ParsedPersonalInfo)
    education: list[ParsedEducationEntry] = Field(default_factory=list)
    skills: ParsedSkillsInfo = Field(default_factory=ParsedSkillsInfo)
    work_experience: list[ParsedExperienceEntry] = Field(default_factory=list)
    projects: list[ParsedProjectEntry] = Field(default_factory=list)
    certifications: list[ParsedCertificationEntry] = Field(default_factory=list)
    career_objective: str | None = None
    unidentified_fields: list[str] = Field(default_factory=list)
    profile_autofill: ParsedProfileAutofill = Field(default_factory=ParsedProfileAutofill)
    requires_ocr: bool = False
    parsing_notes: list[str] = Field(default_factory=list)


class ResumeResponse(BaseModel):
    id: UUID
    file_name: str
    file_type: ResumeFileType
    file_size: int = Field(gt=0)
    size_bytes: int = Field(gt=0)
    extraction_status: ExtractionStatus = ExtractionStatus.PENDING
    extraction_note: str | None = None
    extracted_char_count: int = Field(default=0, ge=0)
    parsed_data: ParsedResumeSchema | None = None
    storage_access: str = "private_authenticated_only"
    redaction_warnings: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    uploaded_at: datetime


def _normalize_skill_list(values: list[str], limit: int) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        text = " ".join(str(raw).split()).strip()
        if not text:
            continue
        if len(text) > 80:
            raise ValueError("Each skill entry must be at most 80 characters.")
        key = text.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
    if len(cleaned) > limit:
        raise ValueError(f"At most {limit} entries are allowed per skill category.")
    return cleaned


class ResumeSkillsExtractRequest(StrictRequestModel):
    use_gemini: bool = False


class ResumeSkillsUpdateRequest(StrictRequestModel):
    technical_skills: list[str] = Field(default_factory=list)
    programming_languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    competencies: list[str] = Field(default_factory=list)

    @field_validator("technical_skills")
    @classmethod
    def validate_technical_skills(cls, value: list[str]) -> list[str]:
        return _normalize_skill_list(value, 60)

    @field_validator("programming_languages", "frameworks", "tools", "competencies")
    @classmethod
    def validate_category_skills(cls, value: list[str]) -> list[str]:
        return _normalize_skill_list(value, 40)


class ResumeSkillsResponse(BaseModel):
    resume_id: UUID
    file_name: str
    file_type: ResumeFileType
    extraction_status: ExtractionStatus
    extraction_method: str = "deterministic"
    gemini_configured: bool = False
    gemini_enhanced: bool = False
    user_corrected: bool = False
    persisted: bool = True
    technical_skills: list[str] = Field(default_factory=list)
    programming_languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    competencies: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None
    notes: list[str] = Field(default_factory=list)
