from datetime import date
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile, status

from app.api.deps import get_analysis_service, get_notification_service
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, BadRequestError
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisResponse,
    AnalysisSummaryResponse,
    ExplanationRetryResponse,
    ExtractedPostingFieldsSchema,
    FeedbackSchema,
    FeedbackUpsertRequest,
    PostingDocumentExtractResponse,
)
from app.schemas.common import PaginatedResponse, PostingType, RiskLevel
from app.schemas.notification import NotificationCategory
from app.services.analysis_service import AnalysisService
from app.services.notification_service import NotificationService
from app.services.resume_service import extract_posting_document_fields, extract_posting_document_text

router = APIRouter(prefix="/analyses", tags=["Analyses"])


@router.post("/extract-document", response_model=PostingDocumentExtractResponse)
async def extract_posting_document(
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> PostingDocumentExtractResponse:
    """Statelessly extract job posting text from an uploaded PDF, DOCX, or TXT file."""
    del current_user  # Verified via dependency
    max_bytes = settings.resume_max_size_bytes
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Posting document validation failed.",
            details=[{"field": "file", "message": "File exceeds the maximum allowed size of 5 MB."}],
        )

    file_name, file_type, extracted_text, extraction_status, extraction_note = (
        extract_posting_document_text(
            raw_filename=file.filename,
            declared_content_type=file.content_type,
            content=content,
            max_size_bytes=max_bytes,
            max_chars=10_000,
        )
    )
    extracted_fields_data = (
        extract_posting_document_fields(extracted_text) if extracted_text else None
    )
    return PostingDocumentExtractResponse(
        file_name=file_name,
        file_type=file_type,
        extraction_status=extraction_status.value,
        extraction_note=extraction_note,
        extracted_text=extracted_text,
        extracted_fields=(
            ExtractedPostingFieldsSchema(**extracted_fields_data)
            if extracted_fields_data
            else None
        ),
    )


@router.post("", response_model=AnalysisResponse, status_code=status.HTTP_201_CREATED)
def create_analysis(
    payload: AnalysisCreateRequest,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(get_current_user),
    analysis_service: AnalysisService = Depends(get_analysis_service),
    notification_service: NotificationService = Depends(get_notification_service),
) -> AnalysisResponse:
    """Run posting analysis and persist the result (API_CONTRACT.md §3.5)."""
    result = analysis_service.create_analysis(current_user.id, payload)
    if result.risk_level == RiskLevel.HIGH:
        try:
            notification_service.dispatch_event(
                current_user,
                category=NotificationCategory.JOB_ANALYSIS,
                dedupe_key=f"job_high_risk:{result.id}",
                title=f"High-Risk Job Alert: {result.job_title[:120]}",
                message=(
                    f"CareerGuard AI flagged '{result.job_title}' as HIGH RISK "
                    f"({round(result.ml_result.fake_probability * 100)}% fraud probability, "
                    f"{len(result.red_flags)} red flag(s)). Review precautions before applying."
                ),
                background_tasks=background_tasks,
                metadata={"analysis_id": str(result.id), "risk_level": result.risk_level.value},
            )
        except Exception:
            pass
    return result


@router.get("", response_model=PaginatedResponse[AnalysisSummaryResponse])
def list_analyses(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    risk_level: RiskLevel | None = Query(default=None),
    posting_type: PostingType | None = Query(default=None),
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    current_user: AuthenticatedUser = Depends(get_current_user),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> PaginatedResponse[AnalysisSummaryResponse]:
    """List the authenticated user's analyses with pagination and filters (API_CONTRACT.md §3.6)."""
    if from_date and to_date and to_date < from_date:
        raise BadRequestError("'to_date' must be greater than or equal to 'from_date'.")
    return analysis_service.list_analyses(
        user_id=current_user.id,
        page=page,
        page_size=page_size,
        risk_level=risk_level,
        posting_type=posting_type,
        from_date=from_date,
        to_date=to_date,
        search=search,
    )


@router.get("/{analysis_id}", response_model=AnalysisResponse)
def get_analysis(
    analysis_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisResponse:
    """Retrieve a single analysis owned by the current user (API_CONTRACT.md §3.7)."""
    return analysis_service.get_analysis(current_user.id, analysis_id)


@router.delete("/{analysis_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_analysis(
    analysis_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> Response:
    """Delete an analysis owned by the current user (API_CONTRACT.md §3.8)."""
    analysis_service.delete_analysis(current_user.id, analysis_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{analysis_id}/explanation", response_model=ExplanationRetryResponse)
def retry_explanation(
    analysis_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> ExplanationRetryResponse:
    """Retry explanation generation for a failed or skipped analysis (API_CONTRACT.md §3.9)."""
    return analysis_service.retry_explanation(current_user.id, analysis_id)


@router.put("/{analysis_id}/feedback", response_model=FeedbackSchema)
def upsert_feedback(
    analysis_id: UUID,
    payload: FeedbackUpsertRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> FeedbackSchema:
    """Create or replace feedback on an owned analysis (API_CONTRACT.md §3.10)."""
    return analysis_service.upsert_feedback(current_user.id, analysis_id, payload)
