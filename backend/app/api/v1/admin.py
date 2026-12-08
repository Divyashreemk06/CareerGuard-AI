from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_dashboard_service, get_report_service
from app.core.security import AuthenticatedUser, require_admin
from app.schemas.common import PaginatedResponse, ReportReason, ReportStatus
from app.schemas.dashboard import AdminStatsResponse
from app.schemas.report import AdminReportResponse, AdminReportUpdateRequest
from app.services.dashboard_service import DashboardService
from app.services.report_service import ReportService

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/reports", response_model=PaginatedResponse[AdminReportResponse])
def list_admin_reports(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    status_filter: ReportStatus | None = Query(default=None, alias="status"),
    reason: ReportReason | None = Query(default=None),
    _admin: AuthenticatedUser = Depends(require_admin),
    report_service: ReportService = Depends(get_report_service),
) -> PaginatedResponse[AdminReportResponse]:
    """List reports across all users for admin review (API_CONTRACT.md §3.15)."""
    return report_service.list_admin_reports(
        page=page,
        page_size=page_size,
        status=status_filter,
        reason=reason,
    )


@router.patch("/reports/{report_id}", response_model=AdminReportResponse)
def update_admin_report(
    report_id: UUID,
    payload: AdminReportUpdateRequest,
    admin: AuthenticatedUser = Depends(require_admin),
    report_service: ReportService = Depends(get_report_service),
) -> AdminReportResponse:
    """Update review status and admin notes for a report (API_CONTRACT.md §3.16)."""
    return report_service.update_admin_report(admin.id, report_id, payload)


@router.get("/stats", response_model=AdminStatsResponse)
def get_admin_stats(
    _admin: AuthenticatedUser = Depends(require_admin),
    dashboard_service: DashboardService = Depends(get_dashboard_service),
) -> AdminStatsResponse:
    """Return system-wide aggregate statistics (API_CONTRACT.md §3.17)."""
    return dashboard_service.get_admin_stats()
