from functools import lru_cache

from supabase import Client, ClientOptions, create_client

from app.core.config import Settings, get_settings
from app.core.exceptions import InternalServerError


@lru_cache(maxsize=1)
def _build_supabase_client(url: str, service_role_key: str) -> Client:
    """Create a cached Supabase service-role client."""
    options = ClientOptions(
        auto_refresh_token=False,
        persist_session=False,
    )
    return create_client(url, service_role_key, options=options)


def get_supabase_client(settings: Settings | None = None) -> Client:
    """Return the configured Supabase service-role client or fail explicitly."""
    cfg = settings or get_settings()
    if not cfg.is_supabase_configured:
        raise InternalServerError(
            "Supabase is not configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env."
        )
    return _build_supabase_client(
        cfg.supabase_url.strip(),
        cfg.supabase_service_role_key.strip(),
    )
