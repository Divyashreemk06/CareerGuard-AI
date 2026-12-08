from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import StrictRequestModel


class NotificationCategory(str, Enum):
    EMAIL_NOTIFICATIONS = "email_notifications"
    SECURITY_ALERTS = "security_alerts"
    RESUME_ACTIVITY = "resume_activity_notifications"
    JOB_ANALYSIS = "job_analysis_notifications"


class DeliveryStatus(str, Enum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class NotificationResponse(BaseModel):
    id: UUID
    category: NotificationCategory
    channel: str = "email"
    dedupe_key: str
    title: str
    message: str
    delivery_status: DeliveryStatus
    provider: str | None = None
    provider_message_id: str | None = None
    error_message: str | None = None
    is_read: bool = False
    created_at: datetime
    sent_at: datetime | None = None


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse] = Field(default_factory=list)
    total: int = 0
    unread_count: int = 0
    schema_ready: bool = True
    delivery_configured: bool = False
    email_provider: str | None = None
    push_delivery_configured: bool = False
    note: str | None = None


class SecurityAlertEventRequest(StrictRequestModel):
    event_type: str = Field(default="password_changed", min_length=3, max_length=64)
    dedupe_id: str | None = Field(default=None, max_length=120)
    detail: str | None = Field(default=None, max_length=300)


class NotificationTestResponse(BaseModel):
    notification: NotificationResponse | None = None
    delivery_configured: bool = False
    email_provider: str | None = None
    dispatched: bool = False
    deduplicated: bool = False
    status_message: str
