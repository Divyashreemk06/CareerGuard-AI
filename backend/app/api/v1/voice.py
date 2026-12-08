import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
import httpx

from app.core.security import AuthenticatedUser, get_current_user

router = APIRouter(prefix="/voice", tags=["Voice Assistant"])


def _pipecat_base_url(request: Request) -> str:
    return str(request.app.state.settings.pipecat_base_url).strip().rstrip("/")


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
        async with httpx.AsyncClient(timeout=30.0) as client:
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

    return data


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

        async with httpx.AsyncClient(timeout=30.0) as client:
            upstream = await client.request(
                method=request.method,
                url=f"{base_url}/sessions/{session_id}/api/offer",
                content=body,
                headers=upstream_headers,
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
