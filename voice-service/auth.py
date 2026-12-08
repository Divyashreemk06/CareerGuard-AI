"""Shared-secret ASGI authentication and startup validation for CareerGuard Pipecat service."""

from collections.abc import Mapping
import hmac
import json
import os
from typing import Any

VOICE_AUTH_HEADER = b"x-voice-service-token"
_UNAUTHENTICATED_HEALTH_PATHS = frozenset({"/health"})


def validate_voice_startup_env(environ: Mapping[str, str] | None = None) -> str | None:
    """Validate required Gemini Live credentials and backend-to-voice auth config.

    Fails closed when ``VOICE_SERVICE_AUTH_TOKEN`` is unset unless both
    ``ENVIRONMENT=development`` and ``VOICE_ALLOW_UNAUTHENTICATED=true`` are explicitly set.
    """
    env = os.environ if environ is None else environ

    if not str(env.get("GOOGLE_API_KEY", "")).strip():
        raise RuntimeError(
            "GOOGLE_API_KEY is required to start the CareerGuard Pipecat Gemini Live service."
        )

    auth_token = str(env.get("VOICE_SERVICE_AUTH_TOKEN", "")).strip()
    allow_unauth = str(env.get("VOICE_ALLOW_UNAUTHENTICATED", "")).strip().lower() == "true"
    environment = str(env.get("ENVIRONMENT", "production")).strip().lower()

    if not auth_token:
        if allow_unauth and environment == "development":
            return None
        raise RuntimeError(
            "VOICE_SERVICE_AUTH_TOKEN is required (fail-closed). "
            "Configure VOICE_SERVICE_AUTH_TOKEN to match backend PIPECAT_AUTH_TOKEN."
        )
    return auth_token


class VoiceServiceAuthMiddleware:
    """Pure ASGI middleware protecting HTTP and WebSocket routes via X-Voice-Service-Token."""

    def __init__(self, app: Any, auth_token: str | None) -> None:
        self.app = app
        self._auth_token = auth_token.encode("utf-8") if auth_token else None

    def _is_authorized(self, scope: Mapping[str, Any]) -> bool:
        if self._auth_token is None:
            return True
        for name, value in scope.get("headers") or ():
            if name.lower() == VOICE_AUTH_HEADER:
                return hmac.compare_digest(value.strip(), self._auth_token)
        return False

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        scope_type = scope.get("type")
        if scope_type not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if (
            scope_type == "http"
            and scope.get("method") == "GET"
            and path in _UNAUTHENTICATED_HEALTH_PATHS
        ):
            await self.app(scope, receive, send)
            return

        if not self._is_authorized(scope):
            if scope_type == "websocket":
                await send({"type": "websocket.close", "code": 4003})
                return

            body = json.dumps({"detail": "Unauthorized voice service request."}).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)


def register_health_route(app: Any) -> None:
    """Register a lightweight unauthenticated /health endpoint for Render health checks."""
    existing_paths = {getattr(route, "path", None) for route in getattr(app, "routes", [])}
    if "/health" in existing_paths:
        return

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "careerguard-voice"}


def configure_runner_security(runner_module: Any, auth_token: str | None) -> None:
    """Register /health and install VoiceServiceAuthMiddleware outermost on Pipecat's app."""
    register_health_route(runner_module.app)

    original_configure = runner_module._configure_server_app

    def _secured_configure(args: Any) -> None:
        original_configure(args)
        runner_module.app.add_middleware(VoiceServiceAuthMiddleware, auth_token=auth_token)

    runner_module._configure_server_app = _secured_configure
