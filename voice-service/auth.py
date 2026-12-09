"""Shared-secret ASGI authentication and startup validation for CareerGuard Pipecat service."""

from collections.abc import Mapping
import hmac
import json
import logging
import os
import re
import ssl
from typing import Any
from urllib.parse import parse_qs
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

VOICE_AUTH_HEADER = b"x-voice-service-token"
_UNAUTHENTICATED_HEALTH_PATHS = frozenset({"/health"})
_ICE_SCHEME_RE = re.compile(r"^(stuns?|turns?):(?://)?(.*)$", re.IGNORECASE)
_ICE_PORT_RE = re.compile(r"^(\d+)$")
_IPV6_AUTHORITY_RE = re.compile(r"^\[([0-9a-fA-F:]+)\](?::(.*))?$")


def _strip_wrapping_quotes(value: str) -> str:
    text = value.strip()
    while len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1].strip()
    return text


def normalize_ice_url(raw_url: Any) -> str | None:
    """Normalize and validate a STUN/TURN URL for Pipecat/aiortc and browser RTCPeerConnection."""
    if not isinstance(raw_url, str):
        return None

    candidate = _strip_wrapping_quotes(raw_url)
    if not candidate:
        return None

    scheme_match = _ICE_SCHEME_RE.match(candidate)
    if not scheme_match:
        return None

    scheme = scheme_match.group(1).lower()
    remainder = scheme_match.group(2).strip()
    if not remainder:
        return None

    query = ""
    if "?" in remainder:
        authority_part, query = remainder.split("?", 1)
    elif "&transport=" in remainder.lower():
        idx = remainder.lower().find("&transport=")
        authority_part, query = remainder[:idx], remainder[idx + 1 :]
    else:
        authority_part = remainder

    # Strip accidental trailing slashes (e.g., turn:host:443/?transport=tcp -> Invalid port in Chrome)
    authority = authority_part.strip().rstrip("/")
    if not authority:
        return None

    # Remove accidental userinfo@ if present before host (RFC 7065 forbids userinfo in TURN URIs)
    if "@" in authority:
        authority = authority.split("@", 1)[1].strip()
        if not authority:
            return None

    host = ""
    port: str | None = None
    ipv6_match = _IPV6_AUTHORITY_RE.match(authority)
    if ipv6_match:
        host = f"[{ipv6_match.group(1)}]"
        port_raw = ipv6_match.group(2)
        if port_raw is not None:
            port = port_raw.strip()
    elif ":" in authority:
        host_part, port_raw = authority.split(":", 1)
        host = host_part.strip()
        port = port_raw.strip()
    else:
        host = authority.strip()

    if not host or any(ch.isspace() or ch in "\"'<>\\/" for ch in host):
        return None

    if port is not None:
        if port == "":
            port = None
        else:
            port_match = _ICE_PORT_RE.match(port)
            if not port_match:
                return None
            port_num = int(port_match.group(1))
            if port_num < 1 or port_num > 65535:
                return None
            port = str(port_num)

    normalized_query = ""
    if query.strip() and scheme in ("turn", "turns"):
        params = parse_qs(query.strip(), keep_blank_values=False)
        transports = [
            t.strip().rstrip("/").lower() for t in params.get("transport", []) if t.strip()
        ]
        if transports:
            transport = transports[0]
            if scheme == "turn" and transport in ("udp", "tcp"):
                normalized_query = f"?transport={transport}"
            elif scheme == "turns" and transport == "tcp":
                normalized_query = "?transport=tcp"

    base = f"{scheme}:{host}"
    if port is not None:
        base = f"{base}:{port}"
    return f"{base}{normalized_query}"


def _normalize_ice_entry(entry: Any) -> dict[str, Any] | None:
    if isinstance(entry, str):
        raw_urls: Any = [u.strip() for u in entry.split(",") if u.strip()] if "," in entry else entry
        entry_dict: dict[str, Any] = {"urls": raw_urls}
    elif isinstance(entry, dict):
        entry_dict = dict(entry)
    else:
        return None

    raw_urls = entry_dict.get("urls")
    if isinstance(raw_urls, str):
        url_candidates = (
            [u.strip() for u in raw_urls.split(",") if u.strip()]
            if "," in raw_urls
            else [raw_urls]
        )
    elif isinstance(raw_urls, (list, tuple)):
        url_candidates = list(raw_urls)
    else:
        return None

    cleaned_urls = [u for u in (normalize_ice_url(item) for item in url_candidates) if u]
    if not cleaned_urls:
        return None

    normalized: dict[str, Any] = {
        "urls": cleaned_urls[0] if isinstance(raw_urls, str) and len(cleaned_urls) == 1 else cleaned_urls
    }
    is_turn = any(url.startswith(("turn:", "turns:")) for url in cleaned_urls)
    if is_turn:
        username = entry_dict.get("username")
        credential = entry_dict.get("credential")
        if isinstance(username, str) and username.strip():
            normalized["username"] = username.strip()
        if isinstance(credential, str) and credential.strip():
            normalized["credential"] = credential.strip()
    return normalized


def parse_and_normalize_ice_servers(raw_value: Any) -> list[dict[str, Any]]:
    """Parse PIPECAT_ICE_SERVERS (JSON array, JSON object, quoted JSON, or CSV) and sanitize URLs/ports."""
    if not raw_value:
        return []

    parsed: Any = raw_value
    if isinstance(parsed, str):
        text = _strip_wrapping_quotes(parsed)
        if not text:
            return []
        if text.startswith("[") or text.startswith("{"):
            try:
                decoded = json.loads(text)
            except json.JSONDecodeError:
                repaired = re.sub(r",\s*([\]}])", r"\1", text)
                try:
                    decoded = json.loads(repaired)
                except json.JSONDecodeError:
                    decoded = None
            if decoded is not None:
                if isinstance(decoded, str):
                    decoded = json.loads(_strip_wrapping_quotes(decoded))
                parsed = decoded
            else:
                logger.warning("Failed to parse PIPECAT_ICE_SERVERS JSON; attempting entry recovery.")
                parsed = [item.strip() for item in text.split(",") if item.strip()]
        else:
            parsed = [item.strip() for item in text.split(",") if item.strip()]

    if isinstance(parsed, dict):
        entries: list[Any] = [parsed]
    elif isinstance(parsed, (list, tuple)):
        entries = list(parsed)
    else:
        return []

    normalized_list: list[dict[str, Any]] = []
    for item in entries:
        if isinstance(item, str) and _strip_wrapping_quotes(item).startswith("{"):
            try:
                item = json.loads(_strip_wrapping_quotes(item))
            except json.JSONDecodeError:
                continue
        clean_entry = _normalize_ice_entry(item)
        if clean_entry is not None:
            normalized_list.append(clean_entry)
    return normalized_list


def _fetch_metered_ice_servers(credentials_url: str) -> list[dict[str, Any]]:
    req = Request(
        credentials_url,
        headers={"User-Agent": "CareerGuard-AI/1.0", "Accept": "application/json"},
    )
    context = ssl.create_default_context()
    with urlopen(req, timeout=5.0, context=context) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return parse_and_normalize_ice_servers(payload)


def resolve_voice_ice_servers(environ: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Resolve and normalize ICE servers from PIPECAT_ICE_SERVERS or Metered env vars."""
    env = os.environ if environ is None else environ

    raw_ice = env.get("PIPECAT_ICE_SERVERS", "")
    if str(raw_ice).strip():
        return parse_and_normalize_ice_servers(str(raw_ice))

    metered_urls = str(env.get("METERED_TURN_URLS", "")).strip()
    if metered_urls:
        username = str(env.get("METERED_TURN_USERNAME", "")).strip()
        credential = str(env.get("METERED_TURN_CREDENTIAL", "")).strip()
        base_entries = parse_and_normalize_ice_servers(metered_urls)
        for entry in base_entries:
            urls = entry["urls"] if isinstance(entry["urls"], list) else [entry["urls"]]
            if any(u.startswith(("turn:", "turns:")) for u in urls):
                if username and "username" not in entry:
                    entry["username"] = username
                if credential and "credential" not in entry:
                    entry["credential"] = credential
        return base_entries

    credentials_url = str(env.get("METERED_TURN_CREDENTIALS_URL", "")).strip()
    if not credentials_url:
        metered_domain = _strip_wrapping_quotes(
            str(env.get("METERED_DOMAIN", "") or env.get("METERED_APP_NAME", ""))
        ).rstrip("/")
        metered_api_key = str(env.get("METERED_API_KEY", "")).strip()
        if metered_domain and metered_api_key:
            host = metered_domain if "." in metered_domain else f"{metered_domain}.metered.live"
            if host.startswith(("https://", "http://")):
                host = host.split("://", 1)[1].rstrip("/")
            credentials_url = f"https://{host}/api/v1/turn/credentials?apiKey={metered_api_key}"

    if credentials_url:
        try:
            return _fetch_metered_ice_servers(credentials_url)
        except Exception as exc:
            logger.warning("Could not fetch Metered TURN credentials (%s).", type(exc).__name__)
    return []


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
