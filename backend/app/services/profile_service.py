from collections.abc import Callable
from datetime import date, datetime
import logging
from typing import Any, TypeVar

from app.core.exceptions import AppError, InternalServerError, NotFoundError
from app.core.security import AuthenticatedUser
from app.db.repositories import ProfileRepository, ResumeRepository
from app.schemas.common import UserRole
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest

logger = logging.getLogger(__name__)
_T = TypeVar("_T")

_COMPLETION_FIELDS: tuple[str, ...] = (
    "full_name",
    "phone_number",
    "date_of_birth",
    "college",
    "degree",
    "department",
    "academic_year",
    "semester",
    "usn",
    "graduation_year",
    "career_objective",
    "career_interests",
    "technical_skills",
    "programming_languages",
    "specialization",
    "linkedin_url",
    "github_url",
)


def _is_filled(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) > 0
    return True


def compute_profile_completion(profile_row: dict[str, Any]) -> int:
    """Compute profile completion percentage across the 17 core profile fields."""
    completed = sum(1 for field in _COMPLETION_FIELDS if _is_filled(profile_row.get(field)))
    return round((completed / len(_COMPLETION_FIELDS)) * 100)


def _parse_date(value: Any) -> date | None:
    if value is None or isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str) and value.strip():
        return date.fromisoformat(value.strip()[:10])
    return None


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    return None


def _clean_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if isinstance(item, str) and item.strip()]


def _is_missing_column_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    code = str(getattr(exc, "code", "") or "").upper()
    return code in {"PGRST204", "42703"} or "could not find" in msg and "column" in msg


class ProfileService:
    """Business logic for viewing, updating, and deleting the authenticated user's profile."""

    def __init__(
        self,
        repo: ProfileRepository,
        resume_repo: ResumeRepository | None = None,
        resume_bucket: str = "user-resumes",
    ) -> None:
        self._repo = repo
        self._resume_repo = resume_repo
        self._resume_bucket = resume_bucket

    @staticmethod
    def _run_db(operation: Callable[[], _T], action_name: str, default_msg: str) -> _T:
        try:
            return operation()
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Database failure during %s: %s", action_name, type(exc).__name__)
            if _is_missing_column_error(exc):
                raise InternalServerError(
                    "Database schema update required: apply supabase/migrations/20261204000001_profile_and_settings.sql."
                ) from exc
            raise InternalServerError(default_msg) from exc

    @staticmethod
    def to_response(user: AuthenticatedUser, row: dict[str, Any] | None = None) -> ProfileResponse:
        merged: dict[str, Any] = dict(user.profile or {})
        if row:
            merged.update(row)
        merged.setdefault("full_name", user.full_name)
        merged.setdefault("college", user.college)
        merged.setdefault("role", user.role.value)
        merged.setdefault("created_at", user.created_at)

        college_value = merged.get("college")
        completion = compute_profile_completion(merged)

        return ProfileResponse(
            id=user.id,
            email=user.email,
            full_name=merged.get("full_name"),
            phone_number=merged.get("phone_number"),
            date_of_birth=_parse_date(merged.get("date_of_birth")),
            college=college_value,
            college_name=college_value,
            degree=merged.get("degree"),
            department=merged.get("department"),
            academic_year=merged.get("academic_year"),
            semester=merged.get("semester"),
            usn=merged.get("usn"),
            graduation_year=merged.get("graduation_year"),
            career_objective=merged.get("career_objective"),
            career_interests=_clean_str_list(merged.get("career_interests")),
            technical_skills=_clean_str_list(merged.get("technical_skills")),
            programming_languages=_clean_str_list(merged.get("programming_languages")),
            specialization=merged.get("specialization"),
            linkedin_url=merged.get("linkedin_url"),
            github_url=merged.get("github_url"),
            portfolio_url=merged.get("portfolio_url"),
            profile_completion=completion,
            role=UserRole(merged["role"]),
            created_at=_parse_datetime(merged["created_at"]) or user.created_at,
            updated_at=_parse_datetime(merged.get("updated_at")),
        )

    def update_profile(
        self,
        user: AuthenticatedUser,
        payload: ProfileUpdateRequest,
    ) -> ProfileResponse:
        updates: dict[str, Any] = {}
        fields_set = payload.model_fields_set

        simple_fields = (
            "full_name",
            "phone_number",
            "degree",
            "department",
            "academic_year",
            "semester",
            "usn",
            "graduation_year",
            "career_objective",
            "career_interests",
            "technical_skills",
            "programming_languages",
            "specialization",
            "linkedin_url",
            "github_url",
            "portfolio_url",
        )
        for field_name in simple_fields:
            if field_name in fields_set:
                updates[field_name] = getattr(payload, field_name)

        if "date_of_birth" in fields_set:
            updates["date_of_birth"] = (
                payload.date_of_birth.isoformat() if payload.date_of_birth is not None else None
            )

        if "college" in fields_set:
            updates["college"] = payload.college
        elif "college_name" in fields_set:
            updates["college"] = payload.college_name

        if not updates:
            return self.to_response(user)

        updated = self._run_db(
            lambda: self._repo.update_by_id(user.id, updates),
            "update_profile",
            "Failed to update user profile.",
        )
        if updated is None:
            raise NotFoundError("Profile not found.")

        return self.to_response(user, updated)

    def delete_account(self, user: AuthenticatedUser) -> None:
        if self._resume_repo is not None:
            try:
                existing_resume = self._resume_repo.get_by_user_id(user.id)
                if existing_resume and existing_resume.get("storage_path"):
                    self._resume_repo.delete_file(
                        self._resume_bucket,
                        str(existing_resume["storage_path"]),
                    )
            except Exception:
                logger.warning("Best-effort resume storage cleanup failed during account deletion.")

        self._run_db(
            lambda: self._repo.delete_auth_user(user.id),
            "delete_account",
            "Failed to delete user account.",
        )
