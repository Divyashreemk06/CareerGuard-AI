from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.api.deps import get_notification_service
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.notification import (
    NotificationCategory,
    NotificationListResponse,
    NotificationResponse,
    NotificationTestResponse,
    SecurityAlertEventRequest,
)
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationListResponse)
def list_notifications(
    limit: int = Query(default=20, ge=1, le=50),
    current_user: AuthenticatedUser = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> NotificationListResponse:
    """Return notification history, delivery status, and email/push readiness for current user."""
    return notification_service.list_notifications(current_user, limit=limit)


@router.post("/test", response_model=NotificationTestResponse)
def send_test_notification(
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> NotificationTestResponse:
    """Queue a preference-checked test email using the configured backend email provider."""
    return notification_service.send_test_notification(
        current_user,
        background_tasks=background_tasks,
    )


@router.post("/security-alert", response_model=NotificationResponse | None)
def trigger_security_alert(
    payload: SecurityAlertEventRequest,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> NotificationResponse | None:
    """Queue a deduplicated security alert notification (e.g., password update)."""
    window = payload.dedupe_id or datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    dedupe_key = f"security:{payload.event_type}:{current_user.id}:{window}"
    detail_line = f" ({payload.detail})" if payload.detail else ""
    notif, _ = notification_service.dispatch_event(
        current_user,
        category=NotificationCategory.SECURITY_ALERTS,
        dedupe_key=dedupe_key,
        title=f"Security Alert: {payload.event_type.replace('_', ' ').title()}",
        message=(
            f"A security event ({payload.event_type}) occurred on your CareerGuard AI account{detail_line}. "
            "If you did not initiate this change, reset your password immediately."
        ),
        background_tasks=background_tasks,
        metadata={"event_type": payload.event_type},
    )
    return notif


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notification_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> NotificationResponse:
    """Mark an owned notification record as read."""
    return notification_service.mark_read(current_user, notification_id)
