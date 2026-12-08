from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_notification_service, get_settings_service
from app.core.config import Settings
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.common import UserRole
from app.schemas.notification import DeliveryStatus, NotificationCategory
from app.services.notification_service import NotificationService
from app.services.settings_service import SettingsService


class _InMemoryNotificationRepo:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def get_by_dedupe_key(self, user_id: UUID, dedupe_key: str) -> dict[str, Any] | None:
        for row in self.rows:
            if row["user_id"] == str(user_id) and row["dedupe_key"] == dedupe_key:
                return dict(row)
        return None

    def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        row = {
            "id": str(uuid4()),
            "is_read": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "sent_at": None,
            "provider_message_id": None,
            **payload,
        }
        self.rows.append(row)
        return dict(row)

    def update_for_user(
        self, notification_id: UUID, user_id: UUID, fields: dict[str, Any]
    ) -> dict[str, Any] | None:
        for row in self.rows:
            if row["id"] == str(notification_id) and row["user_id"] == str(user_id):
                row.update(fields)
                return dict(row)
        return None

    def list_for_user(self, user_id: UUID, limit: int = 20) -> tuple[list[dict[str, Any]], int, int]:
        owned = [dict(r) for r in self.rows if r["user_id"] == str(user_id)]
        owned.reverse()
        unread = sum(1 for r in owned if not r.get("is_read"))
        return owned[:limit], len(owned), unread


def _auth_user(
    user_id: UUID,
    *,
    email: str = "student@example.com",
    notif_prefs: dict[str, bool] | None = None,
) -> AuthenticatedUser:
    return AuthenticatedUser(
        id=user_id,
        email=email,
        role=UserRole.USER,
        full_name="Test Student",
        college="Test Institute",
        created_at=datetime.now(timezone.utc),
        profile={
            "id": str(user_id),
            "notification_preferences": notif_prefs
            or {
                "email_notifications": True,
                "security_alerts": True,
                "resume_activity_notifications": True,
                "job_analysis_notifications": True,
                "product_updates": False,
            },
        },
    )


def _settings(tmp_path: Path, *, resend_key: str = "", from_email: str = "") -> Settings:
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-placeholder",
        supabase_jwt_secret="test-jwt-secret-key-with-at-least-32-chars",
        model_path=str(tmp_path / "missing.pkl"),
        model_threshold_path=str(tmp_path / "missing-thr.pkl"),
        resend_api_key=resend_key,
        notification_from_email=from_email,
    )


def test_notification_endpoints_require_auth_and_reflect_unconfigured_honestly(
    tmp_path: Path,
) -> None:
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app) as unauth:
        assert unauth.get("/api/v1/notifications").status_code == 401
        assert unauth.post("/api/v1/notifications/test").status_code == 401
        assert unauth.post("/api/v1/notifications/security-alert", json={"event_type": "password_changed"}).status_code == 401
        assert unauth.patch(f"/api/v1/notifications/{uuid4()}/read").status_code == 401

    user_id = uuid4()
    repo = _InMemoryNotificationRepo()
    svc = NotificationService(repo, cfg)
    app.dependency_overrides[get_notification_service] = lambda: svc
    app.dependency_overrides[get_settings_service] = lambda: SettingsService(repo=None, settings=cfg)
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        settings_resp = client.get("/api/v1/settings")
        assert settings_resp.status_code == 200
        caps = settings_resp.json()["capabilities"]
        assert caps["notification_delivery_configured"] is False
        assert caps["push_delivery_configured"] is False

        test_resp = client.post("/api/v1/notifications/test")
        assert test_resp.status_code == 200
        assert test_resp.json()["dispatched"] is False
        assert test_resp.json()["delivery_configured"] is False

        # Security alert recorded as skipped when provider not configured (never claimed sent)
        sec_resp = client.post(
            "/api/v1/notifications/security-alert",
            json={"event_type": "password_changed", "dedupe_id": "pw-1"},
        )
        assert sec_resp.status_code == 200
        assert sec_resp.json()["delivery_status"] == "skipped"


def test_notification_dispatch_deduplication_provider_confirmation_and_ownership(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _settings(
        tmp_path,
        resend_key="re_test_key_123",
        from_email="alerts@careerguard.local",
    )
    repo = _InMemoryNotificationRepo()
    svc = NotificationService(repo, cfg)
    user_a = uuid4()
    user_b = uuid4()

    sent_calls: list[dict[str, Any]] = []
    provider_mode = {"ok": True}

    class _FakeResp:
        def __init__(self, code: int, payload: dict[str, Any]) -> None:
            self.status_code = code
            self._payload = payload
            self.content = b"{}"

        def json(self):
            return self._payload

    import httpx

    orig_post = httpx.Client.post

    def _mock_post(self, url, *args, **kwargs):
        if "api.resend.com/emails" in str(url):
            sent_calls.append(kwargs.get("json") or {})
            if provider_mode["ok"]:
                return _FakeResp(200, {"id": f"re_msg_{len(sent_calls)}"})
            return _FakeResp(502, {"message": "provider failure"})
        return orig_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", _mock_post)

    active_user = {"user": _auth_user(user_a)}
    app = create_app(cfg)
    app.dependency_overrides[get_notification_service] = lambda: svc
    app.dependency_overrides[get_settings_service] = lambda: SettingsService(repo=None, settings=cfg)
    app.dependency_overrides[get_current_user] = lambda: active_user["user"]

    with TestClient(app) as client:
        caps = client.get("/api/v1/settings").json()["capabilities"]
        assert caps["notification_delivery_configured"] is True
        assert caps["email_provider"] == "resend"
        assert caps["push_delivery_configured"] is False

        # Send security alert twice with same dedupe_id -> only 1 email sent!
        first = client.post(
            "/api/v1/notifications/security-alert",
            json={"event_type": "password_changed", "dedupe_id": "pw-change-1"},
        )
        second = client.post(
            "/api/v1/notifications/security-alert",
            json={"event_type": "password_changed", "dedupe_id": "pw-change-1"},
        )
        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json()["id"] == second.json()["id"]
        assert len(sent_calls) == 1

        history = client.get("/api/v1/notifications").json()
        assert history["total"] == 1
        assert history["unread_count"] == 1
        assert history["items"][0]["delivery_status"] == "sent"
        assert history["items"][0]["provider_message_id"] == "re_msg_1"
        notif_id = history["items"][0]["id"]

        # Provider failure is recorded honestly as failed, never claimed sent
        provider_mode["ok"] = False
        failed = client.post(
            "/api/v1/notifications/security-alert",
            json={"event_type": "password_changed", "dedupe_id": "pw-change-fail"},
        )
        assert failed.status_code == 200
        history2 = client.get("/api/v1/notifications").json()
        assert history2["items"][0]["delivery_status"] == "failed"

        # Disabled preference skips email & record
        active_user["user"] = _auth_user(
            user_a,
            notif_prefs={
                "email_notifications": True,
                "security_alerts": False,
                "resume_activity_notifications": False,
                "job_analysis_notifications": False,
            },
        )
        skipped = client.post(
            "/api/v1/notifications/security-alert",
            json={"event_type": "password_changed", "dedupe_id": "pw-disabled"},
        )
        assert skipped.status_code == 200
        assert skipped.json() is None

        # Cross-user ownership check on notifications
        active_user["user"] = _auth_user(user_b, email="other@example.com")
        assert client.get("/api/v1/notifications").json()["total"] == 0
        assert client.patch(f"/api/v1/notifications/{notif_id}/read").status_code == 404

        # User A marks own notification as read
        active_user["user"] = _auth_user(user_a)
        read_resp = client.patch(f"/api/v1/notifications/{notif_id}/read")
        assert read_resp.status_code == 200
        assert read_resp.json()["is_read"] is True
