from fastapi import APIRouter, Depends

from app.api.deps import get_settings_service
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.settings import SettingsResponse, SettingsUpdateRequest
from app.services.settings_service import SettingsService

router = APIRouter(tags=["Settings"])


@router.get("/settings", response_model=SettingsResponse)
def get_settings_endpoint(
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings_service: SettingsService = Depends(get_settings_service),
) -> SettingsResponse:
    """Return the authenticated user's persisted workspace settings."""
    return settings_service.get_settings(current_user)


@router.patch("/settings", response_model=SettingsResponse)
def update_settings_endpoint(
    payload: SettingsUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings_service: SettingsService = Depends(get_settings_service),
) -> SettingsResponse:
    """Update persistent workspace settings for the authenticated user."""
    return settings_service.update_settings(current_user, payload)
