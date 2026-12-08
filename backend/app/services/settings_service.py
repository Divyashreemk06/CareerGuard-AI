from collections.abc import Callable
import logging
from typing import Any, TypeVar

from app.core.config import Settings
from app.core.exceptions import AppError, InternalServerError, NotFoundError
from app.core.security import AuthenticatedUser
from app.db.repositories import ProfileRepository
from app.schemas.settings import (
    JobDetectionPreferencesSchema,
    NotificationPreferencesSchema,
    ResumePreferencesSchema,
    SettingsCapabilitiesSchema,
    SettingsResponse,
    SettingsUpdateRequest,
    ThemePreference,
)
from app.services.profile_service import _is_missing_column_error

logger = logging.getLogger(__name__)
_T = TypeVar("_T")


def _safe_theme(raw_value: Any) -> ThemePreference:
    if isinstance(raw_value, str):
        try:
            return ThemePreference(raw_value.strip().lower())
        except ValueError:
            return ThemePreference.SYSTEM
    return ThemePreference.SYSTEM


def _merge_schema(schema_cls: type[Any], raw_value: Any) -> Any:
    if not isinstance(raw_value, dict):
        return schema_cls()
    defaults = schema_cls().model_dump()
    filtered = {k: v for k, v in raw_value.items() if k in defaults and v is not None}
    defaults.update(filtered)
    try:
        return schema_cls(**defaults)
    except Exception:
        return schema_cls()


class SettingsService:
    """Manage persistent user preferences stored on `public.profiles`."""

    def __init__(self, repo: ProfileRepository, settings: Settings | None = None) -> None:
        self._repo = repo
        self._settings = settings

    @staticmethod
    def _run_db(operation: Callable[[], _T], action_name: str) -> _T:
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
            raise InternalServerError("Failed to update user settings.") from exc

    def to_response(
        self, user: AuthenticatedUser, row: dict[str, Any] | None = None
    ) -> SettingsResponse:
        source = dict(user.profile or {})
        if row:
            source.update(row)

        notifications = _merge_schema(
            NotificationPreferencesSchema, source.get("notification_preferences")
        )
        resume_prefs = _merge_schema(ResumePreferencesSchema, source.get("resume_preferences"))
        job_prefs = _merge_schema(
            JobDetectionPreferencesSchema, source.get("job_detection_preferences")
        )

        app_settings = getattr(self, "_settings", None)
        return SettingsResponse(
            theme_preference=_safe_theme(source.get("theme_preference")),
            notification_preferences=notifications,
            resume_preferences=resume_prefs,
            job_detection_preferences=job_prefs,
            capabilities=SettingsCapabilitiesSchema(
                notification_delivery_configured=bool(
                    app_settings and app_settings.is_notification_delivery_configured
                ),
                email_provider=app_settings.email_provider_name if app_settings else None,
                push_delivery_configured=False,
                gemini_configured=bool(app_settings and app_settings.is_gemini_configured),
                resume_storage_configured=True,
                password_change_supported=True,
                account_deletion_supported=True,
            ),
        )

    def get_settings(self, user: AuthenticatedUser) -> SettingsResponse:
        return self.to_response(user)

    def update_settings(
        self,
        user: AuthenticatedUser,
        payload: SettingsUpdateRequest,
    ) -> SettingsResponse:
        current = self.to_response(user)
        updates: dict[str, Any] = {}

        if payload.theme_preference is not None:
            updates["theme_preference"] = payload.theme_preference.value

        notif_dict = current.notification_preferences.model_dump()
        job_dict = current.job_detection_preferences.model_dump()
        notif_changed = False
        job_changed = False

        if payload.notification_preferences is not None:
            notif_patch = payload.notification_preferences.model_dump(exclude_unset=True)
            if notif_patch:
                notif_dict.update(notif_patch)
                notif_changed = True
                if "job_analysis_notifications" in notif_patch and (
                    payload.job_detection_preferences is None
                    or "job_analysis_notifications"
                    not in payload.job_detection_preferences.model_fields_set
                ):
                    job_dict["job_analysis_notifications"] = notif_patch[
                        "job_analysis_notifications"
                    ]
                    job_changed = True

        if payload.resume_preferences is not None:
            resume_patch = payload.resume_preferences.model_dump(exclude_unset=True, mode="json")
            if resume_patch:
                resume_dict = current.resume_preferences.model_dump(mode="json")
                resume_dict.update(resume_patch)
                updates["resume_preferences"] = resume_dict

        if payload.job_detection_preferences is not None:
            job_patch = payload.job_detection_preferences.model_dump(exclude_unset=True, mode="json")
            if job_patch:
                job_dict.update(job_patch)
                job_changed = True
                if "job_analysis_notifications" in job_patch and (
                    payload.notification_preferences is None
                    or "job_analysis_notifications"
                    not in payload.notification_preferences.model_fields_set
                ):
                    notif_dict["job_analysis_notifications"] = job_patch[
                        "job_analysis_notifications"
                    ]
                    notif_changed = True

        if notif_changed:
            updates["notification_preferences"] = notif_dict
        if job_changed:
            updates["job_detection_preferences"] = job_dict

        if not updates:
            return current

        updated = self._run_db(
            lambda: self._repo.update_by_id(user.id, updates),
            "update_settings",
        )
        if updated is None:
            raise NotFoundError("Profile not found.")

        return self.to_response(user, updated)
