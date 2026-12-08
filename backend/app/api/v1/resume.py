from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, Response, UploadFile, status

from app.api.deps import get_notification_service, get_resume_service
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.notification import NotificationCategory
from app.schemas.resume import (
    ParsedResumeSchema,
    ResumeResponse,
    ResumeSkillsExtractRequest,
    ResumeSkillsResponse,
    ResumeSkillsUpdateRequest,
)
from app.services.notification_service import NotificationService
from app.services.resume_service import ResumeService

router = APIRouter(prefix="/resume", tags=["Resume"])


def _include_redaction_reminders(user: AuthenticatedUser) -> bool:
    prefs = (user.profile or {}).get("resume_preferences")
    if isinstance(prefs, dict) and isinstance(prefs.get("include_redaction_reminders"), bool):
        return prefs["include_redaction_reminders"]
    return True


@router.post("/upload", response_model=ResumeResponse, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(get_current_user),
    resume_service: ResumeService = Depends(get_resume_service),
    notification_service: NotificationService = Depends(get_notification_service),
    settings: Settings = Depends(get_settings),
) -> ResumeResponse:
    """Upload or replace the authenticated user's PDF or DOCX resume."""
    max_bytes = settings.resume_max_size_bytes
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Resume file validation failed.",
            details=[{"field": "file", "message": "File exceeds the maximum allowed size of 5 MB."}],
        )

    result = resume_service.upload_resume(
        user_id=current_user.id,
        raw_filename=file.filename,
        declared_content_type=file.content_type,
        content=content,
        include_redaction_reminders=_include_redaction_reminders(current_user),
    )
    try:
        notification_service.dispatch_event(
            current_user,
            category=NotificationCategory.RESUME_ACTIVITY,
            dedupe_key=f"resume_upload:{result.id}:{int(result.updated_at.timestamp())}",
            title="Resume Uploaded",
            message=f"Your resume ({result.file_name}) was stored securely in your private bucket.",
            background_tasks=background_tasks,
            metadata={"event": "upload", "resume_id": str(result.id)},
        )
    except Exception:
        pass
    return result


@router.get("", response_model=ResumeResponse | None)
def get_resume(
    current_user: AuthenticatedUser = Depends(get_current_user),
    resume_service: ResumeService = Depends(get_resume_service),
) -> ResumeResponse | None:
    """Return metadata for the authenticated user's uploaded resume, or null if none exists."""
    return resume_service.get_resume(
        current_user.id,
        include_redaction_reminders=_include_redaction_reminders(current_user),
    )


@router.get("/parsed", response_model=ParsedResumeSchema)
def get_parsed_resume(
    current_user: AuthenticatedUser = Depends(get_current_user),
    resume_service: ResumeService = Depends(get_resume_service),
) -> ParsedResumeSchema:
    """Return structured parsed resume sections and profile autofill mapping for the current user."""
    return resume_service.get_parsed_resume(current_user.id)


@router.get("/skills", response_model=ResumeSkillsResponse)
def get_resume_skills(
    current_user: AuthenticatedUser = Depends(get_current_user),
    resume_service: ResumeService = Depends(get_resume_service),
) -> ResumeSkillsResponse:
    """Return saved or deterministic resume skills for the authenticated user."""
    return resume_service.get_resume_skills(current_user.id)


@router.post("/skills/extract", response_model=ResumeSkillsResponse)
def extract_resume_skills(
    background_tasks: BackgroundTasks,
    payload: ResumeSkillsExtractRequest | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
    resume_service: ResumeService = Depends(get_resume_service),
    notification_service: NotificationService = Depends(get_notification_service),
) -> ResumeSkillsResponse:
    """Download the user's private resume from Supabase Storage and extract grounded skills."""
    use_gemini = bool(payload.use_gemini) if payload else False
    result = resume_service.extract_resume_skills(current_user.id, use_gemini=use_gemini)
    try:
        ts = int(result.updated_at.timestamp()) if result.updated_at else 0
        notification_service.dispatch_event(
            current_user,
            category=NotificationCategory.RESUME_ACTIVITY,
            dedupe_key=f"resume_skills_extract:{result.resume_id}:{ts}",
            title="Resume Skills Extracted",
            message=f"Skills extraction completed for your private resume ({result.file_name}).",
            background_tasks=background_tasks,
            metadata={"event": "skills_extract", "resume_id": str(result.resume_id)},
        )
    except Exception:
        pass
    return result


@router.put("/skills", response_model=ResumeSkillsResponse)
def update_resume_skills(
    payload: ResumeSkillsUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    resume_service: ResumeService = Depends(get_resume_service),
) -> ResumeSkillsResponse:
    """Save user-reviewed and manually corrected resume skills."""
    return resume_service.update_resume_skills(current_user.id, payload)


@router.get("/download")
def download_resume(
    current_user: AuthenticatedUser = Depends(get_current_user),
    resume_service: ResumeService = Depends(get_resume_service),
) -> Response:
    """Stream the authenticated user's private resume file securely."""
    data, file_name, mime_type = resume_service.download_resume(current_user.id)
    safe_header_name = file_name.replace('"', "")
    return Response(
        content=data,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_header_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(get_current_user),
    resume_service: ResumeService = Depends(get_resume_service),
    notification_service: NotificationService = Depends(get_notification_service),
) -> Response:
    """Delete the authenticated user's resume metadata and private storage file."""
    resume_service.delete_resume(current_user.id)
    try:
        notification_service.dispatch_event(
            current_user,
            category=NotificationCategory.RESUME_ACTIVITY,
            dedupe_key=f"resume_delete:{current_user.id}:{int(datetime.now(timezone.utc).timestamp())}",
            title="Resume Removed",
            message="Your stored resume file and metadata were deleted from your private account.",
            background_tasks=background_tasks,
            metadata={"event": "delete"},
        )
    except Exception:
        pass
    return Response(status_code=status.HTTP_204_NO_CONTENT)
