from datetime import datetime, timezone
from email.message import EmailMessage
import logging
import smtplib
from typing import Any
from uuid import UUID

from fastapi import BackgroundTasks
import httpx

from app.core.config import Settings
from app.core.exceptions import InternalServerError, NotFoundError
from app.core.security import AuthenticatedUser
from app.db.repositories import NotificationRepository
from app.schemas.notification import (
    DeliveryStatus,
    NotificationCategory,
    NotificationListResponse,
    NotificationResponse,
    NotificationTestResponse,
)
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)


def _is_missing_notifications_table_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    code = str(getattr(exc, "code", "") or "").upper()
    return code in {"PGRST205", "42501"} or (
        "notifications" in msg and ("schema cache" in msg or "does not exist" in msg or "permission denied" in msg)
    )


def _is_duplicate_dedupe_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    code = str(getattr(exc, "code", "") or "").upper()
    return code == "23505" or "duplicate key" in msg or "uq_notifications_user_dedupe" in msg


class NotificationService:
    """Preference-aware, deduplicated notification queue and email dispatch service."""

    def __init__(self, repo: NotificationRepository, settings: Settings) -> None:
        self._repo = repo
        self._settings = settings

    @staticmethod
    def _to_response(row: dict[str, Any]) -> NotificationResponse:
        return NotificationResponse(
            id=UUID(str(row["id"])),
            category=NotificationCategory(str(row["category"])),
            channel=str(row.get("channel") or "email"),
            dedupe_key=str(row["dedupe_key"]),
            title=str(row["title"]),
            message=str(row["message"]),
            delivery_status=DeliveryStatus(str(row["delivery_status"])),
            provider=row.get("provider"),
            provider_message_id=row.get("provider_message_id"),
            error_message=row.get("error_message"),
            is_read=bool(row.get("is_read", False)),
            created_at=row["created_at"],
            sent_at=row.get("sent_at"),
        )

    def _category_enabled(
        self,
        user: AuthenticatedUser,
        category: NotificationCategory,
    ) -> tuple[bool, bool]:
        """Return (category_enabled, email_master_enabled) from user's Supabase preferences."""
        prefs = SettingsService(repo=None, settings=self._settings).to_response(user)
        notif = prefs.notification_preferences
        email_master = bool(notif.email_notifications)
        if category == NotificationCategory.EMAIL_NOTIFICATIONS:
            return email_master, email_master
        if category == NotificationCategory.SECURITY_ALERTS:
            return bool(notif.security_alerts), email_master
        if category == NotificationCategory.RESUME_ACTIVITY:
            return bool(notif.resume_activity_notifications), email_master
        if category == NotificationCategory.JOB_ANALYSIS:
            return bool(notif.job_analysis_notifications or prefs.job_detection_preferences.job_analysis_notifications), email_master
        return False, email_master

    def _send_via_resend(
        self, recipient_email: str, subject: str, text_body: str
    ) -> tuple[bool, str | None, str | None]:
        from_email = self._settings.notification_from_email.strip()
        from_name = self._settings.notification_from_name.strip() or "CareerGuard AI"
        from_header = f"{from_name} <{from_email}>" if from_email else from_email
        try:
            with httpx.Client(timeout=self._settings.notification_timeout_seconds) as client:
                resp = client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {self._settings.resend_api_key.strip()}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": from_header,
                        "to": [recipient_email],
                        "subject": subject,
                        "text": text_body,
                    },
                )
            if 200 <= resp.status_code < 300:
                data = resp.json() if resp.content else {}
                msg_id = str(data.get("id") or "") if isinstance(data, dict) else ""
                if msg_id:
                    return True, msg_id, None
                return False, None, "Email provider returned 2xx without confirmation message ID."
            return False, None, f"Email provider rejected request (HTTP {resp.status_code})."
        except Exception as exc:
            logger.warning("Resend email dispatch failed: %s", type(exc).__name__)
            return False, None, f"Email transport error ({type(exc).__name__})."

    def _send_via_smtp(
        self, recipient_email: str, subject: str, text_body: str
    ) -> tuple[bool, str | None, str | None]:
        from_email = self._settings.notification_from_email.strip()
        from_name = self._settings.notification_from_name.strip() or "CareerGuard AI"
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_email}>"
        msg["To"] = recipient_email
        msg.set_content(text_body)

        host = self._settings.smtp_host.strip()
        port = self._settings.smtp_port
        timeout = self._settings.notification_timeout_seconds
        try:
            if self._settings.smtp_use_ssl:
                server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout)
            else:
                server = smtplib.SMTP(host, port, timeout=timeout)
            with server:
                if self._settings.smtp_use_tls and not self._settings.smtp_use_ssl:
                    server.starttls()
                if self._settings.smtp_username.strip():
                    server.login(self._settings.smtp_username.strip(), self._settings.smtp_password)
                refused = server.send_message(msg)
            if refused:
                return False, None, "Recipient address was refused by SMTP server."
            msg_id = str(msg.get("Message-ID") or "smtp-accepted")
            return True, msg_id, None
        except Exception as exc:
            logger.warning("SMTP email dispatch failed: %s", type(exc).__name__)
            return False, None, f"SMTP transport error ({type(exc).__name__})."

    def deliver_queued_email(
        self,
        notification_id: UUID,
        user_id: UUID,
        recipient_email: str,
        subject: str,
        text_body: str,
    ) -> DeliveryStatus:
        """Execute provider email delivery and record verified status in Supabase."""
        provider = self._settings.email_provider_name
        if provider == "resend":
            ok, msg_id, err = self._send_via_resend(recipient_email, subject, text_body)
        elif provider == "smtp":
            ok, msg_id, err = self._send_via_smtp(recipient_email, subject, text_body)
        else:
            ok, msg_id, err = False, None, "Email delivery provider is not configured."

        now_iso = datetime.now(timezone.utc).isoformat()
        updates = (
            {
                "delivery_status": DeliveryStatus.SENT.value,
                "provider": provider,
                "provider_message_id": msg_id,
                "error_message": None,
                "sent_at": now_iso,
            }
            if ok
            else {
                "delivery_status": DeliveryStatus.FAILED.value,
                "provider": provider,
                "error_message": err or "Delivery failed without provider confirmation.",
            }
        )
        try:
            self._repo.update_for_user(notification_id, user_id, updates)
        except Exception as exc:
            logger.warning("Failed to update notification delivery status: %s", type(exc).__name__)
        return DeliveryStatus.SENT if ok else DeliveryStatus.FAILED

    def dispatch_event(
        self,
        user: AuthenticatedUser,
        *,
        category: NotificationCategory,
        dedupe_key: str,
        title: str,
        message: str,
        background_tasks: BackgroundTasks | None = None,
        metadata: dict[str, Any] | None = None,
        force_record_when_disabled: bool = False,
    ) -> tuple[NotificationResponse | None, bool]:
        """Record notification if category enabled, deduplicate, and queue email in background.

        Returns (notification_response_or_none, deduplicated).
        Never raises to break primary business flows unless explicit test endpoint handles it.
        """
        cat_enabled, email_master = self._category_enabled(user, category)
        if not cat_enabled and not force_record_when_disabled:
            return None, False

        try:
            existing = self._repo.get_by_dedupe_key(user.id, dedupe_key)
        except Exception as exc:
            if _is_missing_notifications_table_error(exc):
                return None, False
            logger.warning("Notification dedupe check failed: %s", type(exc).__name__)
            return None, False

        if existing is not None:
            return self._to_response(existing), True

        provider = self._settings.email_provider_name
        should_send_email = bool(cat_enabled and email_master and provider and user.email)
        if not cat_enabled:
            initial_status = DeliveryStatus.SKIPPED.value
            skip_reason = f"'{category.value}' is disabled in your notification preferences."
            channel = "in_app"
        elif not email_master:
            initial_status = DeliveryStatus.SKIPPED.value
            skip_reason = "Master 'email_notifications' toggle is disabled; saved in notification history only."
            channel = "in_app"
        elif not provider:
            initial_status = DeliveryStatus.SKIPPED.value
            skip_reason = "Email delivery provider credentials are not configured on this backend."
            channel = "in_app"
        elif not user.email:
            initial_status = DeliveryStatus.SKIPPED.value
            skip_reason = "No verified email address is attached to this account."
            channel = "in_app"
        else:
            initial_status = DeliveryStatus.QUEUED.value
            skip_reason = None
            channel = "email"

        record = {
            "user_id": str(user.id),
            "category": category.value,
            "channel": channel,
            "dedupe_key": dedupe_key[:180],
            "title": title[:200],
            "message": message,
            "delivery_status": initial_status,
            "provider": provider if should_send_email else None,
            "error_message": skip_reason,
            "metadata": metadata or {},
        }

        try:
            created = self._repo.create(record)
        except Exception as exc:
            if _is_duplicate_dedupe_error(exc):
                dup = self._repo.get_by_dedupe_key(user.id, dedupe_key)
                return (self._to_response(dup) if dup else None), True
            if _is_missing_notifications_table_error(exc):
                return None, False
            logger.warning("Notification record insert failed: %s", type(exc).__name__)
            return None, False

        notif_resp = self._to_response(created)
        if should_send_email and user.email:
            if background_tasks is not None:
                background_tasks.add_task(
                    self.deliver_queued_email,
                    notif_resp.id,
                    user.id,
                    user.email,
                    title,
                    message,
                )
            else:
                final_status = self.deliver_queued_email(
                    notif_resp.id, user.id, user.email, title, message
                )
                refreshed = self._repo.get_by_dedupe_key(user.id, dedupe_key)
                if refreshed:
                    notif_resp = self._to_response(refreshed)
                else:
                    notif_resp = notif_resp.model_copy(update={"delivery_status": final_status})
        return notif_resp, False

    def send_test_notification(
        self,
        user: AuthenticatedUser,
        background_tasks: BackgroundTasks | None = None,
    ) -> NotificationTestResponse:
        provider = self._settings.email_provider_name
        configured = self._settings.is_notification_delivery_configured
        _, email_master = self._category_enabled(user, NotificationCategory.EMAIL_NOTIFICATIONS)

        if not configured:
            return NotificationTestResponse(
                notification=None,
                delivery_configured=False,
                email_provider=None,
                dispatched=False,
                deduplicated=False,
                status_message=(
                    "Email delivery is not configured on the backend. Supply NOTIFICATION_FROM_EMAIL "
                    "plus RESEND_API_KEY or SMTP_* settings to enable real email dispatch."
                ),
            )

        if not email_master:
            return NotificationTestResponse(
                notification=None,
                delivery_configured=True,
                email_provider=provider,
                dispatched=False,
                deduplicated=False,
                status_message="Enable 'Email Notifications' in your preferences before sending a test email.",
            )

        window_key = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
        dedupe_key = f"test_email:{user.id}:{window_key}"
        notif, deduplicated = self.dispatch_event(
            user,
            category=NotificationCategory.EMAIL_NOTIFICATIONS,
            dedupe_key=dedupe_key,
            title="CareerGuard AI Test Notification",
            message=(
                "This test confirms your CareerGuard AI backend email notification pipeline is "
                "configured and authorized for your account."
            ),
            background_tasks=background_tasks,
            metadata={"type": "test_email"},
        )
        if notif is None:
            raise InternalServerError(
                "Database schema update required: apply supabase/migrations/20261208000002_notifications.sql."
            )

        if deduplicated:
            return NotificationTestResponse(
                notification=notif,
                delivery_configured=True,
                email_provider=provider,
                dispatched=notif.delivery_status in {DeliveryStatus.QUEUED, DeliveryStatus.SENT},
                deduplicated=True,
                status_message="A test notification was already queued or sent within the current minute (deduplicated).",
            )

        return NotificationTestResponse(
            notification=notif,
            delivery_configured=True,
            email_provider=provider,
            dispatched=notif.delivery_status in {DeliveryStatus.QUEUED, DeliveryStatus.SENT},
            deduplicated=False,
            status_message=(
                "Test email queued for background delivery; refresh history for confirmed provider status."
                if notif.delivery_status == DeliveryStatus.QUEUED
                else f"Test email status: {notif.delivery_status.value}."
            ),
        )

    def list_notifications(self, user: AuthenticatedUser, limit: int = 20) -> NotificationListResponse:
        provider = self._settings.email_provider_name
        configured = self._settings.is_notification_delivery_configured
        try:
            rows, total, unread = self._repo.list_for_user(user.id, limit=limit)
            return NotificationListResponse(
                items=[self._to_response(r) for r in rows],
                total=total,
                unread_count=unread,
                schema_ready=True,
                delivery_configured=configured,
                email_provider=provider,
                push_delivery_configured=False,
            )
        except Exception as exc:
            if _is_missing_notifications_table_error(exc):
                return NotificationListResponse(
                    items=[],
                    total=0,
                    unread_count=0,
                    schema_ready=False,
                    delivery_configured=configured,
                    email_provider=provider,
                    push_delivery_configured=False,
                    note="Apply supabase/migrations/20261208000002_notifications.sql to store and view notification history.",
                )
            logger.exception("Failed listing notifications: %s", type(exc).__name__)
            raise InternalServerError("Failed to load notification history.") from exc

    def mark_read(self, user: AuthenticatedUser, notification_id: UUID) -> NotificationResponse:
        try:
            updated = self._repo.update_for_user(notification_id, user.id, {"is_read": True})
        except Exception as exc:
            if _is_missing_notifications_table_error(exc):
                raise InternalServerError(
                    "Database schema update required: apply supabase/migrations/20261208000002_notifications.sql."
                ) from exc
            raise InternalServerError("Failed to update notification.") from exc
        if updated is None:
            raise NotFoundError("Notification not found.")
        return self._to_response(updated)
