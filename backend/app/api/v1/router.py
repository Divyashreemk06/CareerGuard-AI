from fastapi import APIRouter

from app.api.v1 import (
    admin,
    analyses,
    chatbot,
    dashboard,
    health,
    me,
    model,
    notifications,
    reports,
    resume,
    settings,
    voice,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(model.router)
api_v1_router.include_router(me.router)
api_v1_router.include_router(resume.router)
api_v1_router.include_router(settings.router)
api_v1_router.include_router(notifications.router)
api_v1_router.include_router(analyses.router)
api_v1_router.include_router(reports.router)
api_v1_router.include_router(dashboard.router)
api_v1_router.include_router(admin.router)
api_v1_router.include_router(chatbot.router)
api_v1_router.include_router(voice.router)