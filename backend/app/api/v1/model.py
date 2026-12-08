from fastapi import APIRouter, Depends

from app.api.deps import get_ml_service
from app.schemas.health import ModelInfoResponse
from app.services.ml_service import MLService

router = APIRouter(prefix="/model", tags=["Model"])


@router.get("/info", response_model=ModelInfoResponse)
def get_model_info(ml_service: MLService = Depends(get_ml_service)) -> ModelInfoResponse:
    """Return metadata of the active ML model (API_CONTRACT.md §3.2)."""
    return ml_service.get_model_info()
