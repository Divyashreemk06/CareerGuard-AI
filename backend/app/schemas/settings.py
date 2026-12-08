from enum import Enum

from pydantic import BaseModel

from app.schemas.common import StrictRequestModel


class ThemePreference(str, Enum):
    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class DefaultResumeFormat(str, Enum):
    PDF = "pdf"
    DOCX = "docx"


class DefaultResumeVisibility(str, Enum):
    PRIVATE = "private"
    RECRUITER_ONLY = "recruiter_only"


class DefaultRiskDisplay(str, Enum):
    DETAILED = "detailed"
    COMPACT = "compact"


class NotificationPreferencesSchema(BaseModel):
    email_notifications: bool = False
    security_alerts: bool = False
    resume_activity_notifications: bool = False
    job_analysis_notifications: bool = False
    product_updates: bool = False


class NotificationPreferencesUpdate(StrictRequestModel):
    email_notifications: bool | None = None
    security_alerts: bool | None = None
    resume_activity_notifications: bool | None = None
    job_analysis_notifications: bool | None = None
    product_updates: bool | None = None


class ResumePreferencesSchema(BaseModel):
    default_format: DefaultResumeFormat = DefaultResumeFormat.PDF
    default_visibility: DefaultResumeVisibility = DefaultResumeVisibility.PRIVATE
    include_redaction_reminders: bool = True
    highlight_missing_sections: bool = True


class ResumePreferencesUpdate(StrictRequestModel):
    default_format: DefaultResumeFormat | None = None
    default_visibility: DefaultResumeVisibility | None = None
    include_redaction_reminders: bool | None = None
    highlight_missing_sections: bool | None = None


class JobDetectionPreferencesSchema(BaseModel):
    default_risk_display: DefaultRiskDisplay = DefaultRiskDisplay.DETAILED
    auto_save_history: bool = True
    job_analysis_notifications: bool = False


class JobDetectionPreferencesUpdate(StrictRequestModel):
    default_risk_display: DefaultRiskDisplay | None = None
    auto_save_history: bool | None = None
    job_analysis_notifications: bool | None = None


class SettingsCapabilitiesSchema(BaseModel):
    notification_delivery_configured: bool = False
    email_provider: str | None = None
    push_delivery_configured: bool = False
    gemini_configured: bool = False
    resume_storage_configured: bool = False
    password_change_supported: bool = True
    account_deletion_supported: bool = True


class SettingsResponse(BaseModel):
    theme_preference: ThemePreference = ThemePreference.SYSTEM
    notification_preferences: NotificationPreferencesSchema
    resume_preferences: ResumePreferencesSchema
    job_detection_preferences: JobDetectionPreferencesSchema
    capabilities: SettingsCapabilitiesSchema


class SettingsUpdateRequest(StrictRequestModel):
    theme_preference: ThemePreference | None = None
    notification_preferences: NotificationPreferencesUpdate | None = None
    resume_preferences: ResumePreferencesUpdate | None = None
    job_detection_preferences: JobDetectionPreferencesUpdate | None = None
