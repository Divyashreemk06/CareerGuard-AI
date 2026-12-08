from collections.abc import Callable
import logging
from typing import Any, TypeVar
from uuid import UUID

from app.core.exceptions import AppError, InternalServerError
from app.db.repositories import AnalysisRepository, ProfileRepository, ReportRepository
from app.schemas.analysis import AnalysisSummaryResponse
from app.schemas.common import MlLabel, PostingType, RiskLevel
from app.schemas.dashboard import (
    AdminStatsResponse,
    DashboardSummaryResponse,
    FeedbackStats,
    PostingTypeCounts,
    ReportStatusCounts,
    RiskLevelCounts,
)

logger = logging.getLogger(__name__)
_T = TypeVar("_T")


class DashboardService:
    """Service layer for personal and admin dashboard aggregates (M9)."""

    def __init__(
        self,
        profile_repo: ProfileRepository,
        analysis_repo: AnalysisRepository,
        report_repo: ReportRepository,
    ) -> None:
        self._profile_repo = profile_repo
        self._analysis_repo = analysis_repo
        self._report_repo = report_repo

    @staticmethod
    def _run_db(operation: Callable[[], _T], action_name: str) -> _T:
        try:
            return operation()
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Database failure during %s: %s", action_name, type(exc).__name__)
            raise InternalServerError("Failed to load dashboard statistics.") from exc

    @staticmethod
    def _row_to_summary(row: dict[str, Any]) -> AnalysisSummaryResponse:
        raw_flags = row.get("analysis_red_flags") or []
        has_feedback = bool(row.get("analysis_feedback"))
        return AnalysisSummaryResponse(
            id=UUID(str(row["id"])),
            posting_type=PostingType(row["posting_type"]),
            job_title=str(row["job_title"]),
            company_name=row.get("company_name"),
            ml_label=MlLabel(row["ml_label"]),
            fake_probability=float(row["ml_fake_probability"]),
            ml_risk_score=float(row["ml_fake_probability"]),
            is_calibrated_probability=False,
            risk_level=RiskLevel(row["risk_level"]),
            red_flag_count=len(raw_flags),
            has_feedback=has_feedback,
            created_at=row["created_at"],
        )

    def get_user_summary(self, user_id: UUID) -> DashboardSummaryResponse:
        recent_rows, total_analyses = self._run_db(
            lambda: self._analysis_repo.list_for_user(
                user_id=user_id,
                page=1,
                page_size=5,
            ),
            "list_recent_analyses",
        )
        risk_counts = self._run_db(
            lambda: self._analysis_repo.count_by_risk_level(user_id=user_id),
            "count_user_analyses_by_risk",
        )
        type_counts = self._run_db(
            lambda: self._analysis_repo.count_by_posting_type(user_id=user_id),
            "count_user_analyses_by_type",
        )
        total_reports = self._run_db(
            lambda: self._report_repo.count_by_user(user_id),
            "count_user_reports",
        )

        return DashboardSummaryResponse(
            total_analyses=total_analyses,
            by_risk_level=RiskLevelCounts(
                low=risk_counts.get("low", 0),
                medium=risk_counts.get("medium", 0),
                high=risk_counts.get("high", 0),
            ),
            by_posting_type=PostingTypeCounts(
                job=type_counts.get("job", 0),
                internship=type_counts.get("internship", 0),
            ),
            total_reports=total_reports,
            recent_analyses=[self._row_to_summary(row) for row in recent_rows[:5]],
        )

    def get_admin_stats(self) -> AdminStatsResponse:
        total_users = self._run_db(
            lambda: self._profile_repo.count_all(),
            "count_all_users",
        )
        total_analyses = self._run_db(
            lambda: self._analysis_repo.count_all(),
            "count_all_analyses",
        )
        risk_counts = self._run_db(
            lambda: self._analysis_repo.count_by_risk_level(),
            "count_all_analyses_by_risk",
        )
        report_counts = self._run_db(
            lambda: self._report_repo.count_by_status(),
            "count_all_reports_by_status",
        )
        feedback_counts = self._run_db(
            lambda: self._analysis_repo.get_feedback_counts(),
            "get_feedback_counts",
        )

        return AdminStatsResponse(
            total_users=total_users,
            total_analyses=total_analyses,
            analyses_by_risk_level=RiskLevelCounts(
                low=risk_counts.get("low", 0),
                medium=risk_counts.get("medium", 0),
                high=risk_counts.get("high", 0),
            ),
            reports_by_status=ReportStatusCounts(
                pending=report_counts.get("pending", 0),
                under_review=report_counts.get("under_review", 0),
                verified=report_counts.get("verified", 0),
                rejected=report_counts.get("rejected", 0),
            ),
            feedback=FeedbackStats(
                total=feedback_counts.get("total", 0),
                marked_correct=feedback_counts.get("marked_correct", 0),
                marked_incorrect=feedback_counts.get("marked_incorrect", 0),
            ),
        )
