import json
import logging
import re
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
import httpx

from app.core.config import Settings
from app.core.security import AuthenticatedUser, get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/voice", tags=["Voice Assistant"])

_VOICE_START_TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=15.0, pool=15.0)
_VOICE_SIGNALING_TIMEOUT = httpx.Timeout(connect=15.0, read=45.0, write=15.0, pool=15.0)

_DEFAULT_STUN_SERVER: dict[str, Any] = {"urls": ["stun:stun.l.google.com:19302"]}
_ICE_SCHEME_RE = re.compile(r"^(stuns?|turns?):(?://)?(.*)$", re.IGNORECASE)
_ICE_PORT_RE = re.compile(r"^(\d+)$")
_IPV6_AUTHORITY_RE = re.compile(r"^\[([0-9a-fA-F:]+)\](?::(.*))?$")


def _strip_wrapping_quotes(value: str) -> str:
    text = value.strip()
    while len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1].strip()
    return text


def normalize_ice_url(raw_url: Any) -> str | None:
    """Normalize and validate STUN/TURN URIs so browser RTCPeerConnection never receives invalid ports."""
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

    authority = authority_part.strip().rstrip("/")
    if not authority:
        return None
    if "@" in authority:
        authority = authority.split("@", 1)[1].strip()
        if not authority:
            return None

    port: str | None = None
    ipv6_match = _IPV6_AUTHORITY_RE.match(authority)
    if ipv6_match:
        host = f"[{ipv6_match.group(1)}]"
        if ipv6_match.group(2) is not None:
            port = ipv6_match.group(2).strip()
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
            if not _ICE_PORT_RE.match(port):
                return None
            port_num = int(port)
            if port_num < 1 or port_num > 65535:
                return None
            port = str(port_num)

    normalized_query = ""
    if query.strip() and scheme in ("turn", "turns"):
        params = parse_qs(query.strip(), keep_blank_values=False)
        transports = [t.strip().rstrip("/").lower() for t in params.get("transport", []) if t.strip()]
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


def sanitize_ice_servers(raw_servers: Any) -> list[dict[str, Any]]:
    """Parse and sanitize ICE server entries while preserving valid credentials."""
    if not raw_servers:
        return []

    parsed: Any = raw_servers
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
            if isinstance(decoded, str):
                try:
                    decoded = json.loads(_strip_wrapping_quotes(decoded))
                except json.JSONDecodeError:
                    decoded = None
            parsed = decoded if decoded is not None else [i.strip() for i in text.split(",") if i.strip()]
        else:
            parsed = [i.strip() for i in text.split(",") if i.strip()]

    if isinstance(parsed, dict):
        entries: list[Any] = [parsed]
    elif isinstance(parsed, (list, tuple)):
        entries = list(parsed)
    else:
        return []

    cleaned: list[dict[str, Any]] = []
    for entry in entries:
        if isinstance(entry, str):
            raw_urls: Any = [u.strip() for u in entry.split(",") if u.strip()] if "," in entry else entry
            entry_dict: dict[str, Any] = {"urls": raw_urls}
        elif isinstance(entry, dict):
            entry_dict = dict(entry)
        else:
            continue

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
            continue

        valid_urls = [u for u in (normalize_ice_url(item) for item in url_candidates) if u]
        if not valid_urls:
            continue

        item_out: dict[str, Any] = {
            "urls": valid_urls[0] if isinstance(raw_urls, str) and len(valid_urls) == 1 else valid_urls
        }
        if any(url.startswith(("turn:", "turns:")) for url in valid_urls):
            username = entry_dict.get("username")
            credential = entry_dict.get("credential")
            if isinstance(username, str) and username.strip():
                item_out["username"] = username.strip()
            if isinstance(credential, str) and credential.strip():
                item_out["credential"] = credential.strip()
        cleaned.append(item_out)
    return cleaned


def _sanitize_start_response_ice_config(
    data: dict[str, Any], payload: dict[str, Any], settings: Any
) -> dict[str, Any]:
    raw_ice_config = data.get("iceConfig")
    fallback_ice = sanitize_ice_servers(getattr(settings, "pipecat_ice_servers", ""))

    if isinstance(raw_ice_config, dict) and "iceServers" in raw_ice_config:
        raw_servers = raw_ice_config.get("iceServers")
        cleaned_servers = sanitize_ice_servers(raw_servers)
        if isinstance(raw_servers, list) and len(cleaned_servers) < len(raw_servers):
            logger.warning(
                "Filtered %d invalid ICE server entry/entries from upstream voice start response.",
                len(raw_servers) - len(cleaned_servers),
            )
        if not cleaned_servers:
            if fallback_ice:
                cleaned_servers = fallback_ice
            elif payload.get("enableDefaultIceServers", True):
                cleaned_servers = [dict(_DEFAULT_STUN_SERVER)]
        data["iceConfig"] = {**raw_ice_config, "iceServers": cleaned_servers}
    elif fallback_ice and (raw_ice_config is None or raw_ice_config == {}):
        data["iceConfig"] = {"iceServers": fallback_ice}

    return data


def _pipecat_base_url(request: Request) -> str:
    cleaned = Settings._clean_url_value(str(request.app.state.settings.pipecat_base_url))
    return cleaned.removesuffix("/start").rstrip("/")


def _pipecat_headers(
    request: Request, *, content_type: str | None = None
) -> dict[str, str]:
    settings = request.app.state.settings
    token = str(getattr(settings, "pipecat_auth_token", "") or "").strip()
    is_production = str(getattr(settings, "environment", "")).strip().lower() == "production"
    if is_production and not token:
        raise HTTPException(
            status_code=503,
            detail="Voice service authentication is not configured.",
        )

    headers: dict[str, str] = {}
    if content_type:
        headers["Content-Type"] = content_type
    if token:
        headers["X-Voice-Service-Token"] = token
    return headers


@router.post("/start")
async def start_voice_session(
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    raw_body = await request.body()
    if not raw_body.strip():
        raise HTTPException(
            status_code=400,
            detail="Request body must be valid JSON.",
        )

    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(
            status_code=400,
            detail="Invalid JSON request body.",
        )

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=422,
            detail="JSON request body must be an object.",
        )

    base_url = _pipecat_base_url(request)
    upstream_headers = _pipecat_headers(request)

    try:
        async with httpx.AsyncClient(timeout=_VOICE_START_TIMEOUT) as client:
            upstream = await client.post(
                f"{base_url}/start",
                json=payload,
                headers=upstream_headers or None,
            )
    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="Voice service is unavailable.",
        )

    if upstream.is_error:
        raise HTTPException(
            status_code=upstream.status_code,
            detail="Unable to start voice session.",
        )

    try:
        data = upstream.json()
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(
            status_code=502,
            detail="Voice service returned an invalid JSON response.",
        )

    if not isinstance(data, dict):
        raise HTTPException(
            status_code=502,
            detail="Voice service returned an unexpected response format.",
        )

    session_id = data.get("session_id") or data.get("sessionId")
    if not isinstance(session_id, str) or not session_id.strip():
        raise HTTPException(
            status_code=502,
            detail="Voice service returned no session ID.",
        )

    session_id = session_id.strip()

    sessions = getattr(request.app.state, "pipecat_sessions", None)
    if sessions is None:
        sessions = {}
        request.app.state.pipecat_sessions = sessions
    if len(sessions) >= 1000 and session_id not in sessions:
        sessions.pop(next(iter(sessions)))
    sessions[session_id] = str(current_user.id)

    return _sanitize_start_response_ice_config(data, payload, request.app.state.settings)


async def _proxy_voice_signaling(
    session_id: str,
    request: Request,
    current_user: AuthenticatedUser,
) -> Response:
    sessions = getattr(request.app.state, "pipecat_sessions", {})

    if sessions.get(session_id) != str(current_user.id):
        raise HTTPException(status_code=404, detail="Voice session not found.")

    base_url = _pipecat_base_url(request)
    upstream_headers = _pipecat_headers(
        request,
        content_type=request.headers.get("content-type", "application/json"),
    )

    try:
        body = await request.body()

        async with httpx.AsyncClient(timeout=_VOICE_SIGNALING_TIMEOUT) as client:
            upstream = await client.request(
                method=request.method,
                url=f"{base_url}/sessions/{session_id}/api/offer",
                content=body,
                headers=upstream_headers,
            )

        if upstream.status_code == 404:
            sessions.pop(session_id, None)
            logger.warning(
                "Upstream voice service returned 404 for session %s (%s); evicted stale session.",
                session_id,
                request.method,
            )
            raise HTTPException(
                status_code=404,
                detail="Voice session expired or not found on the voice service.",
            )

        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            media_type=upstream.headers.get("content-type"),
        )

    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="Voice service is unavailable.",
        )


@router.post("/sessions/{session_id}/api/offer")
async def create_voice_offer(
    session_id: str,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    return await _proxy_voice_signaling(session_id, request, current_user)


@router.patch("/sessions/{session_id}/api/offer")
async def patch_voice_ice_candidates(
    session_id: str,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    return await _proxy_voice_signaling(session_id, request, current_user)


@router.delete("/sessions/{session_id}", status_code=204)
async def terminate_voice_session(
    session_id: str,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    sessions = getattr(request.app.state, "pipecat_sessions", {})
    if sessions.get(session_id) != str(current_user.id):
        raise HTTPException(status_code=404, detail="Voice session not found.")
    sessions.pop(session_id, None)
    return Response(status_code=204)
