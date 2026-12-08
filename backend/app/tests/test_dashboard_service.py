from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_dashboard_service
from app.core.config import Settings
from app.core.exceptions import InternalServerError
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.common import MlLabel, PostingType, ReportStatus, RiskLevel, UserRole
from app.services.dashboard_service import DashboardService


class _InMemoryProfileRepo:
    def __init__(self, users: list[str] | None = None, fail: bool = False) -> None:
        self.users = users or []
        self.fail = fail

    def count_all(self) -> int:
        if self.fail:
            raise RuntimeError("Profile DB failure")
        return len(self.users)


class _InMemoryAnalysisRepo:
    def __init__(
        self,
        analyses: list[dict[str, Any]] | None = None,
        feedbacks: list[dict[str, Any]] | None = None,
        fail: bool = False,
    ) -> None:
        self.analyses = analyses or []
        self.feedbacks = feedbacks or []
        self.fail = fail

    def list_for_user(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        **_kwargs,
    ) -> tuple[list[dict[str, Any]], int]:
        if self.fail:
            raise RuntimeError("Analysis DB failure")
        owned = [row for row in self.analyses if row["user_id"] == str(user_id)]
        owned.sort(key=lambda r: r["created_at"], reverse=True)
        offset = (page - 1) * page_size
        return owned[offset : offset + page_size], len(owned)

    def count_all(self) -> int:
        if self.fail:
            raise RuntimeError("Analysis DB failure")
        return len(self.analyses)

    def count_by_risk_level(self, user_id: UUID | None = None) -> dict[str, int]:
        if self.fail:
            raise RuntimeError("Analysis DB failure")
        rows = (
            [r for r in self.analyses if r["user_id"] == str(user_id)]
            if user_id is not None
            else self.analyses
        )
        return {
            level.value: sum(1 for r in rows if r["risk_level"] == level.value)
            for level in RiskLevel
        }

    def count_by_posting_type(self, user_id: UUID) -> dict[str, int]:
        if self.fail:
            raise RuntimeError("Analysis DB failure")
        rows = [r for r in self.analyses if r["user_id"] == str(user_id)]
        return {
            ptype.value: sum(1 for r in rows if r["posting_type"] == ptype.value)
            for ptype in PostingType
        }

    def get_feedback_counts(self) -> dict[str, int]:
        if self.fail:
            raise RuntimeError("Feedback DB failure")
        correct = sum(1 for fb in self.feedbacks if fb["is_correct"] is True)
        incorrect = sum(1 for fb in self.feedbacks if fb["is_correct"] is False)
        return {
            "total": correct + incorrect,
            "marked_correct": correct,
            "marked_incorrect": incorrect,
        }


class _InMemoryReportRepo:
    def __init__(self, reports: list[dict[str, Any]] | None = None, fail: bool = False) -> None:
        self.reports = reports or []
        self.fail = fail

    def count_by_user(self, user_id: UUID) -> int:
        if self.fail:
            raise RuntimeError("Report DB failure")
        return sum(1 for r in self.reports if r["user_id"] == str(user_id))

    def count_by_status(self) -> dict[str, int]:
        if self.fail:
            raise RuntimeError("Report DB failure")
        return {
            status.value: sum(1 for r in self.reports if r["status"] == status.value)
            for status in ReportStatus
        }


def _make_analysis_row(
    user_id: UUID,
    idx: int,
    risk_level: RiskLevel,
    posting_type: PostingType,
    has_feedback: bool = False,
    flags_count: int = 0,
) -> dict[str, Any]:
    ts = (datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc) + timedelta(minutes=idx)).isoformat()
    return {
        "id": str(uuid4()),
        "user_id": str(user_id),
        "posting_type": posting_type.value,
        "job_title": f"Role #{idx}",
        "company_name": f"Company {idx}",
        "ml_label": MlLabel.FAKE.value if risk_level == RiskLevel.HIGH else MlLabel.LEGITIMATE.value,
        "ml_fake_probability": 0.85 if risk_level == RiskLevel.HIGH else 0.15,
        "risk_level": risk_level.value,
        "analysis_red_flags": [{"id": str(uuid4())} for _ in range(flags_count)],
        "analysis_feedback": [{"id": str(uuid4())}] if has_feedback else [],
        "created_at": ts,
    }


def test_dashboard_empty_datasets() -> None:
    service = DashboardService(
        _InMemoryProfileRepo(),
        _InMemoryAnalysisRepo(),
        _InMemoryReportRepo(),
    )

    summary = service.get_user_summary(uuid4())
    assert summary.total_analyses == 0
    assert summary.by_risk_level.model_dump() == {"low": 0, "medium": 0, "high": 0}
    assert summary.by_posting_type.model_dump() == {"job": 0, "internship": 0}
    assert summary.total_reports == 0
    assert summary.recent_analyses == []

    stats = service.get_admin_stats()
    assert stats.total_users == 0
    assert stats.total_analyses == 0
    assert stats.analyses_by_risk_level.model_dump() == {"low": 0, "medium": 0, "high": 0}
    assert stats.reports_by_status.model_dump() == {
        "pending": 0,
        "under_review": 0,
        "verified": 0,
        "rejected": 0,
    }
    assert stats.feedback.model_dump() == {
        "total": 0,
        "marked_correct": 0,
        "marked_incorrect": 0,
    }


def test_user_summary_enforces_isolation_and_limits_recent_to_five() -> None:
    user_a = uuid4()
    user_b = uuid4()

    analyses = [
        _make_analysis_row(user_a, 1, RiskLevel.LOW, PostingType.JOB, has_feedback=True, flags_count=0),
        _make_analysis_row(user_a, 2, RiskLevel.MEDIUM, PostingType.INTERNSHIP, flags_count=1),
        _make_analysis_row(user_a, 3, RiskLevel.HIGH, PostingType.INTERNSHIP, flags_count=3),
        _make_analysis_row(user_a, 4, RiskLevel.LOW, PostingType.JOB),
        _make_analysis_row(user_a, 5, RiskLevel.HIGH, PostingType.JOB, flags_count=2),
        _make_analysis_row(user_a, 6, RiskLevel.LOW, PostingType.INTERNSHIP),
        # Another user's data must never leak into user_a's summary
        _make_analysis_row(user_b, 7, RiskLevel.HIGH, PostingType.JOB, flags_count=4),
    ]
    reports = [
        {"id": str(uuid4()), "user_id": str(user_a), "status": ReportStatus.PENDING.value},
        {"id": str(uuid4()), "user_id": str(user_a), "status": ReportStatus.VERIFIED.value},
        {"id": str(uuid4()), "user_id": str(user_b), "status": ReportStatus.PENDING.value},
    ]

    service = DashboardService(
        _InMemoryProfileRepo([str(user_a), str(user_b)]),
        _InMemoryAnalysisRepo(analyses),
        _InMemoryReportRepo(reports),
    )

    summary = service.get_user_summary(user_a)
    assert summary.total_analyses == 6
    assert summary.by_risk_level.model_dump() == {"low": 3, "medium": 1, "high": 2}
    assert summary.by_posting_type.model_dump() == {"job": 3, "internship": 3}
    assert summary.total_reports == 2
    assert len(summary.recent_analyses) == 5
    # Newest first: Role #6 down to Role #2
    assert [item.job_title for item in summary.recent_analyses] == [
        "Role #6",
        "Role #5",
        "Role #4",
        "Role #3",
        "Role #2",
    ]
    for item in summary.recent_analyses:
        assert item.ml_risk_score == item.fake_probability
        assert item.is_calibrated_probability is False


def test_admin_stats_aggregates_all_tables() -> None:
    user_a = uuid4()
    user_b = uuid4()
    analyses = [
        _make_analysis_row(user_a, 1, RiskLevel.LOW, PostingType.JOB),
        _make_analysis_row(user_a, 2, RiskLevel.MEDIUM, PostingType.INTERNSHIP),
        _make_analysis_row(user_b, 3, RiskLevel.HIGH, PostingType.JOB),
    ]
    reports = [
        {"id": str(uuid4()), "user_id": str(user_a), "status": ReportStatus.PENDING.value},
        {"id": str(uuid4()), "user_id": str(user_a), "status": ReportStatus.UNDER_REVIEW.value},
        {"id": str(uuid4()), "user_id": str(user_b), "status": ReportStatus.VERIFIED.value},
        {"id": str(uuid4()), "user_id": str(user_b), "status": ReportStatus.REJECTED.value},
        {"id": str(uuid4()), "user_id": str(user_b), "status": ReportStatus.VERIFIED.value},
    ]
    feedbacks = [
        {"is_correct": True},
        {"is_correct": True},
        {"is_correct": False},
    ]

    service = DashboardService(
        _InMemoryProfileRepo([str(user_a), str(user_b)]),
        _InMemoryAnalysisRepo(analyses, feedbacks),
        _InMemoryReportRepo(reports),
    )

    stats = service.get_admin_stats()
    assert stats.total_users == 2
    assert stats.total_analyses == 3
    assert stats.analyses_by_risk_level.model_dump() == {"low": 1, "medium": 1, "high": 1}
    assert stats.reports_by_status.model_dump() == {
        "pending": 1,
        "under_review": 1,
        "verified": 2,
        "rejected": 1,
    }
    assert stats.feedback.model_dump() == {
        "total": 3,
        "marked_correct": 2,
        "marked_incorrect": 1,
    }


def test_dashboard_repository_failures_raise_500() -> None:
    svc_analysis_fail = DashboardService(
        _InMemoryProfileRepo(),
        _InMemoryAnalysisRepo(fail=True),
        _InMemoryReportRepo(),
    )
    with pytest.raises(InternalServerError):
        svc_analysis_fail.get_user_summary(uuid4())

    svc_profile_fail = DashboardService(
        _InMemoryProfileRepo(fail=True),
        _InMemoryAnalysisRepo(),
        _InMemoryReportRepo(),
    )
    with pytest.raises(InternalServerError):
        svc_profile_fail.get_admin_stats()


def test_dashboard_and_admin_stats_http_endpoints_and_rbac(tmp_path: Path) -> None:
    user_id = uuid4()
    admin_id = uuid4()

    svc = DashboardService(
        _InMemoryProfileRepo([str(user_id), str(admin_id)]),
        _InMemoryAnalysisRepo([_make_analysis_row(user_id, 1, RiskLevel.LOW, PostingType.JOB)]),
        _InMemoryReportRepo([{"id": str(uuid4()), "user_id": str(user_id), "status": "pending"}]),
    )

    app = create_app(
        Settings(
            model_path=str(tmp_path / "missing_m.pkl"),
            model_threshold_path=str(tmp_path / "missing_t.pkl"),
            model_metadata_path=str(tmp_path / "missing_meta.json"),
        )
    )
    app.dependency_overrides[get_dashboard_service] = lambda: svc

    # 1. Unauthenticated requests -> 401
    with TestClient(app) as client:
        assert client.get("/api/v1/dashboard/summary").status_code == 401
        assert client.get("/api/v1/admin/stats").status_code == 401

    # 2. Regular user -> /dashboard/summary 200, /admin/stats 403 FORBIDDEN
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )
    with TestClient(app) as client:
        summary_resp = client.get("/api/v1/dashboard/summary")
        assert summary_resp.status_code == 200
        assert summary_resp.json()["total_analyses"] == 1
        assert summary_resp.json()["total_reports"] == 1

        forbidden_resp = client.get("/api/v1/admin/stats")
        assert forbidden_resp.status_code == 403
        assert forbidden_resp.json()["error"]["code"] == "FORBIDDEN"

    # 3. Admin user -> /admin/stats 200 OK
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=admin_id,
        email="admin@example.com",
        role=UserRole.ADMIN,
        full_name="Admin",
        college=None,
        created_at=datetime.now(timezone.utc),
    )
    with TestClient(app) as client:
        stats_resp = client.get("/api/v1/admin/stats")
        assert stats_resp.status_code == 200
        assert stats_resp.json()["total_users"] == 2
        assert stats_resp.json()["total_analyses"] == 1
        assert stats_resp.json()["reports_by_status"]["pending"] == 1
