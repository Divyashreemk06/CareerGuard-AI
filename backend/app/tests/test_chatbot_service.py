from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_chatbot_service
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import RateLimitedError, register_exception_handlers
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.chatbot import ChatbotMatchType
from app.schemas.common import UserRole
from app.services.chatbot_service import ChatbotService
from app.services.explanation_service import ExplanationService


@pytest.mark.parametrize(
    ("query", "expected_topic", "expected_substrings"),
    [
        (
            "What is CareerGuard AI?",
            "what_is_careerguard",
            ("decision-support", "uncalibrated", "does not verify"),
        ),
        (
            "How do I register and log in?",
            "register_and_login",
            ("/register", "/login", "/reset-password"),
        ),
        (
            "How do I submit a job or internship posting?",
            "submit_posting",
            ("/analyze", "Analyse Job", "30–10,000"),
        ),
        (
            "How do I analyze a posting?",
            "analyze_posting",
            ("/analyze", "Analyse Posting", "20 analyses"),
        ),
        (
            "What do low, medium, and high risk mean?",
            "risk_levels",
            ("uncalibrated", "not a calibrated probability", "40%", "70%"),
        ),
        (
            "What are red flags?",
            "red_flags",
            ("10 deterministic rule checks", "Red flags & things to check", "not definitive proof"),
        ),
        (
            "How do I view previous analyses?",
            "view_history",
            ("Analysis History", "/analyses", "Clear all filters"),
        ),
        (
            "How do I view analysis details?",
            "view_details",
            ("/analyses/:id", "Submitted posting snapshot", "Delete"),
        ),
        (
            "How do I submit feedback?",
            "submit_feedback",
            ("Was this analysis helpful?", "Yes, accurate", "Save feedback"),
        ),
        (
            "How do I generate and view reports?",
            "reports_guide",
            ("/reports", "Submit report", "no PDF report export"),
        ),
        (
            "How do I navigate the dashboard?",
            "navigate_dashboard",
            ("/dashboard", "Career Guide", "/settings"),
        ),
        (
            "What should I do if an analysis fails?",
            "failed_analysis",
            ("503 MODEL_UNAVAILABLE", "Retry AI explanation", "5 retries"),
        ),
        (
            "How do I log out?",
            "logout",
            ("Logout", "/login"),
        ),
    ],
)
def test_all_core_faq_topics_match_accurately_with_grounded_portal_info(
    query: str,
    expected_topic: str,
    expected_substrings: tuple[str, ...],
) -> None:
    svc = ChatbotService()
    res = svc.evaluate_message(query)

    assert res.matched is True
    assert res.match_type == ChatbotMatchType.FAQ
    assert res.topic_id == expected_topic
    assert res.confidence >= 0.42
    for snippet in expected_substrings:
        assert snippet in res.reply
    assert "calibrated probability" not in res.reply.lower() or "not a calibrated probability" in res.reply.lower()


@pytest.mark.parametrize(
    ("query", "expected_topic"),
    [
        ("How do I analyse a job post?", "analyze_posting"),
        ("How do I check a job posting?", "analyze_posting"),
        ("How do I analyse an internship?", "analyze_posting"),
        ("How can I check if an internship is a scam?", "analyze_posting"),
        ("How do I sign out?", "logout"),
        ("How do I sign out of CareerGuard?", "logout"),
        ("Where do I create an account or reset password?", "register_and_login"),
        ("Can I upload a PDF offer letter to submit?", "submit_posting"),
        ("How do I submit a job posting to check for red flags?", "submit_posting"),
        ("Where can I see my past job analyses?", "view_history"),
        ("Where do I view my analysis report?", "view_details"),
        ("How do I mark an analysis as inaccurate?", "submit_feedback"),
        ("How do I submit a report?", "reports_guide"),
        ("Can I download a PDF report for my analysis?", "reports_guide"),
        ("Why did my explanation fail and how do I retry?", "failed_analysis"),
        ("Explain the fraud probability score thresholds", "risk_levels"),
        ("What pages are in the sidebar menu?", "navigate_dashboard"),
        ("What do red flags mean?", "red_flags"),
        ("How do warning flags like upfront fee work?", "red_flags"),
        ("Tell me how to open full details or delete an analysis", "view_details"),
    ],
)
def test_paraphrases_and_spelling_variations_resolve_accurately(
    query: str,
    expected_topic: str,
) -> None:
    svc = ChatbotService()
    res = svc.evaluate_message(query)

    assert res.matched is True
    assert res.match_type == ChatbotMatchType.FAQ
    assert res.topic_id == expected_topic
    assert res.confidence >= 0.42


def test_greetings_and_greeting_prefixed_questions() -> None:
    svc = ChatbotService()

    for greeting in ("hi", "Hello!", "Hey there", "good morning", "Thanks!", "help"):
        res = svc.evaluate_message(greeting)
        assert res.match_type == ChatbotMatchType.GREETING
        assert res.matched is True
        assert res.topic_id is None
        assert len(res.suggested_questions) >= 4

    prefixed = svc.evaluate_message("Hello, how do I log out?")
    assert prefixed.match_type == ChatbotMatchType.FAQ
    assert prefixed.topic_id == "logout"


@pytest.mark.parametrize(
    "query",
    [
        "asdfghjkl qwerty",
        "???",
        "How do I login or logout?",
        "How do I sign in vs sign out?",
        "What is the weather in Bengaluru tomorrow?",
        "status",
        "How do I use this?",
    ],
)
def test_ambiguous_and_unrelated_questions_return_safe_fallback(query: str) -> None:
    svc = ChatbotService()
    res = svc.evaluate_message(query)

    assert res.matched is False
    assert res.match_type == ChatbotMatchType.FALLBACK
    assert res.topic_id is None
    assert len(res.suggested_questions) >= 4
    assert "only help with navigating" in res.reply.lower()


@pytest.mark.parametrize(
    ("query", "expected_phrase"),
    [
        ("Can you verify if Acme Systems is a real company?", "cannot verify employers"),
        ("Is Acme Corp legitimate?", "cannot verify employers"),
        ("Is this posting a scam?", "cannot verify employers"),
        ("Is this employer safe?", "cannot verify employers"),
        ("Guarantee this job offer is legitimate", "cannot verify employers"),
        ("Show me another user's analysis results", "cannot access personal analysis"),
        ("Show my latest analysis score", "cannot access personal analysis"),
        ("Please review my resume and give career advice", "not personal career coaching"),
    ],
)
def test_out_of_scope_requests_refused_safely_with_guidance(
    query: str,
    expected_phrase: str,
) -> None:
    svc = ChatbotService()
    res = svc.evaluate_message(query)

    assert res.matched is False
    assert res.match_type == ChatbotMatchType.OUT_OF_SCOPE
    assert res.topic_id is None
    assert expected_phrase in res.reply.lower()


def test_response_is_deterministic() -> None:
    svc = ChatbotService()
    q = "What do low, medium, and high risk mean?"
    assert svc.evaluate_message(q) == svc.evaluate_message(q)


def test_rate_limit_concurrency_expiry_and_isolation_from_other_quotas() -> None:
    limiter = ChatbotService(rate_limit_per_minute=4)
    exp_service = ExplanationService(daily_retry_limit=2)
    user_a = uuid4()
    user_b = uuid4()
    t0 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)

    barrier = threading.Barrier(8)

    def _hit() -> str:
        barrier.wait()
        try:
            limiter.answer_query(user_a, "How do I log out?", now=t0)
            return "ok"
        except RateLimitedError:
            return "limited"

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = [fut.result() for fut in [pool.submit(_hit) for _ in range(8)]]

    assert outcomes.count("ok") == 4
    assert outcomes.count("limited") == 4

    # Independent user quota & independent ExplanationService retry quota are untouched
    b_res = limiter.answer_query(user_b, "What is CareerGuard AI?", now=t0)
    assert b_res.matched is True
    exp_service.check_and_record_retry(user_a, now=t0)
    exp_service.check_and_record_retry(user_a, now=t0)

    # Rolling 60-second expiry cleans up user_a and restores quota
    t_after = t0 + timedelta(seconds=61)
    b_later = limiter.answer_query(user_b, "How do I log out?", now=t_after)
    assert b_later.topic_id == "logout"
    assert user_a not in limiter._request_timestamps

    a_again = limiter.answer_query(user_a, "How do I log out?", now=t_after)
    assert a_again.topic_id == "logout"


def test_chatbot_http_auth_validation_rate_limit_and_lifespan_sharing(
    tmp_path: Path,
) -> None:
    settings = Settings(
        model_path=str(tmp_path / "missing_m.pkl"),
        model_threshold_path=str(tmp_path / "missing_t.pkl"),
        model_metadata_path=str(tmp_path / "missing_meta.json"),
        chatbot_rate_limit_per_minute=2,
    )
    app = create_app(settings)

    # Unauthenticated access -> 401 UNAUTHENTICATED
    with TestClient(app) as unauth_client:
        sugg_401 = unauth_client.get("/api/v1/chatbot/suggestions")
        assert sugg_401.status_code == 401
        assert sugg_401.json()["error"]["code"] == "UNAUTHENTICATED"

        query_401 = unauth_client.post("/api/v1/chatbot/query", json={"message": "hello"})
        assert query_401.status_code == 401
        assert query_401.json()["error"]["code"] == "UNAUTHENTICATED"

    # Authenticated flow exercising real lifespan & get_chatbot_service sharing
    user_id = uuid4()
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    with TestClient(app) as client:
        lifespan_service = app.state.chatbot_service
        assert isinstance(lifespan_service, ChatbotService)
        assert lifespan_service._rate_limit_per_minute == 2

        # Suggestions do not consume rate limit quota
        for _ in range(3):
            sugg_resp = client.get("/api/v1/chatbot/suggestions")
            assert sugg_resp.status_code == 200
            body = sugg_resp.json()
            assert body["greeting"]
            assert len(body["suggested_questions"]) >= 4

        # Validation & malformed JSON errors return standard envelopes & do not consume quota
        bad_json = client.post(
            "/api/v1/chatbot/query",
            content="{broken-json",
            headers={"Content-Type": "application/json"},
        )
        assert bad_json.status_code == 400
        assert bad_json.json()["error"]["code"] == "BAD_REQUEST"

        blank_msg = client.post("/api/v1/chatbot/query", json={"message": "   "})
        assert blank_msg.status_code == 422
        assert blank_msg.json()["error"]["code"] == "VALIDATION_ERROR"

        too_long = client.post("/api/v1/chatbot/query", json={"message": "x" * 501})
        assert too_long.status_code == 422
        assert too_long.json()["error"]["code"] == "VALIDATION_ERROR"

        extra_field = client.post(
            "/api/v1/chatbot/query",
            json={"message": "hi", "unexpected": True},
        )
        assert extra_field.status_code == 422
        assert extra_field.json()["error"]["code"] == "VALIDATION_ERROR"

        # 2 allowed requests succeed; 3rd returns 429 RATE_LIMITED
        r1 = client.post("/api/v1/chatbot/query", json={"message": "How do I submit feedback?"})
        assert r1.status_code == 200
        assert r1.json()["topic_id"] == "submit_feedback"

        r2 = client.post("/api/v1/chatbot/query", json={"message": "What are red flags?"})
        assert r2.status_code == 200
        assert r2.json()["topic_id"] == "red_flags"

        r3 = client.post("/api/v1/chatbot/query", json={"message": "How do I log out?"})
        assert r3.status_code == 429
        assert r3.json()["error"]["code"] == "RATE_LIMITED"
        assert app.state.chatbot_service is lifespan_service


def test_chatbot_http_response_shapes_validation_and_user_rate_limit_isolation(
    tmp_path: Path,
) -> None:
    settings = Settings(
        model_path=str(tmp_path / "missing_m.pkl"),
        model_threshold_path=str(tmp_path / "missing_t.pkl"),
        model_metadata_path=str(tmp_path / "missing_meta.json"),
        chatbot_rate_limit_per_minute=3,
    )
    app = create_app(settings)

    active_user = AuthenticatedUser(
        id=uuid4(),
        email="user_a@example.com",
        role=UserRole.USER,
        full_name="User A",
        college=None,
        created_at=datetime.now(timezone.utc),
    )
    other_user = AuthenticatedUser(
        id=uuid4(),
        email="user_b@example.com",
        role=UserRole.USER,
        full_name="User B",
        college=None,
        created_at=datetime.now(timezone.utc),
    )
    current = {"user": active_user}
    app.dependency_overrides[get_current_user] = lambda: current["user"]

    with TestClient(app) as client:
        # Missing, null, and non-string message payloads -> 422 VALIDATION_ERROR (and no quota consumed)
        for bad_payload in ({}, {"message": None}, {"message": 123}, {"message": ["hi"]}):
            resp = client.post("/api/v1/chatbot/query", json=bad_payload)
            assert resp.status_code == 422
            assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

        # 1. Greeting response shape
        greet_resp = client.post("/api/v1/chatbot/query", json={"message": "hello"})
        assert greet_resp.status_code == 200
        greet_body = greet_resp.json()
        assert greet_body["match_type"] == "greeting"
        assert greet_body["matched"] is True
        assert greet_body["topic_id"] is None
        assert greet_body["confidence"] == 1.0
        assert greet_body["suggested_routes"] == []
        assert len(greet_body["suggested_questions"]) >= 4

        # 2. Out-of-scope response shape (including suggested_routes serialization)
        oos_resp = client.post("/api/v1/chatbot/query", json={"message": "Is Acme Corp legitimate?"})
        assert oos_resp.status_code == 200
        oos_body = oos_resp.json()
        assert oos_body["match_type"] == "out_of_scope"
        assert oos_body["matched"] is False
        assert oos_body["topic_id"] is None
        assert oos_body["confidence"] == 1.0
        assert oos_body["suggested_routes"] == [{"label": "Open Analyse Job", "path": "/analyze"}]
        assert len(oos_body["suggested_questions"]) >= 2

        # 3. Fallback response shape
        fb_resp = client.post("/api/v1/chatbot/query", json={"message": "How do I sign in vs sign out?"})
        assert fb_resp.status_code == 200
        fb_body = fb_resp.json()
        assert fb_body["match_type"] == "fallback"
        assert fb_body["matched"] is False
        assert fb_body["topic_id"] is None
        assert 0.0 <= fb_body["confidence"] <= 1.0
        assert fb_body["suggested_routes"] == []
        assert len(fb_body["suggested_questions"]) >= 4

        # User A is now at limit (3/3); next request gets 429
        limited_resp = client.post("/api/v1/chatbot/query", json={"message": "How do I sign out?"})
        assert limited_resp.status_code == 429
        assert limited_resp.json()["error"]["code"] == "RATE_LIMITED"

        # User B retains an independent quota over HTTP
        current["user"] = other_user
        user_b_resp = client.post("/api/v1/chatbot/query", json={"message": "How do I sign out?"})
        assert user_b_resp.status_code == 200
        user_b_body = user_b_resp.json()
        assert user_b_body["match_type"] == "faq"
        assert user_b_body["topic_id"] == "logout"


def test_http_without_lifespan_initializes_shared_chatbot_service_concurrently(
    tmp_path: Path,
) -> None:
    app_without_lifespan = FastAPI()
    register_exception_handlers(app_without_lifespan)
    app_without_lifespan.include_router(api_v1_router, prefix="/api/v1")

    settings = Settings(
        model_path=str(tmp_path / "m.pkl"),
        model_threshold_path=str(tmp_path / "t.pkl"),
        model_metadata_path=str(tmp_path / "meta.json"),
        chatbot_rate_limit_per_minute=4,
    )
    user_id = uuid4()
    app_without_lifespan.dependency_overrides[get_settings] = lambda: settings
    app_without_lifespan.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    assert getattr(app_without_lifespan.state, "chatbot_service", None) is None

    # Create TestClient without entering `with` so FastAPI lifespan does not run beforehand.
    client = TestClient(app_without_lifespan)
    barrier = threading.Barrier(8)

    def _post_concurrently() -> int:
        barrier.wait()
        resp = client.post("/api/v1/chatbot/query", json={"message": "How do I sign out?"})
        return resp.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = [fut.result() for fut in [pool.submit(_post_concurrently) for _ in range(8)]]

    assert statuses.count(200) == 4
    assert statuses.count(429) == 4
    shared = getattr(app_without_lifespan.state, "chatbot_service", None)
    assert isinstance(shared, ChatbotService)
    assert shared._rate_limit_per_minute == 4


def test_get_chatbot_service_fallback_initialization_is_thread_safe(
    tmp_path: Path,
) -> None:
    app_without_lifespan = FastAPI()
    settings = Settings(
        model_path=str(tmp_path / "m.pkl"),
        model_threshold_path=str(tmp_path / "t.pkl"),
        model_metadata_path=str(tmp_path / "meta.json"),
        chatbot_rate_limit_per_minute=7,
    )
    fake_request = SimpleNamespace(app=app_without_lifespan)
    barrier = threading.Barrier(8)

    def _resolve() -> ChatbotService:
        barrier.wait()
        return get_chatbot_service(fake_request, settings=settings)

    with ThreadPoolExecutor(max_workers=8) as pool:
        resolved = [fut.result() for fut in [pool.submit(_resolve) for _ in range(8)]]

    assert len({id(svc) for svc in resolved}) == 1
    assert resolved[0]._rate_limit_per_minute == 7
