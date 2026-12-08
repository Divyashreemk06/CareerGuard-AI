from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
import logging
import math
from typing import Any, TypeVar
from uuid import UUID, uuid4

from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    InternalServerError,
    ModelUnavailableError,
    NotFoundError,
    RateLimitedError,
)
from app.db.repositories import AnalysisRepository
from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisResponse,
    AnalysisSummaryResponse,
    ExplanationRetryResponse,
    ExplanationSchema,
    FeedbackSchema,
    FeedbackUpsertRequest,
    MlResultSchema,
    RedFlagSchema,
)
from app.schemas.common import (
    ExplanationStatus,
    MlLabel,
    PaginatedResponse,
    PostingType,
    RedFlagCode,
    RiskLevel,
    Severity,
)
from app.services.explanation_service import ExplanationInput, ExplanationService
from app.services.ml_service import MLService
from app.services.rules_service import RulesService, compute_risk_level

logger = logging.getLogger(__name__)
_T = TypeVar("_T")


class AnalysisService:
    """Orchestrates ML inference, deterministic rules, risk scoring, explanations, and persistence."""

    def __init__(
        self,
        repo: AnalysisRepository,
        ml_service: MLService,
        rules_service: RulesService,
        settings: Settings,
        explanation_service: ExplanationService | None = None,
    ) -> None:
        self._repo = repo
        self._ml_service = ml_service
        self._rules_service = rules_service
        self._settings = settings
        self._explanation_service = explanation_service or ExplanationService(
            daily_retry_limit=settings.explanation_retry_limit
        )

    @staticmethod
    def _run_db(operation: Callable[[], _T], action_name: str) -> _T:
        try:
            return operation()
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Database failure during %s: %s", action_name, type(exc).__name__)
            raise InternalServerError("Failed to complete analysis database operation.") from exc

    @staticmethod
    def _map_red_flag(row: dict[str, Any]) -> RedFlagSchema:
        return RedFlagSchema(
            code=RedFlagCode(row["code"]),
            severity=Severity(row["severity"]),
            message=str(row["message"]),
            evidence=row.get("evidence"),
        )

    @staticmethod
    def _map_feedback(raw_feedback: Any) -> FeedbackSchema | None:
        if not raw_feedback:
            return None
        row = raw_feedback[0] if isinstance(raw_feedback, list) else raw_feedback
        if not row:
            return None
        return FeedbackSchema(
            is_correct=bool(row["is_correct"]),
            comment=row.get("comment"),
            updated_at=row["updated_at"],
        )

    @classmethod
    def _row_to_analysis_response(
        cls,
        row: dict[str, Any],
        red_flags_override: list[RedFlagSchema] | None = None,
    ) -> AnalysisResponse:
        status = ExplanationStatus(row.get("explanation_status", ExplanationStatus.SKIPPED.value))
        recommendations = (
            [str(item) for item in (row.get("explanation_recommendations") or [])]
            if status == ExplanationStatus.COMPLETED
            else []
        )
        summary = row.get("explanation_summary") if status == ExplanationStatus.COMPLETED else None

        if red_flags_override is not None:
            red_flags = red_flags_override
        else:
            red_flags = [cls._map_red_flag(item) for item in (row.get("analysis_red_flags") or [])]

        return AnalysisResponse(
            id=UUID(str(row["id"])),
            posting_type=PostingType(row["posting_type"]),
            job_title=str(row["job_title"]),
            company_name=row.get("company_name"),
            location=row.get("location"),
            salary_text=row.get("salary_text"),
            contact_email=row.get("contact_email"),
            contact_phone=row.get("contact_phone"),
            posting_url=row.get("posting_url"),
            description=str(row["description"]),
            ml_result=MlResultSchema(
                label=MlLabel(row["ml_label"]),
                fake_probability=float(row["ml_fake_probability"]),
                ml_risk_score=float(row["ml_fake_probability"]),
                is_calibrated_probability=False,
                model_version=str(row["model_version"]),
            ),
            risk_level=RiskLevel(row["risk_level"]),
            red_flags=red_flags,
            explanation=ExplanationSchema(
                status=status,
                summary=summary,
                recommendations=recommendations,
            ),
            feedback=cls._map_feedback(row.get("analysis_feedback")),
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_summary_response(row: dict[str, Any]) -> AnalysisSummaryResponse:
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

    def create_analysis(
        self,
        user_id: UUID,
        payload: AnalysisCreateRequest,
    ) -> AnalysisResponse:
        if not self._ml_service.is_loaded:
            raise ModelUnavailableError("ML model is currently unavailable.")

        since = datetime.now(timezone.utc) - timedelta(hours=24)
        recent_count = self._run_db(
            lambda: self._repo.count_recent_by_user(user_id, since),
            "count_recent_by_user",
        )
        if recent_count >= self._settings.daily_analysis_limit:
            raise RateLimitedError(
                f"Daily analysis limit of {self._settings.daily_analysis_limit} reached."
            )

        combined_text = MLService.build_input_text(
            job_title=payload.job_title,
            company_profile=payload.company_profile,
            description=payload.description,
            requirements=payload.requirements,
            benefits=payload.benefits,
            department=payload.department,
            industry=payload.industry,
            function=payload.function,
            employment_type=payload.employment_type,
            required_education=payload.required_education,
            required_experience=payload.required_experience,
            salary_text=payload.salary_text,
            location=payload.location,
        )
        ml_label, fake_probability = self._ml_service.predict(combined_text)
        model_version = self._ml_service.model_version

        red_flags = self._rules_service.evaluate(payload)
        risk_level = compute_risk_level(
            fake_probability=fake_probability,
            red_flags=red_flags,
            medium_threshold=self._settings.risk_threshold_medium,
            high_threshold=self._settings.risk_threshold_high,
            ml_label=ml_label,
        )

        explanation = self._explanation_service.generate_safe(
            ExplanationInput(
                posting_type=payload.posting_type,
                job_title=payload.job_title,
                company_name=payload.company_name,
                location=payload.location,
                salary_text=payload.salary_text,
                contact_email=str(payload.contact_email) if payload.contact_email else None,
                contact_phone=payload.contact_phone,
                posting_url=str(payload.posting_url) if payload.posting_url else None,
                description=payload.description,
                ml_label=ml_label,
                ml_score=fake_probability,
                risk_level=risk_level,
                red_flags=red_flags,
            )
        )

        analysis_data = {
            "user_id": str(user_id),
            "posting_type": payload.posting_type.value,
            "job_title": payload.job_title,
            "company_name": payload.company_name,
            "location": payload.location,
            "salary_text": payload.salary_text,
            "contact_email": str(payload.contact_email) if payload.contact_email else None,
            "contact_phone": payload.contact_phone,
            "posting_url": str(payload.posting_url) if payload.posting_url else None,
            "description": payload.description,
            "ml_label": ml_label.value,
            "ml_fake_probability": fake_probability,
            "risk_level": risk_level.value,
            "model_version": model_version,
            "explanation_status": explanation.status.value,
            "explanation_summary": explanation.summary,
            "explanation_recommendations": explanation.recommendations,
        }
        red_flag_dicts = [
            {
                "code": flag.code.value,
                "severity": flag.severity.value,
                "message": flag.message,
                "evidence": flag.evidence,
            }
            for flag in red_flags
        ]

        if not payload.save_to_history:
            return AnalysisResponse(
                id=uuid4(),
                posting_type=payload.posting_type,
                job_title=payload.job_title,
                company_name=payload.company_name,
                location=payload.location,
                salary_text=payload.salary_text,
                contact_email=str(payload.contact_email) if payload.contact_email else None,
                contact_phone=payload.contact_phone,
                posting_url=str(payload.posting_url) if payload.posting_url else None,
                description=payload.description,
                ml_result=MlResultSchema(
                    label=ml_label,
                    fake_probability=fake_probability,
                    ml_risk_score=fake_probability,
                    is_calibrated_probability=False,
                    model_version=model_version,
                ),
                risk_level=risk_level,
                red_flags=red_flags,
                explanation=explanation,
                feedback=None,
                saved_to_history=False,
                created_at=datetime.now(timezone.utc),
            )

        persisted_row = self._run_db(
            lambda: self._repo.create_analysis(analysis_data, red_flag_dicts),
            "create_analysis",
        )
        return self._row_to_analysis_response(persisted_row, red_flags_override=red_flags)

    def list_analyses(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        risk_level: RiskLevel | None = None,
        posting_type: PostingType | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        search: str | None = None,
    ) -> PaginatedResponse[AnalysisSummaryResponse]:
        rows, total_items = self._run_db(
            lambda: self._repo.list_for_user(
                user_id=user_id,
                page=page,
                page_size=page_size,
                risk_level=risk_level,
                posting_type=posting_type,
                from_date=from_date,
                to_date=to_date,
                search=search,
            ),
            "list_for_user",
        )
        total_pages = math.ceil(total_items / page_size) if total_items > 0 else 0
        return PaginatedResponse[AnalysisSummaryResponse](
            items=[self._row_to_summary_response(row) for row in rows],
            page=page,
            page_size=page_size,
            total_items=total_items,
            total_pages=total_pages,
        )

    def get_analysis(self, user_id: UUID, analysis_id: UUID) -> AnalysisResponse:
        row = self._run_db(
            lambda: self._repo.get_by_id_for_user(analysis_id, user_id),
            "get_by_id_for_user",
        )
        if row is None:
            raise NotFoundError("Analysis not found.")
        return self._row_to_analysis_response(row)

    def delete_analysis(self, user_id: UUID, analysis_id: UUID) -> None:
        deleted = self._run_db(
            lambda: self._repo.delete_for_user(analysis_id, user_id),
            "delete_for_user",
        )
        if not deleted:
            raise NotFoundError("Analysis not found.")

    def retry_explanation(
        self,
        user_id: UUID,
        analysis_id: UUID,
    ) -> ExplanationRetryResponse:
        row = self._run_db(
            lambda: self._repo.get_by_id_for_user(analysis_id, user_id),
            "get_by_id_for_user",
        )
        if row is None:
            raise NotFoundError("Analysis not found.")

        current_status = ExplanationStatus(
            row.get("explanation_status", ExplanationStatus.SKIPPED.value)
        )
        if current_status in (ExplanationStatus.COMPLETED, ExplanationStatus.PENDING):
            raise ConflictError("Explanation is already completed or pending.")

        # Enforce retry limit only after ownership (404) and state (409) checks pass.
        self._explanation_service.check_and_record_retry(user_id)

        stored_flags = [
            self._map_red_flag(item) for item in (row.get("analysis_red_flags") or [])
        ]
        explanation = self._explanation_service.generate_safe(
            ExplanationInput(
                posting_type=PostingType(row["posting_type"]),
                job_title=str(row["job_title"]),
                company_name=row.get("company_name"),
                location=row.get("location"),
                salary_text=row.get("salary_text"),
                contact_email=row.get("contact_email"),
                contact_phone=row.get("contact_phone"),
                posting_url=row.get("posting_url"),
                description=str(row["description"]),
                ml_label=MlLabel(row["ml_label"]),
                ml_score=float(row["ml_fake_probability"]),
                risk_level=RiskLevel(row["risk_level"]),
                red_flags=stored_flags,
            )
        )

        updated = self._run_db(
            lambda: self._repo.update_explanation(
                analysis_id=analysis_id,
                user_id=user_id,
                status=explanation.status.value,
                summary=explanation.summary,
                recommendations=explanation.recommendations,
            ),
            "update_explanation",
        )
        if updated is None:
            raise NotFoundError("Analysis not found.")

        return ExplanationRetryResponse(explanation=explanation)

    def upsert_feedback(
        self,
        user_id: UUID,
        analysis_id: UUID,
        payload: FeedbackUpsertRequest,
    ) -> FeedbackSchema:
        existing = self._run_db(
            lambda: self._repo.get_by_id_for_user(analysis_id, user_id),
            "get_by_id_for_user",
        )
        if existing is None:
            raise NotFoundError("Analysis not found.")

        row = self._run_db(
            lambda: self._repo.upsert_feedback(
                analysis_id=analysis_id,
                user_id=user_id,
                is_correct=payload.is_correct,
                comment=payload.comment,
            ),
            "upsert_feedback",
        )
        return FeedbackSchema(
            is_correct=bool(row["is_correct"]),
            comment=row.get("comment"),
            updated_at=row["updated_at"],
        )
