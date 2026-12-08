from datetime import datetime, timezone
import base64
import json
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient
import jwt
from jwt import PyJWK, PyJWKClient
import pytest

from app.core.config import Settings
from app.core.exceptions import UnauthenticatedError
from app.core.security import verify_supabase_jwt
from app.main import create_app
from app.schemas.analysis import RedFlagSchema
from app.schemas.common import RedFlagCode, RiskLevel, Severity
from app.services.ml_service import MLService
from app.services.rules_service import compute_risk_level


def _make_test_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        model_path=str(tmp_path / "missing_model.pkl"),
        model_threshold_path=str(tmp_path / "missing_threshold.pkl"),
        model_metadata_path=str(tmp_path / "missing_metadata.json"),
        cors_allowed_origins="http://localhost:5173",
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret="test-secret-key-with-sufficient-length-32chars",
    )


def _make_es256_keypair_and_jwk(kid: str = "es256-k1") -> tuple[ec.EllipticCurvePrivateKey, dict]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk_dict = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key()))
    jwk_dict.update({"kid": kid, "use": "sig", "alg": "ES256"})
    return private_key, jwk_dict


def _make_mock_jwk_client(keys: list[dict]) -> PyJWKClient:
    client = PyJWKClient("https://example.supabase.co/auth/v1/.well-known/jwks.json", cache_keys=False)
    client.fetch_data = lambda: {"keys": keys}  # type: ignore[method-assign]
    return client


def test_health_reports_degraded_when_model_missing(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["model_loaded"] is False
    assert "time" in body


def test_model_info_returns_503_when_model_missing(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/api/v1/model/info")

    assert resp.status_code == 503
    assert resp.json() == {
        "error": {
            "code": "MODEL_UNAVAILABLE",
            "message": "ML model or threshold is not loaded.",
        }
    }


def test_protected_endpoint_requires_bearer_token(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/api/v1/me")

    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "UNAUTHENTICATED"
    assert "details" not in body["error"]


def test_cors_allows_frontend_origin(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.options(
            "/api/v1/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization,Content-Type",
            },
        )

    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_validation_error_uses_contract_envelope_and_forbids_unknown_fields(
    tmp_path: Path,
) -> None:
    settings = _make_test_settings(tmp_path)
    app = create_app(settings)

    # Override auth dependency only for schema validation testing
    from app.core.security import AuthenticatedUser, get_current_user
    from app.schemas.common import UserRole

    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=uuid4(),
        email="student@example.com",
        role=UserRole.USER,
        full_name="Test Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    with TestClient(app) as client:
        resp = client.patch("/api/v1/me", json={"role": "admin"})

    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert isinstance(body["error"]["details"], list)
    assert body["error"]["details"][0]["field"] == "role"


def test_query_date_range_validation_returns_400(tmp_path: Path) -> None:
    settings = _make_test_settings(tmp_path)
    app = create_app(settings)

    from app.core.security import AuthenticatedUser, get_current_user
    from app.schemas.common import UserRole

    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=uuid4(),
        email="student@example.com",
        role=UserRole.USER,
        full_name=None,
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    with TestClient(app) as client:
        resp = client.get(
            "/api/v1/analyses",
            params={"from_date": "2026-12-10", "to_date": "2026-12-01"},
        )

    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["code"] == "BAD_REQUEST"
    assert "details" not in body["error"]


def test_verify_supabase_hs256_jwt(tmp_path: Path) -> None:
    settings = _make_test_settings(tmp_path)
    user_id = str(uuid4())
    token = jwt.encode(
        {
            "sub": user_id,
            "email": "student@example.com",
            "iss": settings.expected_jwt_issuer,
            "aud": "authenticated",
            "exp": int(datetime.now(timezone.utc).timestamp()) + 300,
        },
        settings.supabase_jwt_secret,
        algorithm="HS256",
    )

    claims = verify_supabase_jwt(token, settings)
    assert claims["sub"] == user_id
    assert claims["email"] == "student@example.com"
    assert claims["iss"] == "https://example.supabase.co/auth/v1"


def test_build_input_text_and_risk_level_logic() -> None:
    text = MLService.build_input_text(
        job_title="  Data Entry Intern ",
        company_name="Acme Corp",
        company_profile=None,
        location=None,
        salary_text="15000/month",
        description="Work from home opportunity.",
    )
    assert "Acme Corp" not in text
    assert text == "Data Entry Intern Work from home opportunity. 15000/month"

    low_flags: list[RedFlagSchema] = []
    assert compute_risk_level(0.2, low_flags, 0.4, 0.7) == RiskLevel.LOW

    one_high_flag = [
        RedFlagSchema(
            code=RedFlagCode.UPFRONT_FEE_REQUESTED,
            severity=Severity.HIGH,
            message="Upfront fee requested.",
            evidence="pay 1000",
        )
    ]
    assert compute_risk_level(0.2, one_high_flag, 0.4, 0.7) == RiskLevel.MEDIUM

    two_high_flags = [
        *one_high_flag,
        RedFlagSchema(
            code=RedFlagCode.INSTANT_OFFER_NO_INTERVIEW,
            severity=Severity.HIGH,
            message="No interview.",
            evidence=None,
        ),
    ]
    assert compute_risk_level(0.2, two_high_flags, 0.4, 0.7) == RiskLevel.HIGH


def _b64url(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def test_rejects_alg_none_and_unsupported_or_malformed_jwts(tmp_path: Path) -> None:
    settings = _make_test_settings(tmp_path)
    exp = int(datetime.now(timezone.utc).timestamp()) + 300
    payload = {
        "sub": str(uuid4()),
        "email": "student@example.com",
        "iss": settings.expected_jwt_issuer,
        "aud": "authenticated",
        "exp": exp,
    }

    # 1. alg="none" (unsigned token)
    alg_none_token = f"{_b64url({'alg': 'none', 'typ': 'JWT'})}.{_b64url(payload)}."
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(alg_none_token, settings)

    # 2. Unsupported symmetric and asymmetric algorithms (HS512, RS256, ES384, missing alg)
    hs512_token = jwt.encode(payload, settings.supabase_jwt_secret, algorithm="HS512")
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(hs512_token, settings)

    rsa_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rs256_token = jwt.encode(payload, rsa_private_key, algorithm="RS256", headers={"kid": "rsa-k1"})
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(rs256_token, settings)

    es384_private_key = ec.generate_private_key(ec.SECP384R1())
    es384_token = jwt.encode(payload, es384_private_key, algorithm="ES384", headers={"kid": "es384-k1"})
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(es384_token, settings)

    no_alg_token = f"{_b64url({'typ': 'JWT'})}.{_b64url(payload)}.sig"
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(no_alg_token, settings)

    # 3. Malformed token & invalid HS256 signature
    for bad_token in ("not-a-jwt", "abc.def", f"{alg_none_token}extra"):
        with pytest.raises(UnauthenticatedError):
            verify_supabase_jwt(bad_token, settings)

    bad_sig_token = jwt.encode(payload, "wrong-secret-key-32-chars-minimum!", algorithm="HS256")
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(bad_sig_token, settings)

    # 4. HTTP check: alg="none", unsupported algs, and malformed tokens return 401 UNAUTHENTICATED
    app = create_app(settings)
    with TestClient(app) as client:
        for token in (alg_none_token, hs512_token, rs256_token, "malformed.token"):
            resp = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
            assert resp.status_code == 401
            body = resp.json()
            assert body["error"]["code"] == "UNAUTHENTICATED"
            assert "details" not in body["error"]


def test_jwt_es256_jwks_and_hs256_dual_support_and_strategy_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, jwk_dict = _make_es256_keypair_and_jwk(kid="es256-k1")
    exp = int(datetime.now(timezone.utc).timestamp()) + 300
    user_id = str(uuid4())
    claims = {
        "sub": user_id,
        "email": "student@example.com",
        "iss": "https://example.supabase.co/auth/v1",
        "aud": "authenticated",
        "exp": exp,
    }
    es256_token = jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": "es256-k1"})

    # Server configured with HS256 secret only (no Supabase URL / JWKS) -> ES256 rejected with 401
    hs_only_settings = Settings(
        _env_file=None,
        model_path=str(tmp_path / "missing_model.pkl"),
        model_threshold_path=str(tmp_path / "missing_threshold.pkl"),
        model_metadata_path=str(tmp_path / "missing_metadata.json"),
        supabase_url="",
        supabase_jwks_url="",
        supabase_jwt_secret="test-secret-key-with-sufficient-length-32chars",
    )
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(es256_token, hs_only_settings)

    # Server configured with JWKS only (no HS256 secret) -> HS256 rejected, ES256 accepted
    jwks_only_settings = Settings(
        _env_file=None,
        model_path=str(tmp_path / "missing_model.pkl"),
        model_threshold_path=str(tmp_path / "missing_threshold.pkl"),
        model_metadata_path=str(tmp_path / "missing_metadata.json"),
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret="",
        supabase_jwks_url="https://example.supabase.co/auth/v1/.well-known/jwks.json",
    )
    hs256_token = jwt.encode(claims, "some-attacker-secret-32-chars-min", algorithm="HS256")
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(hs256_token, jwks_only_settings)

    jwk_client = _make_mock_jwk_client([jwk_dict])
    monkeypatch.setattr("app.core.security._get_jwk_client", lambda _url: jwk_client)

    decoded_es256 = verify_supabase_jwt(es256_token, jwks_only_settings)
    assert decoded_es256["sub"] == user_id

    # Dual configuration: both ES256 (JWKS) and legacy HS256 (secret) succeed cleanly
    dual_settings = _make_test_settings(tmp_path)
    valid_hs256_token = jwt.encode(claims, dual_settings.supabase_jwt_secret, algorithm="HS256")
    assert verify_supabase_jwt(es256_token, dual_settings)["sub"] == user_id
    assert verify_supabase_jwt(valid_hs256_token, dual_settings)["sub"] == user_id

    # Public key PEM cannot be abused as an HS256 HMAC secret
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    with pytest.raises((UnauthenticatedError, jwt.InvalidKeyError)):
        confused_hs256 = jwt.encode(claims, public_pem, algorithm="HS256")
        verify_supabase_jwt(confused_hs256, dual_settings)


def test_es256_rejects_bad_signature_missing_or_unknown_kid_and_alg_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, jwk_dict = _make_es256_keypair_and_jwk(kid="es256-k1")
    other_private_key, _ = _make_es256_keypair_and_jwk(kid="es256-k1")
    settings = _make_test_settings(tmp_path)
    exp = int(datetime.now(timezone.utc).timestamp()) + 300
    base_claims = {
        "sub": str(uuid4()),
        "email": "student@example.com",
        "iss": settings.expected_jwt_issuer,
        "aud": "authenticated",
        "exp": exp,
    }

    jwk_client = _make_mock_jwk_client([jwk_dict])
    monkeypatch.setattr("app.core.security._get_jwk_client", lambda _url: jwk_client)

    # 1. Invalid ES256 signature (signed by different EC P-256 private key)
    wrong_sig_token = jwt.encode(base_claims, other_private_key, algorithm="ES256", headers={"kid": "es256-k1"})
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(wrong_sig_token, settings)

    # 2. Unknown kid in token header
    unknown_kid_token = jwt.encode(base_claims, private_key, algorithm="ES256", headers={"kid": "unknown-kid"})
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(unknown_kid_token, settings)

    # 3. Missing kid in token header
    no_kid_token = jwt.encode(base_claims, private_key, algorithm="ES256")
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(no_kid_token, settings)

    # 4. JWK algorithm / token header algorithm mismatch (JWK is RS256 while header claims ES256)
    rsa_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rsa_jwk_dict = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(rsa_priv.public_key()))
    rsa_jwk_dict.update({"kid": "rsa-k1", "use": "sig", "alg": "RS256"})
    rsa_pyjwk = PyJWK.from_dict(rsa_jwk_dict)

    class _MismatchedJWKClient:
        def get_signing_key_from_jwt(self, _token: str) -> PyJWK:
            return rsa_pyjwk

    monkeypatch.setattr("app.core.security._get_jwk_client", lambda _url: _MismatchedJWKClient())
    token_claiming_es256 = jwt.encode(base_claims, private_key, algorithm="ES256", headers={"kid": "rsa-k1"})
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(token_claiming_es256, settings)


def test_rejects_expired_and_invalid_or_missing_issuer_and_audience(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_key, jwk_dict = _make_es256_keypair_and_jwk(kid="es256-k1")
    jwk_client = _make_mock_jwk_client([jwk_dict])
    monkeypatch.setattr("app.core.security._get_jwk_client", lambda _url: jwk_client)

    settings = _make_test_settings(tmp_path)
    now = int(datetime.now(timezone.utc).timestamp())
    valid_claims = {
        "sub": str(uuid4()),
        "email": "student@example.com",
        "iss": settings.expected_jwt_issuer,
        "aud": "authenticated",
        "exp": now + 300,
    }

    # Expired tokens rejected (both ES256 and HS256)
    expired_claims = {**valid_claims, "exp": now - 60}
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(
            jwt.encode(expired_claims, private_key, algorithm="ES256", headers={"kid": "es256-k1"}),
            settings,
        )
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(
            jwt.encode(expired_claims, settings.supabase_jwt_secret, algorithm="HS256"),
            settings,
        )

    # Missing issuer rejected (both ES256 and HS256)
    no_iss_claims = {k: v for k, v in valid_claims.items() if k != "iss"}
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(
            jwt.encode(no_iss_claims, private_key, algorithm="ES256", headers={"kid": "es256-k1"}),
            settings,
        )
    with pytest.raises(UnauthenticatedError):
        verify_supabase_jwt(
            jwt.encode(no_iss_claims, settings.supabase_jwt_secret, algorithm="HS256"),
            settings,
        )

    # Incorrect issuer rejected
    for bad_iss in ("https://other.supabase.co/auth/v1", "https://example.supabase.co/auth/v1/"):
        bad_iss_claims = {**valid_claims, "iss": bad_iss}
        with pytest.raises(UnauthenticatedError):
            verify_supabase_jwt(
                jwt.encode(bad_iss_claims, private_key, algorithm="ES256", headers={"kid": "es256-k1"}),
                settings,
            )
        with pytest.raises(UnauthenticatedError):
            verify_supabase_jwt(
                jwt.encode(bad_iss_claims, settings.supabase_jwt_secret, algorithm="HS256"),
                settings,
            )

    # Missing, empty, or unauthorized audience rejected
    no_aud_claims = {k: v for k, v in valid_claims.items() if k != "aud"}
    for bad_aud_claims in (
        no_aud_claims,
        {**valid_claims, "aud": None},
        {**valid_claims, "aud": ""},
        {**valid_claims, "aud": "anon"},
    ):
        with pytest.raises(UnauthenticatedError):
            verify_supabase_jwt(
                jwt.encode(bad_aud_claims, private_key, algorithm="ES256", headers={"kid": "es256-k1"}),
                settings,
            )
        with pytest.raises(UnauthenticatedError):
            verify_supabase_jwt(
                jwt.encode(bad_aud_claims, settings.supabase_jwt_secret, algorithm="HS256"),
                settings,
            )

    # List audience containing "authenticated" remains valid
    list_aud_claims = {**valid_claims, "aud": ["authenticated"]}
    assert (
        verify_supabase_jwt(
            jwt.encode(list_aud_claims, private_key, algorithm="ES256", headers={"kid": "es256-k1"}),
            settings,
        )["sub"]
        == valid_claims["sub"]
    )


def test_malformed_json_returns_400_while_invalid_fields_return_422(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path))

    from app.core.security import AuthenticatedUser, get_current_user
    from app.schemas.common import UserRole

    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=uuid4(),
        email="student@example.com",
        role=UserRole.USER,
        full_name="Test Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    with TestClient(app) as client:
        # 1. Malformed JSON request body -> 400 BAD_REQUEST without details
        bad_json_resp = client.post(
            "/api/v1/analyses",
            content=b'{"posting_type": "job", "job_title": ',
            headers={"Content-Type": "application/json"},
        )
        assert bad_json_resp.status_code == 400
        bad_body = bad_json_resp.json()
        assert bad_body["error"]["code"] == "BAD_REQUEST"
        assert "details" not in bad_body["error"]

        # 2. Valid JSON with invalid field values -> 422 VALIDATION_ERROR with details
        invalid_fields_resp = client.post(
            "/api/v1/analyses",
            json={
                "posting_type": "job",
                "job_title": "ab",
                "description": "too short",
            },
        )
        assert invalid_fields_resp.status_code == 422
        val_body = invalid_fields_resp.json()
        assert val_body["error"]["code"] == "VALIDATION_ERROR"
        assert isinstance(val_body["error"]["details"], list)
        fields = {item["field"] for item in val_body["error"]["details"]}
        assert {"job_title", "description"} <= fields


def test_profile_endpoints_and_db_error_cors_preservation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from postgrest.exceptions import APIError

    settings = _make_test_settings(tmp_path)
    app = create_app(settings)
    private_key, jwk_dict = _make_es256_keypair_and_jwk(kid="es256-k1")
    jwk_client = _make_mock_jwk_client([jwk_dict])
    monkeypatch.setattr("app.core.security._get_jwk_client", lambda _url: jwk_client)
    monkeypatch.setattr("app.core.security.get_supabase_client", lambda _settings: object())
    monkeypatch.setattr("app.api.deps.get_supabase_client", lambda _settings: object())

    user_id = str(uuid4())
    now = int(datetime.now(timezone.utc).timestamp())
    token = jwt.encode(
        {
            "sub": user_id,
            "email": "student@example.com",
            "iss": settings.expected_jwt_issuer,
            "aud": "authenticated",
            "exp": now + 300,
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "es256-k1"},
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Origin": "http://localhost:5173",
    }

    state: dict[str, object] = {
        "mode": "ok",
        "row": {
            "id": user_id,
            "full_name": "Initial Name",
            "college": "Initial College",
            "role": "user",
            "created_at": "2026-12-01T10:00:00Z",
            "updated_at": "2026-12-01T10:00:00Z",
        },
        "last_updated_user_id": None,
        "last_fields": None,
    }

    class _FakeProfileRepo:
        def __init__(self, _client) -> None:
            pass

        def get_by_id(self, requested_user_id):
            mode = state["mode"]
            if mode == "db_error":
                raise APIError({"message": "Could not find the table 'public.profiles' in the schema cache", "code": "PGRST205"})
            if mode == "missing":
                return None
            row = state["row"]
            assert isinstance(row, dict)
            if str(requested_user_id) != row["id"]:
                return None
            return row

        def update_by_id(self, requested_user_id, fields):
            state["last_updated_user_id"] = str(requested_user_id)
            state["last_fields"] = dict(fields)
            mode = state["mode"]
            if mode == "update_db_error":
                raise APIError({"message": "db down", "code": "PGRST000"})
            if mode == "update_missing":
                return None
            row = dict(state["row"])
            row.update(fields)
            state["row"] = row
            return row

    monkeypatch.setattr("app.core.security.ProfileRepository", _FakeProfileRepo)
    monkeypatch.setattr("app.api.deps.ProfileRepository", _FakeProfileRepo)

    @app.get("/api/v1/_test_unhandled_crash")
    def _unhandled_crash() -> None:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        # 1. Missing profiles table / DB error in get_current_user preserves CORS headers on 500
        state["mode"] = "db_error"
        db_err_resp = client.get("/api/v1/me", headers=headers)
        assert db_err_resp.status_code == 500
        assert db_err_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert db_err_resp.json()["error"]["code"] == "INTERNAL_ERROR"

        # 2. Any unhandled route exception inside CORSMiddleware preserves CORS headers
        crash_resp = client.get("/api/v1/_test_unhandled_crash", headers={"Origin": "http://localhost:5173"})
        assert crash_resp.status_code == 500
        assert crash_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert crash_resp.json()["error"]["code"] == "INTERNAL_ERROR"

        # 3. Missing profile row returns 401 UNAUTHENTICATED with CORS header
        state["mode"] = "missing"
        missing_resp = client.get("/api/v1/me", headers=headers)
        assert missing_resp.status_code == 401
        assert missing_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert missing_resp.json()["error"]["code"] == "UNAUTHENTICATED"

        # 4. Valid profile retrieval and update work end-to-end with ownership enforcement
        state["mode"] = "ok"
        get_resp = client.get("/api/v1/me", headers=headers)
        assert get_resp.status_code == 200
        assert get_resp.json()["full_name"] == "Initial Name"
        assert get_resp.json()["email"] == "student@example.com"

        patch_resp = client.patch(
            "/api/v1/me",
            headers=headers,
            json={"full_name": "Updated Student", "college": "NITK"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["full_name"] == "Updated Student"
        assert patch_resp.json()["college"] == "NITK"
        assert state["last_updated_user_id"] == user_id
        assert state["last_fields"] == {"full_name": "Updated Student", "college": "NITK"}

        # 5. Update DB failure -> 500 INTERNAL_ERROR with CORS header; missing row on update -> 404 NOT_FOUND
        state["mode"] = "update_db_error"
        upd_err_resp = client.patch("/api/v1/me", headers=headers, json={"full_name": "X"})
        assert upd_err_resp.status_code == 500
        assert upd_err_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert upd_err_resp.json()["error"]["code"] == "INTERNAL_ERROR"

        state["mode"] = "update_missing"
        upd_missing_resp = client.patch("/api/v1/me", headers=headers, json={"full_name": "X"})
        assert upd_missing_resp.status_code == 404
        assert upd_missing_resp.json()["error"]["code"] == "NOT_FOUND"


def test_production_disables_api_docs_and_adds_security_headers(tmp_path: Path) -> None:
    dev_app = create_app(_make_test_settings(tmp_path))
    with TestClient(dev_app) as dev_client:
        dev_health = dev_client.get("/api/v1/health")
        dev_openapi = dev_client.get("/openapi.json")
    assert dev_health.status_code == 200
    assert dev_health.headers.get("x-content-type-options") == "nosniff"
    assert dev_health.headers.get("x-frame-options") == "DENY"
    assert dev_health.headers.get("referrer-policy") == "no-referrer"
    assert dev_openapi.status_code == 200

    prod_settings = Settings(
        _env_file=None,
        environment="production",
        model_path=str(tmp_path / "missing_model.pkl"),
        model_threshold_path=str(tmp_path / "missing_threshold.pkl"),
        model_metadata_path=str(tmp_path / "missing_metadata.json"),
        cors_allowed_origins="https://app.example.com",
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret="test-secret-key-with-sufficient-length-32chars",
    )
    prod_app = create_app(prod_settings)
    with TestClient(prod_app) as prod_client:
        prod_health = prod_client.get("/api/v1/health")
        prod_docs = prod_client.get("/docs")
        prod_redoc = prod_client.get("/redoc")
        prod_openapi = prod_client.get("/openapi.json")

    assert prod_health.status_code == 200
    assert prod_health.headers.get("x-content-type-options") == "nosniff"
    assert prod_health.headers.get("x-frame-options") == "DENY"
    assert prod_health.headers.get("referrer-policy") == "no-referrer"
    assert prod_docs.status_code == 404
    assert prod_redoc.status_code == 404
    assert prod_openapi.status_code == 404


def test_es256_jwks_url_normalization_httpx_fallback_and_protected_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    from uuid import UUID
    from jwt import PyJWKClientConnectionError

    private_key, jwk_dict = _make_es256_keypair_and_jwk(kid="e9964bdc-5379-498c-8a9a-af54160f47f3")
    jwk_without_alg = {k: v for k, v in jwk_dict.items() if k != "alg"}

    # 1. Settings normalizes quotes, trailing slashes, and /auth/v1 suffixes
    quoted_settings = Settings(
        _env_file=None,
        model_path=str(tmp_path / "missing_model.pkl"),
        model_threshold_path=str(tmp_path / "missing_threshold.pkl"),
        model_metadata_path=str(tmp_path / "missing_metadata.json"),
        supabase_url='"https://jutfjmfateigdnnnihzz.supabase.co/auth/v1/"',
        supabase_jwks_url='"https://jutfjmfateigdnnnihzz.supabase.co/auth/v1/.well-known/jwks.json"',
        supabase_service_role_key="dummy-service-role-key",
        supabase_jwt_secret="",
    )
    assert (
        quoted_settings.effective_jwks_url
        == "https://jutfjmfateigdnnnihzz.supabase.co/auth/v1/.well-known/jwks.json"
    )
    assert quoted_settings.expected_jwt_issuer == "https://jutfjmfateigdnnnihzz.supabase.co/auth/v1"

    jwks_only_settings = Settings(
        _env_file=None,
        model_path=str(tmp_path / "missing_model.pkl"),
        model_threshold_path=str(tmp_path / "missing_threshold.pkl"),
        model_metadata_path=str(tmp_path / "missing_metadata.json"),
        supabase_url="",
        supabase_jwks_url="https://jutfjmfateigdnnnihzz.supabase.co/auth/v1/.well-known/jwks.json",
        supabase_service_role_key="dummy-service-role-key",
        supabase_jwt_secret="",
    )
    assert jwks_only_settings.expected_jwt_issuer == "https://jutfjmfateigdnnnihzz.supabase.co/auth/v1"

    # 2. If urllib PyJWKClient raises PyJWKClientConnectionError, httpx fallback succeeds cleanly
    class _FailingPyJWKClient:
        def get_signing_key_from_jwt(self, _token: str) -> PyJWK:
            raise PyJWKClientConnectionError("urllib blocked")

    monkeypatch.setattr("app.core.security._get_jwk_client", lambda _url: _FailingPyJWKClient())
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url, **_kwargs: httpx.Response(
            200,
            json={"keys": [jwk_without_alg]},
            request=httpx.Request("GET", url),
        ),
    )

    user_id = uuid4()
    now = int(datetime.now(timezone.utc).timestamp())
    valid_token = jwt.encode(
        {
            "sub": str(user_id),
            "email": "student@example.com",
            "iss": "https://jutfjmfateigdnnnihzz.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": now + 300,
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "e9964bdc-5379-498c-8a9a-af54160f47f3"},
    )
    expired_token = jwt.encode(
        {
            "sub": str(user_id),
            "email": "student@example.com",
            "iss": "https://jutfjmfateigdnnnihzz.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": now - 60,
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "e9964bdc-5379-498c-8a9a-af54160f47f3"},
    )

    # Protected endpoints (/me, /settings, /dashboard/summary) succeed with ES256 JWKS token
    app = create_app(quoted_settings)
    profile_row = {
        "id": str(user_id),
        "full_name": "ES256 Student",
        "college": "NIT",
        "role": "user",
        "created_at": "2026-12-01T00:00:00+00:00",
        "theme_preference": "system",
    }

    class _FakeProfileRepo:
        def __init__(self, _client: object) -> None:
            pass

        def get_by_id(self, requested_id: UUID) -> dict[str, object] | None:
            return profile_row if requested_id == user_id else None

    class _FakeDashboardService:
        def get_user_summary(self, _user_id: UUID) -> dict[str, object]:
            return {
                "total_analyses": 0,
                "by_risk_level": {"low": 0, "medium": 0, "high": 0},
                "by_posting_type": {"job": 0, "internship": 0},
                "total_reports": 0,
                "recent_analyses": [],
            }

    monkeypatch.setattr("app.core.security.get_supabase_client", lambda _s: object())
    monkeypatch.setattr("app.core.security.ProfileRepository", _FakeProfileRepo)
    monkeypatch.setattr("app.api.deps.get_supabase_client", lambda _s: object())
    monkeypatch.setattr("app.api.deps.ProfileRepository", _FakeProfileRepo)
    from app.api.deps import get_dashboard_service

    app.dependency_overrides[get_dashboard_service] = lambda: _FakeDashboardService()

    with TestClient(app) as client:
        for path in ("/api/v1/me", "/api/v1/settings", "/api/v1/dashboard/summary"):
            ok_resp = client.get(path, headers={"Authorization": f"Bearer {valid_token}"})
            assert ok_resp.status_code == 200

            exp_resp = client.get(path, headers={"Authorization": f"Bearer {expired_token}"})
            assert exp_resp.status_code == 401

            bad_resp = client.get(path, headers={"Authorization": "Bearer invalid.jwt.token"})
            assert bad_resp.status_code == 401

            no_auth_resp = client.get(path)
            assert no_auth_resp.status_code == 401
