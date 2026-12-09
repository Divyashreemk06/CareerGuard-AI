from functools import lru_cache
import json
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE_PATH = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and backend/.env."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "CareerGuard AI API"
    app_version: str = "1.0.0"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"

    # CORS
    cors_allowed_origins: str = "http://localhost:5173"
        
    # Pipecat Voice Assistant
    pipecat_base_url: str = "http://127.0.0.1:7860"
    pipecat_auth_token: str = ""
    pipecat_ice_servers: str = ""

    # Supabase
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwks_url: str = ""

    # Machine Learning model paths
    model_path: str = "../ml_models/final_svm_model.pkl"
    model_threshold_path: str = "../ml_models/decision_threshold.pkl"
    model_metadata_path: str = "../ml_models/model_metadata.json"

    # Risk thresholds (PROJECT_SPEC.md §7)
    risk_threshold_medium: float = Field(default=0.40, ge=0.0, le=1.0)
    risk_threshold_high: float = Field(default=0.70, ge=0.0, le=1.0)

    # Daily limits (PROJECT_SPEC.md §9, API_CONTRACT.md §4)
    daily_analysis_limit: int = Field(default=20, ge=1)
    daily_report_limit: int = Field(default=10, ge=1)
    explanation_retry_limit: int = Field(default=5, ge=1)
    chatbot_rate_limit_per_minute: int = Field(default=30, ge=1)

    # Resume Storage (private Supabase bucket)
    resume_bucket_name: str = "user-resumes"
    resume_max_size_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)

    # Gemini (optional explanation / resume skill enhancement)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = Field(default=15.0, gt=0.0)
    gemini_max_retries: int = Field(default=1, ge=0)

    # Notification Email Provider (backend-only credentials; Resend or SMTP)
    resend_api_key: str = ""
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    notification_from_email: str = ""
    notification_from_name: str = "CareerGuard AI"
    notification_timeout_seconds: float = Field(default=10.0, gt=0.0)

    @model_validator(mode="after")
    def validate_thresholds(self) -> "Settings":
        if self.risk_threshold_medium >= self.risk_threshold_high:
            raise ValueError(
                "RISK_THRESHOLD_MEDIUM must be strictly less than RISK_THRESHOLD_HIGH."
            )
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated or JSON-array CORS origins into a clean list."""
        raw = self.cors_allowed_origins.strip()
        if not raw:
            return []
        if raw.startswith("["):
            parsed = json.loads(raw)
            return [str(origin).strip().rstrip("/") for origin in parsed if str(origin).strip()]
        return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]

    @property
    def resolved_model_path(self) -> Path:
        path = Path(self.model_path)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def resolved_model_threshold_path(self) -> Path:
        path = Path(self.model_threshold_path)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def resolved_model_metadata_path(self) -> Path:
        path = Path(self.model_metadata_path)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @staticmethod
    def _clean_url_value(raw: str) -> str:
        return raw.strip().strip("\"'").strip().rstrip("/")

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self._clean_url_value(self.supabase_url) and self.supabase_service_role_key.strip())

    @property
    def effective_jwks_url(self) -> str:
        explicit = self._clean_url_value(self.supabase_jwks_url)
        if explicit:
            return explicit
        base = self._clean_url_value(self.supabase_url)
        if base.endswith("/auth/v1"):
            return f"{base}/.well-known/jwks.json"
        if base:
            return f"{base}/auth/v1/.well-known/jwks.json"
        return ""

    @property
    def expected_jwt_issuer(self) -> str:
        base = self._clean_url_value(self.supabase_url)
        if base:
            if base.endswith("/auth/v1"):
                return base
            return f"{base}/auth/v1"
        jwks = self._clean_url_value(self.supabase_jwks_url)
        if jwks.endswith("/.well-known/jwks.json"):
            return jwks.removesuffix("/.well-known/jwks.json")
        return ""

    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def email_provider_name(self) -> str | None:
        if self.resend_api_key.strip() and self.notification_from_email.strip():
            return "resend"
        if self.smtp_host.strip() and self.notification_from_email.strip():
            return "smtp"
        return None

    @property
    def is_notification_delivery_configured(self) -> bool:
        return self.email_provider_name is not None


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
