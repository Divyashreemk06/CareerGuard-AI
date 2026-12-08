import threading

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.db.repositories import (
    AnalysisRepository,
    NotificationRepository,
    ProfileRepository,
    ReportRepository,
    ResumeRepository,
)
from app.db.supabase_client import get_supabase_client
from app.services.analysis_service import AnalysisService
from app.services.chatbot_service import ChatbotService
from app.services.dashboard_service import DashboardService
from app.services.explanation_service import ExplanationService
from app.services.ml_service import MLService
from app.services.notification_service import NotificationService
from app.services.profile_service import ProfileService
from app.services.report_service import ReportService
from app.services.resume_service import ResumeService
from app.services.rules_service import RulesService
from app.services.settings_service import SettingsService


_EXPLANATION_SERVICE_LOCK = threading.Lock()
_CHATBOT_SERVICE_LOCK = threading.Lock()


def get_ml_service(request: Request) -> MLService:
    return request.app.state.ml_service


def get_explanation_service(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> ExplanationService:
    service = getattr(request.app.state, "explanation_service", None)
    if service is None:
        with _EXPLANATION_SERVICE_LOCK:
            service = getattr(request.app.state, "explanation_service", None)
            if service is None:
                service = ExplanationService(
                    daily_retry_limit=settings.explanation_retry_limit
                )
                request.app.state.explanation_service = service
    return service


def get_chatbot_service(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> ChatbotService:
    service = getattr(request.app.state, "chatbot_service", None)
    if service is None:
        with _CHATBOT_SERVICE_LOCK:
            service = getattr(request.app.state, "chatbot_service", None)
            if service is None:
                service = ChatbotService(
                    rate_limit_per_minute=settings.chatbot_rate_limit_per_minute
                )
                request.app.state.chatbot_service = service
    return service


def get_profile_service(settings: Settings = Depends(get_settings)) -> ProfileService:
    client_factory = lambda: get_supabase_client(settings)
    return ProfileService(
        ProfileRepository(client_factory),
        resume_repo=ResumeRepository(client_factory),
        resume_bucket=settings.resume_bucket_name,
    )


def get_resume_service(settings: Settings = Depends(get_settings)) -> ResumeService:
    return ResumeService(
        repo=ResumeRepository(lambda: get_supabase_client(settings)),
        bucket_name=settings.resume_bucket_name,
        max_size_bytes=settings.resume_max_size_bytes,
        settings=settings,
    )


def get_settings_service(settings: Settings = Depends(get_settings)) -> SettingsService:
    return SettingsService(
        ProfileRepository(lambda: get_supabase_client(settings)),
        settings=settings,
    )


def get_notification_service(
    settings: Settings = Depends(get_settings),
) -> NotificationService:
    return NotificationService(
        NotificationRepository(lambda: get_supabase_client(settings)),
        settings=settings,
    )


def get_analysis_service(
    ml_service: MLService = Depends(get_ml_service),
    explanation_service: ExplanationService = Depends(get_explanation_service),
    settings: Settings = Depends(get_settings),
) -> AnalysisService:
    client_factory = lambda: get_supabase_client(settings)
    return AnalysisService(
        repo=AnalysisRepository(client_factory),
        ml_service=ml_service,
        rules_service=RulesService(),
        settings=settings,
        explanation_service=explanation_service,
    )


def get_report_service(settings: Settings = Depends(get_settings)) -> ReportService:
    client_factory = lambda: get_supabase_client(settings)
    return ReportService(
        report_repo=ReportRepository(client_factory),
        analysis_repo=AnalysisRepository(client_factory),
        settings=settings,
    )


def get_dashboard_service(settings: Settings = Depends(get_settings)) -> DashboardService:
    client_factory = lambda: get_supabase_client(settings)
    return DashboardService(
        profile_repo=ProfileRepository(client_factory),
        analysis_repo=AnalysisRepository(client_factory),
        report_repo=ReportRepository(client_factory),
    )
