from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import httpx

from app.core.config import Settings
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.common import UserRole


def _make_settings(
    tmp_path: Path,
    pipecat_base_url: str = "http://127.0.0.1:7860/",
    pipecat_auth_token: str = "test-voice-shared-secret",
    environment: str = "development",
) -> Settings:
    return Settings(
        environment=environment,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-secret-do-not-forward",
        supabase_jwt_secret="test-jwt-secret-key-with-at-least-32-chars",
        model_path=str(tmp_path / "missing.pkl"),
        model_threshold_path=str(tmp_path / "missing-thr.pkl"),
        pipecat_base_url=pipecat_base_url,
        pipecat_auth_token=pipecat_auth_token,
    )


def _auth_user(user_id: UUID, email: str = "student@example.edu") -> AuthenticatedUser:
    return AuthenticatedUser(
        id=user_id,
        email=email,
        role=UserRole.USER,
        full_name="Test Student",
        college="Test Institute",
        created_at=datetime.now(timezone.utc),
    )


class _FakeAsyncClient:
    def __init__(self, handler) -> None:
        self._handler = handler

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def post(self, url: str, json: Any = None, headers: dict[str, str] | None = None):
        return await self._handler("POST", url, json=json, content=None, headers=headers)

    async def request(
        self,
        method: str,
        url: str,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
    ):
        return await self._handler(method, url, json=None, content=content, headers=headers)


def test_voice_endpoints_require_authentication(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        assert client.post("/api/v1/voice/start", json={}).status_code in (401, 403)
        assert (
            client.post("/api/v1/voice/sessions/sess-1/api/offer", json={"sdp": "x"}).status_code
            in (401, 403)
        )


def test_voice_start_rejects_empty_invalid_and_non_object_json(tmp_path: Path, monkeypatch) -> None:
    called = {"count": 0}

    async def _fail_if_called(*args, **kwargs):
        called["count"] += 1
        raise AssertionError("Upstream Pipecat should not be called on malformed client JSON")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_fail_if_called))

    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_current_user] = lambda: _auth_user(uuid4())

    with TestClient(app) as client:
        empty_res = client.post("/api/v1/voice/start", content=b"")
        assert empty_res.status_code == 400

        bad_json_res = client.post(
            "/api/v1/voice/start",
            content=b"{not-valid-json",
            headers={"Content-Type": "application/json"},
        )
        assert bad_json_res.status_code == 400

        non_dict_res = client.post("/api/v1/voice/start", json=["not", "an", "object"])
        assert non_dict_res.status_code == 422

    assert called["count"] == 0


def test_voice_start_handles_invalid_and_unexpected_pipecat_responses_with_502(
    tmp_path: Path, monkeypatch
) -> None:
    responses: list[httpx.Response] = [
        httpx.Response(200, content=b"<html>not json</html>", headers={"content-type": "text/html"}),
        httpx.Response(200, json=["unexpected", "list"]),
        httpx.Response(200, json={"status": "started"}),  # missing session_id
    ]

    async def _handler(method, url, json=None, content=None, headers=None):
        assert url == "http://127.0.0.1:7860/start"
        return responses.pop(0)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_handler))

    app = create_app(_make_settings(tmp_path, pipecat_base_url="http://127.0.0.1:7860/"))
    app.dependency_overrides[get_current_user] = lambda: _auth_user(uuid4())

    with TestClient(app) as client:
        for _ in range(3):
            res = client.post("/api/v1/voice/start", json={"enableDefaultIceServers": True})
            assert res.status_code == 502


def test_voice_start_accepts_pipecat_camelcase_session_id(tmp_path: Path, monkeypatch) -> None:
    user_id = uuid4()

    async def _handler(method, url, json=None, content=None, headers=None):
        if url.endswith("/start"):
            return httpx.Response(
                200,
                json={
                    "sessionId": "camel-sess-789",
                    "iceConfig": {"iceServers": [{"urls": ["stun:stun.l.google.com:19302"]}]},
                },
            )
        return httpx.Response(200, json={"sdp": "answer", "type": "answer", "pc_id": "pc-1"})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_handler))

    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        start_res = client.post(
            "/api/v1/voice/start",
            json={"transport": "webrtc", "enableDefaultIceServers": True},
        )
        assert start_res.status_code == 200
        assert start_res.json()["sessionId"] == "camel-sess-789"
        assert app.state.pipecat_sessions["camel-sess-789"] == str(user_id)

        offer_res = client.post(
            "/api/v1/voice/sessions/camel-sess-789/api/offer",
            json={"sdp": "offer", "type": "offer"},
        )
        assert offer_res.status_code == 200
        assert offer_res.json()["pc_id"] == "pc-1"


def test_voice_start_and_signaling_preserve_auth_isolation_urls_and_no_supabase_creds(
    tmp_path: Path, monkeypatch
) -> None:
    user_a = uuid4()
    user_b = uuid4()
    active = {"user": _auth_user(user_a, "a@example.edu")}
    captured_requests: list[dict[str, Any]] = []

    async def _handler(method, url, json=None, content=None, headers=None):
        captured_requests.append(
            {"method": method, "url": url, "json": json, "content": content, "headers": headers}
        )
        if url.endswith("/start"):
            return httpx.Response(200, json={"session_id": "sess-abc-123", "iceConfig": {}})
        return httpx.Response(200, json={"sdp": "answer-sdp", "type": "answer"})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_handler))

    app = create_app(_make_settings(tmp_path, pipecat_base_url="http://127.0.0.1:7860/"))
    assert app.state.pipecat_sessions == {}
    app.dependency_overrides[get_current_user] = lambda: active["user"]

    with TestClient(app) as client:
        start_res = client.post(
            "/api/v1/voice/start",
            json={"createDailyRoom": False},
            headers={"Authorization": "Bearer user-supabase-jwt"},
        )
        assert start_res.status_code == 200
        assert start_res.json()["session_id"] == "sess-abc-123"
        assert app.state.pipecat_sessions["sess-abc-123"] == str(user_a)

        # User B cannot access User A's WebRTC signaling session via POST or PATCH
        active["user"] = _auth_user(user_b, "b@example.edu")
        assert (
            client.post("/api/v1/voice/sessions/sess-abc-123/api/offer", json={"sdp": "x"}).status_code
            == 404
        )
        assert (
            client.patch("/api/v1/voice/sessions/sess-abc-123/api/offer", json={"candidate": "y"}).status_code
            == 404
        )

        # User A can signal using both POST and PATCH
        active["user"] = _auth_user(user_a, "a@example.edu")
        post_offer = client.post(
            "/api/v1/voice/sessions/sess-abc-123/api/offer",
            json={"sdp": "offer-sdp", "type": "offer"},
            headers={"Authorization": "Bearer user-supabase-jwt"},
        )
        assert post_offer.status_code == 200
        assert post_offer.json()["type"] == "answer"

        patch_ice = client.patch(
            "/api/v1/voice/sessions/sess-abc-123/api/offer",
            json={"candidates": []},
            headers={"Authorization": "Bearer user-supabase-jwt"},
        )
        assert patch_ice.status_code == 200

        # User B cannot terminate User A's session; User A can terminate cleanly
        active["user"] = _auth_user(user_b, "b@example.edu")
        assert client.delete("/api/v1/voice/sessions/sess-abc-123").status_code == 404
        assert "sess-abc-123" in app.state.pipecat_sessions

        active["user"] = _auth_user(user_a, "a@example.edu")
        assert client.delete("/api/v1/voice/sessions/sess-abc-123").status_code == 204
        assert "sess-abc-123" not in app.state.pipecat_sessions

    assert [req["url"] for req in captured_requests] == [
        "http://127.0.0.1:7860/start",
        "http://127.0.0.1:7860/sessions/sess-abc-123/api/offer",
        "http://127.0.0.1:7860/sessions/sess-abc-123/api/offer",
    ]
    assert [req["method"] for req in captured_requests] == ["POST", "POST", "PATCH"]

    # Confirm shared voice token IS forwarded while Supabase JWT and service-role secret are NOT
    for req in captured_requests:
        hdrs = {k.lower(): v for k, v in (req["headers"] or {}).items()}
        assert hdrs.get("x-voice-service-token") == "test-voice-shared-secret"
        assert "authorization" not in hdrs
        serialized = repr(req)
        assert "user-supabase-jwt" not in serialized
        assert "service-role-secret-do-not-forward" not in serialized


def test_voice_endpoints_return_502_on_upstream_connection_error(
    tmp_path: Path, monkeypatch
) -> None:
    async def _raise_connect_error(method, url, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_raise_connect_error))

    user_id = uuid4()
    app = create_app(_make_settings(tmp_path))
    app.state.pipecat_sessions["sess-live"] = str(user_id)
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        assert client.post("/api/v1/voice/start", json={}).status_code == 502
        assert (
            client.post("/api/v1/voice/sessions/sess-live/api/offer", json={"sdp": "x"}).status_code
            == 502
        )


def test_voice_production_fails_closed_when_auth_token_missing(
    tmp_path: Path, monkeypatch
) -> None:
    called = {"count": 0}

    async def _fail_if_called(*args, **kwargs):
        called["count"] += 1
        raise AssertionError("Upstream Pipecat must not be called without auth token in production")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_fail_if_called))

    user_id = uuid4()
    app = create_app(
        _make_settings(tmp_path, pipecat_auth_token="", environment="production")
    )
    app.state.pipecat_sessions["sess-prod"] = str(user_id)
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        assert client.post("/api/v1/voice/start", json={}).status_code == 503
        assert (
            client.post("/api/v1/voice/sessions/sess-prod/api/offer", json={"sdp": "x"}).status_code
            == 503
        )

    assert called["count"] == 0


def test_voice_start_sanitizes_malformed_ice_ports_and_preserves_metered_turn(
    tmp_path: Path, monkeypatch
) -> None:
    async def _fake_request(method, url, **kwargs):
        return httpx.Response(
            200,
            json={
                "sessionId": "sess-ice-1",
                "iceConfig": {
                    "iceServers": [
                        {"urls": "stun://stun.relay.metered.ca:80/"},
                        {
                            "urls": "turns://global.relay.metered.ca:443/?transport=tcp",
                            "username": "m-user",
                            "credential": "m-pass",
                        },
                        {
                            "urls": "turn:global.relay.metered.ca:not_a_port",
                            "username": "m-user",
                            "credential": "m-pass",
                        },
                        {
                            "urls": "turn:global.relay.metered.ca:99999?transport=tcp",
                            "username": "m-user",
                            "credential": "m-pass",
                        },
                    ]
                },
            },
        )

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_fake_request))

    user_id = uuid4()
    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        res = client.post(
            "/api/v1/voice/start",
            json={"transport": "webrtc", "enableDefaultIceServers": True},
        )
        assert res.status_code == 200
        ice_servers = res.json()["iceConfig"]["iceServers"]
        assert ice_servers == [
            {"urls": "stun:stun.relay.metered.ca:80"},
            {
                "urls": "turns:global.relay.metered.ca:443?transport=tcp",
                "username": "m-user",
                "credential": "m-pass",
            },
        ]


def test_voice_start_falls_back_to_default_stun_when_all_upstream_ice_entries_invalid(
    tmp_path: Path, monkeypatch
) -> None:
    async def _fake_request(method, url, **kwargs):
        return httpx.Response(
            200,
            json={
                "sessionId": "sess-ice-fallback",
                "iceConfig": {
                    "iceServers": [
                        {"urls": "\"[{\"urls\":\"stun:stun.relay.metered.ca:80\""},
                        {"urls": "turn:bad.host:port"},
                    ]
                },
            },
        )

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_fake_request))

    user_id = uuid4()
    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        res = client.post(
            "/api/v1/voice/start",
            json={"transport": "webrtc", "enableDefaultIceServers": True},
        )
        assert res.status_code == 200
        assert res.json()["iceConfig"]["iceServers"] == [
            {"urls": ["stun:stun.l.google.com:19302"]}
        ]


def test_voice_signaling_normalizes_pipecat_base_url_and_evicts_upstream_404_session(
    tmp_path: Path, monkeypatch
) -> None:
    captured_urls: list[str] = []

    async def _fake_request(method, url, **kwargs):
        captured_urls.append(f"{method} {url}")
        if url.endswith("/start"):
            return httpx.Response(200, json={"sessionId": "sess-404-evict"})
        return httpx.Response(404, text="Invalid or not-yet-ready session_id")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: _FakeAsyncClient(_fake_request))

    user_id = uuid4()
    app = create_app(
        _make_settings(tmp_path, pipecat_base_url='"https://voice.example.com/start/"')
    )
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        start_res = client.post("/api/v1/voice/start", json={"transport": "webrtc"})
        assert start_res.status_code == 200
        assert "sess-404-evict" in app.state.pipecat_sessions

        offer_res = client.post(
            "/api/v1/voice/sessions/sess-404-evict/api/offer",
            json={"sdp": "v=0", "type": "offer"},
        )
        assert offer_res.status_code == 404
        assert "expired" in offer_res.json()["error"]["message"].lower()
        assert "sess-404-evict" not in app.state.pipecat_sessions

    assert captured_urls == [
        "POST https://voice.example.com/start",
        "POST https://voice.example.com/sessions/sess-404-evict/api/offer",
    ]
