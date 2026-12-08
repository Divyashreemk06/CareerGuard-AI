from datetime import date, datetime
import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, EmailStr, Field, field_validator, model_validator

from app.schemas.common import StrictRequestModel, UserRole, trim_optional_str

OptionalTrimmedStr = Annotated[str | None, BeforeValidator(trim_optional_str)]

_PHONE_PATTERN = re.compile(r"^\+?[0-9\s\-()]{7,20}$")
_MIN_DOB = date(1940, 1, 1)
_MAX_LIST_ITEMS = 30
_MAX_LIST_ITEM_LENGTH = 60


def _validate_optional_phone(value: str | None) -> str | None:
    if value is None:
        return None
    if not _PHONE_PATTERN.match(value):
        raise ValueError("Enter a valid phone number (7 to 20 digits/separators).")
    digits = sum(1 for ch in value if ch.isdigit())
    if digits < 7 or digits > 15:
        raise ValueError("Phone number must contain between 7 and 15 digits.")
    return value


def _validate_optional_http_url(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) > 2048:
        raise ValueError("URL must be at most 2048 characters.")
    parsed = urlsplit(value)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Enter a valid http:// or https:// URL.")
    return value


def _normalize_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = value.split(",")
    elif isinstance(value, list):
        raw_items = value
    else:
        raise ValueError("Must be a list of strings.")

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, str):
            raise ValueError("All entries must be strings.")
        trimmed = item.strip()
        if not trimmed:
            continue
        if len(trimmed) > _MAX_LIST_ITEM_LENGTH:
            raise ValueError(
                f"Each entry must be at most {_MAX_LIST_ITEM_LENGTH} characters."
            )
        key = trimmed.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(trimmed)
    if len(cleaned) > _MAX_LIST_ITEMS:
        raise ValueError(f"You may list at most {_MAX_LIST_ITEMS} items.")
    return cleaned


NormalizedStrList = Annotated[list[str], BeforeValidator(_normalize_string_list)]


class ProfileResponse(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str | None = None
    phone_number: str | None = None
    date_of_birth: date | None = None

    college: str | None = None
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

    profile_completion: int = Field(default=0, ge=0, le=100)
    role: UserRole
    created_at: datetime
    updated_at: datetime | None = None


class ProfileUpdateRequest(StrictRequestModel):
    full_name: OptionalTrimmedStr = Field(default=None, max_length=100)
    phone_number: OptionalTrimmedStr = Field(default=None, max_length=20)
    date_of_birth: date | None = None

    college: OptionalTrimmedStr = Field(default=None, max_length=200)
    college_name: OptionalTrimmedStr = Field(default=None, max_length=200)
    degree: OptionalTrimmedStr = Field(default=None, max_length=120)
    department: OptionalTrimmedStr = Field(default=None, max_length=120)
    academic_year: OptionalTrimmedStr = Field(default=None, max_length=40)
    semester: OptionalTrimmedStr = Field(default=None, max_length=40)
    usn: OptionalTrimmedStr = Field(default=None, max_length=60)
    graduation_year: int | None = Field(default=None, ge=1980, le=2035)

    career_objective: OptionalTrimmedStr = Field(default=None, max_length=1000)
    career_interests: NormalizedStrList | None = None
    technical_skills: NormalizedStrList | None = None
    programming_languages: NormalizedStrList | None = None
    specialization: OptionalTrimmedStr = Field(default=None, max_length=150)
    linkedin_url: OptionalTrimmedStr = Field(default=None, max_length=2048)
    github_url: OptionalTrimmedStr = Field(default=None, max_length=2048)
    portfolio_url: OptionalTrimmedStr = Field(default=None, max_length=2048)

    @field_validator("phone_number")
    @classmethod
    def check_phone_number(cls, value: str | None) -> str | None:
        return _validate_optional_phone(value)

    @field_validator("date_of_birth")
    @classmethod
    def check_date_of_birth(cls, value: date | None) -> date | None:
        if value is None:
            return None
        today = date.today()
        if value < _MIN_DOB or value > today:
            raise ValueError("Enter a valid date of birth not in the future.")
        return value

    @field_validator("linkedin_url", "github_url", "portfolio_url")
    @classmethod
    def check_profile_urls(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value)

    @model_validator(mode="after")
    def sync_college_alias(self) -> "ProfileUpdateRequest":
        if (
            "college" in self.model_fields_set
            and "college_name" in self.model_fields_set
            and self.college != self.college_name
        ):
            raise ValueError("Provide either 'college' or 'college_name' consistently.")
        return self


class AccountDeleteRequest(StrictRequestModel):
    confirmation: Literal["DELETE"]
