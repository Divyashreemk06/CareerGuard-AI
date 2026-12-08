from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import build_error_payload, register_exception_handlers
from app.services.chatbot_service import ChatbotService
from app.services.explanation_service import ExplanationService
from app.services.ml_service import MLService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    ml_service = MLService(
        model_path=settings.resolved_model_path,
        threshold_path=settings.resolved_model_threshold_path,
        metadata_path=settings.resolved_model_metadata_path,
    )
    ml_service.load()
    app.state.ml_service = ml_service
    app.state.explanation_service = ExplanationService(
        daily_retry_limit=settings.explanation_retry_limit
    )
    app.state.chatbot_service = ChatbotService(
        rate_limit_per_minute=settings.chatbot_rate_limit_per_minute
    )
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = settings or get_settings()
    is_production = cfg.environment.strip().lower() == "production"

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        lifespan=lifespan,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )
    app.state.settings = cfg
    app.state.pipecat_sessions = {}
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings

    # Catch unexpected exceptions inside CORSMiddleware so 500 responses keep CORS headers
    # instead of being dropped by Starlette's outer ServerErrorMiddleware.
    @app.middleware("http")
    async def preserve_cors_on_unhandled_errors(request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception as exc:
            logging.getLogger(__name__).exception(
                "Unhandled server exception: %s", type(exc).__name__
            )
            response = JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content=build_error_payload(
                    "INTERNAL_ERROR",
                    "An unexpected internal error occurred.",
                ),
            )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=cfg.api_v1_prefix)
    return app


app = create_app()
