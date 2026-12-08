from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_analysis_service, get_profile_service, get_settings_service
from app.core.config import Settings
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.common import PostingType, RiskLevel, UserRole
from app.services.analysis_service import AnalysisService
from app.services.ml_service import MLService
from app.services.profile_service import ProfileService
from app.services.rules_service import RulesService
from app.services.settings_service import SettingsService


class _InMemoryProfileRepo:
    def __init__(self, initial_row: dict[str, Any] | None = None) -> None:
        self.rows: dict[str, dict[str, Any]] = {}
        self.deleted_user_ids: list[str] = []
        self.fail_missing_column = False
        if initial_row is not None:
            self.rows[str(initial_row["id"])] = dict(initial_row)

    def get_by_id(self, user_id: UUID) -> dict[str, Any] | None:
        row = self.rows.get(str(user_id))
        return dict(row) if row is not None else None

    def update_by_id(self, user_id: UUID, fields: dict[str, Any]) -> dict[str, Any] | None:
        if self.fail_missing_column:
            raise RuntimeError("PGRST204: Could not find the 'phone_number' column of 'profiles'")
        row = self.rows.get(str(user_id))
        if row is None:
            return None
        row.update(fields)
        row["updated_at"] = datetime.now(timezone.utc).isoformat()
        return dict(row)

    def delete_auth_user(self, user_id: UUID) -> None:
        self.deleted_user_ids.append(str(user_id))
        self.rows.pop(str(user_id), None)


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-placeholder",
        supabase_jwt_secret="test-jwt-secret-key-with-at-least-32-chars",
        model_path=str(tmp_path / "missing.pkl"),
        model_threshold_path=str(tmp_path / "missing-thr.pkl"),
    )


def _build_auth_user(repo: _InMemoryProfileRepo, user_id: UUID, email: str = "student@example.com") -> AuthenticatedUser:
    row = repo.get_by_id(user_id) or {}
    return AuthenticatedUser(
        id=user_id,
        email=email,
        role=UserRole(row.get("role", "user")),
        full_name=row.get("full_name"),
        college=row.get("college"),
        created_at=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
        profile=row,
    )


def test_profile_get_patch_validation_completion_and_persistence(tmp_path: Path) -> None:
    user_id = uuid4()
    repo = _InMemoryProfileRepo(
        {
            "id": str(user_id),
            "full_name": None,
            "college": None,
            "role": "user",
            "created_at": "2026-12-01T10:00:00Z",
        }
    )
    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_profile_service] = lambda: ProfileService(repo)
    app.dependency_overrides[get_current_user] = lambda: _build_auth_user(repo, user_id)

    with TestClient(app) as client:
        initial = client.get("/api/v1/me")
        assert initial.status_code == 200
        assert initial.json()["profile_completion"] == 0

        invalid = client.patch(
            "/api/v1/me",
            json={
                "phone_number": "abc",
                "linkedin_url": "not-a-url",
                "graduation_year": 1900,
                "date_of_birth": "2099-01-01",
            },
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"

        readonly_attempt = client.patch("/api/v1/me", json={"email": "hacker@example.com"})
        assert readonly_attempt.status_code == 422

        updated = client.patch(
            "/api/v1/me",
            json={
                "full_name": "Ananya Sharma",
                "phone_number": "+91 98765 43210",
                "date_of_birth": "2004-05-14",
                "college_name": "RV College of Engineering",
                "degree": "B.E.",
                "department": "Computer Science",
                "academic_year": "Final Year",
                "semester": "7th Semester",
                "usn": "1RV22CS010",
                "graduation_year": 2026,
                "career_objective": "Looking for backend engineering internships.",
                "career_interests": ["Backend Engineering", "AI Safety", "backend engineering"],
                "technical_skills": ["FastAPI", "PostgreSQL"],
                "programming_languages": ["Python", "JavaScript"],
                "specialization": "Distributed Systems",
                "linkedin_url": "https://www.linkedin.com/in/ananya-sharma",
                "github_url": "https://github.com/ananya-sharma",
                "portfolio_url": "https://ananya.dev",
            },
        )
        assert updated.status_code == 200
        body = updated.json()
        assert body["full_name"] == "Ananya Sharma"
        assert body["college"] == "RV College of Engineering"
        assert body["college_name"] == "RV College of Engineering"
        assert body["career_interests"] == ["Backend Engineering", "AI Safety"]
        assert body["profile_completion"] == 100
        assert body["email"] == "student@example.com"
        assert body["role"] == "user"

        reloaded = client.get("/api/v1/me")
        assert reloaded.status_code == 200
        assert reloaded.json()["full_name"] == "Ananya Sharma"
        assert reloaded.json()["usn"] == "1RV22CS010"
        assert reloaded.json()["profile_completion"] == 100

        repo.fail_missing_column = True
        migration_err = client.patch("/api/v1/me", json={"degree": "M.Tech"})
        assert migration_err.status_code == 500
        assert "20261204000001_profile_and_settings.sql" in migration_err.json()["error"]["message"]


def test_account_deletion_requires_explicit_confirmation(tmp_path: Path) -> None:
    user_id = uuid4()
    repo = _InMemoryProfileRepo(
        {
            "id": str(user_id),
            "full_name": "Asha",
            "college": "NITK",
            "role": "user",
            "created_at": "2026-12-01T10:00:00Z",
        }
    )
    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_profile_service] = lambda: ProfileService(repo)
    app.dependency_overrides[get_current_user] = lambda: _build_auth_user(repo, user_id)

    with TestClient(app) as client:
        bad = client.request("DELETE", "/api/v1/me", json={"confirmation": "yes"})
        assert bad.status_code == 422

        ok = client.request("DELETE", "/api/v1/me", json={"confirmation": "DELETE"})
        assert ok.status_code == 204

    assert repo.deleted_user_ids == [str(user_id)]
    assert repo.get_by_id(user_id) is None


def test_settings_get_patch_persistence_and_sync(tmp_path: Path) -> None:
    user_id = uuid4()
    repo = _InMemoryProfileRepo(
        {
            "id": str(user_id),
            "full_name": "Rohan Verma",
            "college": "BMSCE",
            "role": "user",
            "created_at": "2026-12-01T10:00:00Z",
        }
    )
    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_settings_service] = lambda: SettingsService(repo)
    app.dependency_overrides[get_current_user] = lambda: _build_auth_user(repo, user_id)

    with TestClient(app) as client:
        initial = client.get("/api/v1/settings")
        assert initial.status_code == 200
        init_body = initial.json()
        assert init_body["theme_preference"] == "system"
        assert init_body["capabilities"]["notification_delivery_configured"] is False
        assert init_body["job_detection_preferences"]["auto_save_history"] is True

        patch_res = client.patch(
            "/api/v1/settings",
            json={
                "theme_preference": "dark",
                "notification_preferences": {"job_analysis_notifications": True},
                "resume_preferences": {"default_format": "docx"},
                "job_detection_preferences": {
                    "default_risk_display": "compact",
                    "auto_save_history": False,
                },
            },
        )
        assert patch_res.status_code == 200
        updated = patch_res.json()
        assert updated["theme_preference"] == "dark"
        assert updated["notification_preferences"]["job_analysis_notifications"] is True
        assert updated["job_detection_preferences"]["job_analysis_notifications"] is True
        assert updated["job_detection_preferences"]["auto_save_history"] is False
        assert updated["job_detection_preferences"]["default_risk_display"] == "compact"
        assert updated["resume_preferences"]["default_format"] == "docx"

        reloaded = client.get("/api/v1/settings")
        assert reloaded.status_code == 200
        assert reloaded.json()["theme_preference"] == "dark"
        assert reloaded.json()["job_detection_preferences"]["auto_save_history"] is False


def test_analysis_respects_save_to_history_false_without_mutating_risk_scoring(tmp_path: Path) -> None:
    user_id = uuid4()

    class _StubRepo:
        def __init__(self) -> None:
            self.created_calls = 0

        def count_recent_by_user(self, _user_id: UUID, _since: datetime) -> int:
            return 0

        def create_analysis(self, _analysis_data: dict[str, Any], _red_flags: list[dict[str, Any]]):
            self.created_calls += 1
            raise AssertionError("create_analysis should not be called when save_to_history=False")

    class _StubML:
        is_loaded = True
        model_version = "test-v1"

        def predict(self, _text: str):
            from app.schemas.common import MlLabel

            return MlLabel.FAKE, 0.82

    repo = _StubRepo()
    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_analysis_service] = lambda: AnalysisService(
        repo=repo,
        ml_service=_StubML(),
        rules_service=RulesService(),
        settings=_make_settings(tmp_path),
    )
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    with TestClient(app) as client:
        res = client.post(
            "/api/v1/analyses",
            json={
                "posting_type": PostingType.INTERNSHIP.value,
                "job_title": "Paid Internship Scam Check",
                "description": "Pay ₹1500 registration fee today and send your OTP to confirm your seat immediately.",
                "save_to_history": False,
            },
        )
    assert res.status_code == 201
    body = res.json()
    assert body["saved_to_history"] is False
    assert body["risk_level"] == RiskLevel.HIGH.value
    assert repo.created_calls == 0
