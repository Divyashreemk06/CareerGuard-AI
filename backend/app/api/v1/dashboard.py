from fastapi import APIRouter, Depends

from app.api.deps import get_dashboard_service
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.dashboard import DashboardSummaryResponse
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    current_user: AuthenticatedUser = Depends(get_current_user),
    dashboard_service: DashboardService = Depends(get_dashboard_service),
) -> DashboardSummaryResponse:
    """Return personal summary statistics and recent analyses (API_CONTRACT.md §3.14)."""
    return dashboard_service.get_user_summary(current_user.id)
