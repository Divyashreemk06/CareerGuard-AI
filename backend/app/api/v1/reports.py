from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_report_service
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.common import PaginatedResponse, ReportStatus
from app.schemas.report import ReportCreateRequest, ReportResponse
from app.services.report_service import ReportService

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.post("", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
def create_report(
    payload: ReportCreateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    report_service: ReportService = Depends(get_report_service),
) -> ReportResponse:
    """Submit a report for a suspicious posting (API_CONTRACT.md §3.11)."""
    return report_service.create_report(current_user.id, payload)


@router.get("", response_model=PaginatedResponse[ReportResponse])
def list_reports(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    status_filter: ReportStatus | None = Query(default=None, alias="status"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    report_service: ReportService = Depends(get_report_service),
) -> PaginatedResponse[ReportResponse]:
    """List reports created by the current user (API_CONTRACT.md §3.12)."""
    return report_service.list_user_reports(
        user_id=current_user.id,
        page=page,
        page_size=page_size,
        status=status_filter,
    )


@router.get("/{report_id}", response_model=ReportResponse)
def get_report(
    report_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    report_service: ReportService = Depends(get_report_service),
) -> ReportResponse:
    """Retrieve a single report created by the current user (API_CONTRACT.md §3.13)."""
    return report_service.get_user_report(current_user.id, report_id)
