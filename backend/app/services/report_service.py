from collections.abc import Callable
from datetime import datetime, timedelta, timezone
import logging
import math
from typing import Any, TypeVar
from uuid import UUID

from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    InternalServerError,
    NotFoundError,
    RateLimitedError,
)
from app.db.repositories import AnalysisRepository, ReportRepository
from app.schemas.common import PaginatedResponse, ReportReason, ReportStatus
from app.schemas.report import (
    AdminReportResponse,
    AdminReportUpdateRequest,
    ReportCreateRequest,
    ReportResponse,
    ReporterSummary,
)

logger = logging.getLogger(__name__)
_T = TypeVar("_T")


class ReportService:
    """Service layer for user and admin report workflows (M8)."""

    def __init__(
        self,
        report_repo: ReportRepository,
        analysis_repo: AnalysisRepository,
        settings: Settings,
    ) -> None:
        self._report_repo = report_repo
        self._analysis_repo = analysis_repo
        self._settings = settings

    @staticmethod
    def _run_db(operation: Callable[[], _T], action_name: str) -> _T:
        try:
            return operation()
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Database failure during %s: %s", action_name, type(exc).__name__)
            raise InternalServerError("Failed to complete report database operation.") from exc

    @staticmethod
    def _row_to_report_response(row: dict[str, Any]) -> ReportResponse:
        raw_analysis_id = row.get("analysis_id")
        return ReportResponse(
            id=UUID(str(row["id"])),
            analysis_id=UUID(str(raw_analysis_id)) if raw_analysis_id else None,
            company_name=row.get("company_name"),
            posting_url=row.get("posting_url"),
            reason=ReportReason(row["reason"]),
            description=str(row["description"]),
            status=ReportStatus(row["status"]),
            admin_notes=row.get("admin_notes"),
            reviewed_at=row.get("reviewed_at"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @classmethod
    def _row_to_admin_report_response(cls, row: dict[str, Any]) -> AdminReportResponse:
        base = cls._row_to_report_response(row)
        raw_reporter = row.get("reporter")
        reporter_row = raw_reporter[0] if isinstance(raw_reporter, list) and raw_reporter else raw_reporter
        if isinstance(reporter_row, dict) and reporter_row.get("id"):
            reporter = ReporterSummary(
                id=UUID(str(reporter_row["id"])),
                full_name=reporter_row.get("full_name"),
            )
        else:
            reporter = ReporterSummary(id=UUID(str(row["user_id"])), full_name=None)

        raw_reviewed_by = row.get("reviewed_by")
        return AdminReportResponse(
            **base.model_dump(),
            reporter=reporter,
            reviewed_by=UUID(str(raw_reviewed_by)) if raw_reviewed_by else None,
        )

    def create_report(self, user_id: UUID, payload: ReportCreateRequest) -> ReportResponse:
        since = datetime.now(timezone.utc) - timedelta(hours=24)
        recent_count = self._run_db(
            lambda: self._report_repo.count_recent_by_user(user_id, since),
            "count_recent_reports",
        )
        if recent_count >= self._settings.daily_report_limit:
            raise RateLimitedError(
                f"Daily report limit of {self._settings.daily_report_limit} reached."
            )

        if payload.analysis_id is not None:
            analysis = self._run_db(
                lambda: self._analysis_repo.get_by_id_for_user(payload.analysis_id, user_id),
                "verify_analysis_for_report",
            )
            if analysis is None:
                raise NotFoundError("Analysis not found.")

        report_data = {
            "user_id": str(user_id),
            "analysis_id": str(payload.analysis_id) if payload.analysis_id else None,
            "company_name": payload.company_name,
            "posting_url": str(payload.posting_url) if payload.posting_url else None,
            "reason": payload.reason.value,
            "description": payload.description,
            "status": ReportStatus.PENDING.value,
        }
        row = self._run_db(
            lambda: self._report_repo.create_report(report_data),
            "create_report",
        )
        return self._row_to_report_response(row)

    def list_user_reports(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        status: ReportStatus | None = None,
    ) -> PaginatedResponse[ReportResponse]:
        rows, total_items = self._run_db(
            lambda: self._report_repo.list_for_user(
                user_id=user_id,
                page=page,
                page_size=page_size,
                status=status,
            ),
            "list_user_reports",
        )
        total_pages = math.ceil(total_items / page_size) if total_items > 0 else 0
        return PaginatedResponse[ReportResponse](
            items=[self._row_to_report_response(row) for row in rows],
            page=page,
            page_size=page_size,
            total_items=total_items,
            total_pages=total_pages,
        )

    def get_user_report(self, user_id: UUID, report_id: UUID) -> ReportResponse:
        row = self._run_db(
            lambda: self._report_repo.get_by_id_for_user(report_id, user_id),
            "get_user_report",
        )
        if row is None:
            raise NotFoundError("Report not found.")
        return self._row_to_report_response(row)

    def list_admin_reports(
        self,
        page: int,
        page_size: int,
        status: ReportStatus | None = None,
        reason: ReportReason | None = None,
    ) -> PaginatedResponse[AdminReportResponse]:
        rows, total_items = self._run_db(
            lambda: self._report_repo.list_all_admin(
                page=page,
                page_size=page_size,
                status=status,
                reason=reason,
            ),
            "list_admin_reports",
        )
        total_pages = math.ceil(total_items / page_size) if total_items > 0 else 0
        return PaginatedResponse[AdminReportResponse](
            items=[self._row_to_admin_report_response(row) for row in rows],
            page=page,
            page_size=page_size,
            total_items=total_items,
            total_pages=total_pages,
        )

    def update_admin_report(
        self,
        admin_id: UUID,
        report_id: UUID,
        payload: AdminReportUpdateRequest,
    ) -> AdminReportResponse:
        existing = self._run_db(
            lambda: self._report_repo.get_by_id_admin(report_id),
            "get_admin_report",
        )
        if existing is None:
            raise NotFoundError("Report not found.")

        fields: dict[str, Any] = {"reviewed_by": str(admin_id)}
        if "status" in payload.model_fields_set and payload.status is not None:
            fields["status"] = payload.status.value
            if (
                existing.get("status") == ReportStatus.PENDING.value
                and payload.status != ReportStatus.PENDING
                and existing.get("reviewed_at") is None
            ):
                fields["reviewed_at"] = datetime.now(timezone.utc).isoformat()

        if "admin_notes" in payload.model_fields_set:
            fields["admin_notes"] = payload.admin_notes

        updated = self._run_db(
            lambda: self._report_repo.update_admin(report_id, fields),
            "update_admin_report",
        )
        if updated is None:
            raise NotFoundError("Report not found.")
        return self._row_to_admin_report_response(updated)
