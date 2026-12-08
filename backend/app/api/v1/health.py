from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.api.deps import get_ml_service
from app.schemas.health import HealthResponse
from app.services.ml_service import MLService

router = APIRouter(tags=["System"])


@router.get("/health", response_model=HealthResponse)
def health_check(ml_service: MLService = Depends(get_ml_service)) -> HealthResponse:
    """Check service liveness and ML model readiness (API_CONTRACT.md §3.1)."""
    loaded = ml_service.is_loaded
    return HealthResponse(
        status="ok" if loaded else "degraded",
        model_loaded=loaded,
        time=datetime.now(timezone.utc),
    )
