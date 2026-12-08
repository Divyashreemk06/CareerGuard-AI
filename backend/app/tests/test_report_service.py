from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_report_service
from app.core.config import Settings, get_settings
from app.core.exceptions import InternalServerError, NotFoundError, RateLimitedError
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.common import ReportReason, ReportStatus, UserRole
from app.schemas.report import AdminReportUpdateRequest, ReportCreateRequest
from app.services.report_service import ReportService


class _InMemoryAnalysisLookupRepo:
    def __init__(self, owned_analyses: dict[str, str] | None = None) -> None:
        # Maps analysis_id -> user_id
        self.owned_analyses = owned_analyses or {}

    def get_by_id_for_user(self, analysis_id: UUID, user_id: UUID) -> dict[str, Any] | None:
        owner = self.owned_analyses.get(str(analysis_id))
        if owner == str(user_id):
            return {"id": str(analysis_id), "user_id": owner}
        return None


class _InMemoryReportRepo:
    def __init__(self, recent_count: int = 0, fail_on_write: bool = False) -> None:
        self.recent_count = recent_count
        self.fail_on_write = fail_on_write
        self.rows: dict[str, dict[str, Any]] = {}

    def count_recent_by_user(self, _user_id: UUID, _since: datetime) -> int:
        return self.recent_count

    def create_report(self, report_data: dict[str, Any]) -> dict[str, Any]:
        if self.fail_on_write:
            raise RuntimeError("Simulated database insert failure")
        report_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        row = {
            "id": report_id,
            **report_data,
            "admin_notes": None,
            "reviewed_by": None,
            "reviewed_at": None,
            "created_at": now,
            "updated_at": now,
        }
        self.rows[report_id] = row
        return row

    def get_by_id_for_user(self, report_id: UUID, user_id: UUID) -> dict[str, Any] | None:
        row = self.rows.get(str(report_id))
        if row and row["user_id"] == str(user_id):
            return row
        return None

    def list_for_user(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        status: ReportStatus | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        items = [r for r in self.rows.values() if r["user_id"] == str(user_id)]
        if status is not None:
            items = [r for r in items if r["status"] == status.value]
        offset = (page - 1) * page_size
        return items[offset : offset + page_size], len(items)

    def get_by_id_admin(self, report_id: UUID) -> dict[str, Any] | None:
        row = self.rows.get(str(report_id))
        if not row:
            return None
        return {
            **row,
            "reporter": {"id": row["user_id"], "full_name": "Reporter Student"},
        }

    def list_all_admin(
        self,
        page: int,
        page_size: int,
        status: ReportStatus | None = None,
        reason: ReportReason | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        items = list(self.rows.values())
        if status is not None:
            items = [r for r in items if r["status"] == status.value]
        if reason is not None:
            items = [r for r in items if r["reason"] == reason.value]
        enriched = [
            {**r, "reporter": {"id": r["user_id"], "full_name": "Reporter Student"}}
            for r in items
        ]
        offset = (page - 1) * page_size
        return enriched[offset : offset + page_size], len(enriched)

    def update_admin(self, report_id: UUID, fields: dict[str, Any]) -> dict[str, Any] | None:
        if self.fail_on_write:
            raise RuntimeError("Simulated database update failure")
        row = self.rows.get(str(report_id))
        if not row:
            return None
        row.update(fields)
        row["updated_at"] = datetime.now(timezone.utc).isoformat()
        return self.get_by_id_admin(report_id)


def test_create_report_linked_to_owned_analysis() -> None:
    user_id = uuid4()
    analysis_id = uuid4()
    report_repo = _InMemoryReportRepo()
    analysis_repo = _InMemoryAnalysisLookupRepo({str(analysis_id): str(user_id)})
    service = ReportService(report_repo, analysis_repo, get_settings())

    payload = ReportCreateRequest(
        analysis_id=analysis_id,
        company_name="Example Pvt Ltd",
        posting_url=None,
        reason=ReportReason.UPFRONT_FEE,
        description="They asked me to pay a Rs 1,500 registration fee before an interview.",
    )
    created = service.create_report(user_id, payload)

    assert created.analysis_id == analysis_id
    assert created.company_name == "Example Pvt Ltd"
    assert created.reason == ReportReason.UPFRONT_FEE
    assert created.status == ReportStatus.PENDING
    assert created.admin_notes is None
    assert created.reviewed_at is None


def test_create_standalone_report_without_analysis_id() -> None:
    user_id = uuid4()
    service = ReportService(_InMemoryReportRepo(), _InMemoryAnalysisLookupRepo(), get_settings())

    payload = ReportCreateRequest(
        analysis_id=None,
        company_name=None,
        posting_url="https://bit.ly/fake-internship",
        reason=ReportReason.SUSPICIOUS_CONTACT,
        description="Recruiter asked to communicate only on Telegram and send OTP.",
    )
    created = service.create_report(user_id, payload)

    assert created.analysis_id is None
    assert created.posting_url == "https://bit.ly/fake-internship"
    assert created.status == ReportStatus.PENDING


def test_create_report_rejects_missing_or_unowned_analysis() -> None:
    user_id = uuid4()
    other_user_id = uuid4()
    other_analysis_id = uuid4()
    missing_analysis_id = uuid4()

    report_repo = _InMemoryReportRepo()
    analysis_repo = _InMemoryAnalysisLookupRepo({str(other_analysis_id): str(other_user_id)})
    service = ReportService(report_repo, analysis_repo, get_settings())

    for target_id in (other_analysis_id, missing_analysis_id):
        payload = ReportCreateRequest(
            analysis_id=target_id,
            company_name="Some Corp",
            reason=ReportReason.FAKE_OFFER_LETTER,
            description="Issued an unverified offer letter with payment demand.",
        )
        with pytest.raises(NotFoundError):
            service.create_report(user_id, payload)

    assert report_repo.rows == {}


def test_list_and_get_user_reports_with_pagination_and_ownership() -> None:
    user_id = uuid4()
    other_user_id = uuid4()
    report_repo = _InMemoryReportRepo()
    service = ReportService(report_repo, _InMemoryAnalysisLookupRepo(), get_settings())

    created_ids = []
    for idx in range(3):
        rep = service.create_report(
            user_id,
            ReportCreateRequest(
                company_name=f"Suspicious Co {idx}",
                reason=ReportReason.OTHER,
                description=f"Suspicious posting behavior observed in listing #{idx}.",
            ),
        )
        created_ids.append(rep.id)

    page_1 = service.list_user_reports(user_id, page=1, page_size=2)
    assert page_1.total_items == 3
    assert page_1.total_pages == 2
    assert len(page_1.items) == 2

    page_2 = service.list_user_reports(user_id, page=2, page_size=2)
    assert len(page_2.items) == 1

    filtered = service.list_user_reports(
        user_id, page=1, page_size=10, status=ReportStatus.PENDING
    )
    assert filtered.total_items == 3

    fetched = service.get_user_report(user_id, created_ids[0])
    assert fetched.id == created_ids[0]

    with pytest.raises(NotFoundError):
        service.get_user_report(other_user_id, created_ids[0])

    with pytest.raises(NotFoundError):
        service.get_user_report(user_id, uuid4())


def test_report_rate_limit_and_persistence_failures() -> None:
    user_id = uuid4()

    limited_service = ReportService(
        _InMemoryReportRepo(recent_count=10),
        _InMemoryAnalysisLookupRepo(),
        get_settings(),
    )
    with pytest.raises(RateLimitedError):
        limited_service.create_report(
            user_id,
            ReportCreateRequest(
                company_name="Rate Limited Corp",
                reason=ReportReason.UPFRONT_FEE,
                description="Requested upfront training fee before interview.",
            ),
        )

    failing_service = ReportService(
        _InMemoryReportRepo(fail_on_write=True),
        _InMemoryAnalysisLookupRepo(),
        get_settings(),
    )
    with pytest.raises(InternalServerError):
        failing_service.create_report(
            user_id,
            ReportCreateRequest(
                company_name="Failing DB Corp",
                reason=ReportReason.PERSONAL_DATA_THEFT,
                description="Requested Aadhaar and PAN card before screening.",
            ),
        )


def test_admin_report_list_and_review_workflow() -> None:
    user_id = uuid4()
    admin_id = uuid4()
    report_repo = _InMemoryReportRepo()
    service = ReportService(report_repo, _InMemoryAnalysisLookupRepo(), get_settings())

    report = service.create_report(
        user_id,
        ReportCreateRequest(
            company_name="Fake Recruiters Ltd",
            reason=ReportReason.IMPERSONATING_COMPANY,
            description="Impersonating an established enterprise using a Gmail address.",
        ),
    )

    admin_list = service.list_admin_reports(page=1, page_size=10, status=ReportStatus.PENDING)
    assert admin_list.total_items == 1
    assert admin_list.items[0].reporter.id == user_id

    updated = service.update_admin_report(
        admin_id,
        report.id,
        AdminReportUpdateRequest(
            status=ReportStatus.VERIFIED,
            admin_notes="Confirmed impersonation against official company careers site.",
        ),
    )
    assert updated.status == ReportStatus.VERIFIED
    assert updated.reviewed_by == admin_id
    assert updated.reviewed_at is not None

    with pytest.raises(NotFoundError):
        service.update_admin_report(
            admin_id,
            uuid4(),
            AdminReportUpdateRequest(status=ReportStatus.REJECTED),
        )


def test_reports_http_endpoints_contract(tmp_path: Path) -> None:
    user_id = uuid4()
    analysis_id = uuid4()
    report_repo = _InMemoryReportRepo()
    analysis_repo = _InMemoryAnalysisLookupRepo({str(analysis_id): str(user_id)})
    svc = ReportService(
        report_repo,
        analysis_repo,
        Settings(
            model_path=str(tmp_path / "m.pkl"),
            model_threshold_path=str(tmp_path / "t.pkl"),
            model_metadata_path=str(tmp_path / "meta.json"),
        ),
    )

    app = create_app(
        Settings(
            model_path=str(tmp_path / "missing_m.pkl"),
            model_threshold_path=str(tmp_path / "missing_t.pkl"),
            model_metadata_path=str(tmp_path / "missing_meta.json"),
        )
    )
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Test Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )
    app.dependency_overrides[get_report_service] = lambda: svc

    with TestClient(app) as client:
        create_resp = client.post(
            "/api/v1/reports",
            json={
                "analysis_id": str(analysis_id),
                "company_name": "Example Pvt Ltd",
                "reason": "upfront_fee",
                "description": "They asked me to pay a registration fee upfront.",
            },
        )
        assert create_resp.status_code == 201
        created_body = create_resp.json()
        assert created_body["status"] == "pending"

        list_resp = client.get("/api/v1/reports")
        assert list_resp.status_code == 200
        assert list_resp.json()["total_items"] == 1

        detail_resp = client.get(f"/api/v1/reports/{created_body['id']}")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["id"] == created_body["id"]

        missing_resp = client.get(f"/api/v1/reports/{uuid4()}")
        assert missing_resp.status_code == 404
        assert missing_resp.json()["error"]["code"] == "NOT_FOUND"
