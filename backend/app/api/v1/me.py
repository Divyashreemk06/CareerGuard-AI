from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_profile_service
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.profile import AccountDeleteRequest, ProfileResponse, ProfileUpdateRequest
from app.services.profile_service import ProfileService

router = APIRouter(tags=["Profile"])


@router.get("/me", response_model=ProfileResponse)
def get_me(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ProfileResponse:
    """Return the authenticated user's profile (API_CONTRACT.md §3.3)."""
    return ProfileService.to_response(current_user)


@router.patch("/me", response_model=ProfileResponse)
def update_me(
    payload: ProfileUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    profile_service: ProfileService = Depends(get_profile_service),
) -> ProfileResponse:
    """Update editable profile fields for the authenticated user (API_CONTRACT.md §3.4)."""
    return profile_service.update_profile(current_user, payload)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(
    payload: AccountDeleteRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    profile_service: ProfileService = Depends(get_profile_service),
) -> Response:
    """Permanently delete the authenticated user's account and associated data."""
    _ = payload
    profile_service.delete_account(current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
