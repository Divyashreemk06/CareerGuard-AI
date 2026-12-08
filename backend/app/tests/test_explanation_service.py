from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import threading
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

import app.api.deps as deps
from app.api.deps import get_analysis_service, get_explanation_service
from app.core.config import Settings, get_settings
from app.core.exceptions import RateLimitedError
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.analysis import AnalysisCreateRequest, RedFlagSchema
from app.schemas.common import (
    ExplanationStatus,
    MlLabel,
    PostingType,
    RedFlagCode,
    RiskLevel,
    Severity,
    UserRole,
)
from app.services.analysis_service import AnalysisService
from app.services.explanation_service import (
    _FLAG_RECOMMENDATIONS,
    ExplanationInput,
    ExplanationService,
)
from app.services.rules_service import RulesService
from app.tests.test_analysis_service import _FakeMLService, _InMemoryAnalysisRepo


def _make_explanation_input(**overrides: Any) -> ExplanationInput:
    defaults: dict[str, Any] = {
        "posting_type": PostingType.INTERNSHIP,
        "job_title": "Software Engineering Intern",
        "company_name": "Acme Cloud Systems",
        "location": "Bengaluru",
        "salary_text": "INR 25,000/month",
        "contact_email": "careers@acmecloud.com",
        "contact_phone": None,
        "posting_url": "https://acmecloud.com/careers/intern",
        "description": "Build REST APIs and unit tests with engineering mentors.",
        "ml_label": MlLabel.LEGITIMATE,
        "ml_score": 0.18,
        "risk_level": RiskLevel.LOW,
        "red_flags": [],
    }
    defaults.update(overrides)
    return ExplanationInput(**defaults)


def test_explanation_is_deterministic_and_accurately_describes_uncalibrated_score() -> None:
    svc = ExplanationService()
    payload = _make_explanation_input()

    first = svc.generate(payload)
    second = svc.generate(payload)

    assert first == second
    assert first.status == ExplanationStatus.COMPLETED
    assert first.summary is not None
    assert "uncalibrated" in first.summary.lower()
    assert "guaranteed" not in first.summary.lower()
    assert len(first.recommendations) >= 2


def test_explanation_handles_all_risk_levels_disagreement_and_all_red_flags() -> None:
    svc = ExplanationService()

    # 1. Legitimate ML + high-severity flag -> disagreement & escalated medium risk
    upfront_flag = RedFlagSchema(
        code=RedFlagCode.UPFRONT_FEE_REQUESTED,
        severity=Severity.HIGH,
        message="Upfront payment requested.",
        evidence="registration fee",
    )
    disagreement = svc.generate(
        _make_explanation_input(
            ml_label=MlLabel.LEGITIMATE,
            ml_score=0.20,
            risk_level=RiskLevel.MEDIUM,
            red_flags=[upfront_flag],
        )
    )
    assert disagreement.status == ExplanationStatus.COMPLETED
    assert "escalating" in disagreement.summary.lower()
    assert any("fee" in rec.lower() for rec in disagreement.recommendations)

    # 2. Fake ML + zero red flags -> high risk explained without fabricating red flags
    no_flags_high = svc.generate(
        _make_explanation_input(
            ml_label=MlLabel.FAKE,
            ml_score=0.88,
            risk_level=RiskLevel.HIGH,
            red_flags=[],
        )
    )
    assert "no deterministic red-flag patterns were triggered" in no_flags_high.summary.lower()
    assert len(no_flags_high.recommendations) >= 2

    # 3. Every standardized RedFlagCode produces its mapped tailored recommendation
    for code in RedFlagCode:
        flag = RedFlagSchema(
            code=code,
            severity=Severity.MEDIUM,
            message="Test flag",
            evidence=None,
        )
        res = svc.generate(
            _make_explanation_input(
                ml_label=MlLabel.FAKE,
                ml_score=0.75,
                risk_level=RiskLevel.HIGH,
                red_flags=[flag],
            )
        )
        assert res.status == ExplanationStatus.COMPLETED
        assert _FLAG_RECOMMENDATIONS[code] in res.recommendations
        assert len(res.recommendations) >= 2


def test_legitimate_low_flag_medium_score_does_not_claim_rule_escalation() -> None:
    svc = ExplanationService()
    low_flag = RedFlagSchema(
        code=RedFlagCode.VAGUE_DESCRIPTION,
        severity=Severity.LOW,
        message="Posting description lacks concrete role details.",
        evidence="brief summary",
    )
    res = svc.generate(
        _make_explanation_input(
            ml_label=MlLabel.LEGITIMATE,
            ml_score=0.45,
            risk_level=RiskLevel.MEDIUM,
            red_flags=[low_flag],
        )
    )

    assert res.status == ExplanationStatus.COMPLETED
    summary_lower = res.summary.lower()
    assert "escalating" not in summary_lower
    assert "1 low-severity" in summary_lower
    assert "'medium'" in summary_lower


def test_non_finite_scores_handled_without_failure_or_fabricated_score() -> None:
    svc = ExplanationService()
    for bad_score in (float("nan"), float("inf"), float("-inf")):
        res = svc.generate(
            _make_explanation_input(
                ml_label=MlLabel.LEGITIMATE,
                ml_score=bad_score,
                risk_level=RiskLevel.LOW,
                red_flags=[],
            )
        )
        assert res.status == ExplanationStatus.COMPLETED
        assert res.summary is not None
        assert "unavailable (non-finite)" in res.summary.lower()
        assert "0%" not in res.summary
        assert "100%" not in res.summary
        assert math.isnan(bad_score) or math.isinf(bad_score)
        assert len(res.recommendations) >= 2


def test_recommendations_cap_prioritizes_high_severity_over_low_severity() -> None:
    svc = ExplanationService()
    low_codes = [
        RedFlagCode.VAGUE_DESCRIPTION,
        RedFlagCode.URGENCY_PRESSURE,
        RedFlagCode.FREE_EMAIL_DOMAIN,
        RedFlagCode.MISSING_COMPANY_INFO,
    ]
    high_codes = [
        RedFlagCode.UPFRONT_FEE_REQUESTED,
        RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED,
        RedFlagCode.INSTANT_OFFER_NO_INTERVIEW,
    ]
    flags = [
        RedFlagSchema(code=c, severity=Severity.LOW, message=f"Low {c.value}", evidence=None)
        for c in low_codes
    ] + [
        RedFlagSchema(code=c, severity=Severity.HIGH, message=f"High {c.value}", evidence=None)
        for c in high_codes
    ]

    res = svc.generate(
        _make_explanation_input(
            ml_label=MlLabel.FAKE,
            ml_score=0.90,
            risk_level=RiskLevel.HIGH,
            red_flags=flags,
        )
    )

    assert res.status == ExplanationStatus.COMPLETED
    assert len(res.recommendations) == 6
    for code in high_codes:
        assert _FLAG_RECOMMENDATIONS[code] in res.recommendations
    # High-severity recommendations appear before any low-severity ones
    high_indices = [res.recommendations.index(_FLAG_RECOMMENDATIONS[c]) for c in high_codes]
    present_low_indices = [
        res.recommendations.index(_FLAG_RECOMMENDATIONS[c])
        for c in low_codes
        if _FLAG_RECOMMENDATIONS[c] in res.recommendations
    ]
    assert max(high_indices) < min(present_low_indices)


def test_missing_optional_fields_handled_without_fabricating_fraud() -> None:
    svc = ExplanationService()
    result = svc.generate(
        _make_explanation_input(
            company_name=None,
            location=None,
            salary_text=None,
            contact_email=None,
            contact_phone=None,
            posting_url=None,
            ml_label=MlLabel.LEGITIMATE,
            ml_score=0.22,
            risk_level=RiskLevel.LOW,
            red_flags=[],
        )
    )

    assert result.status == ExplanationStatus.COMPLETED
    summary_lower = result.summary.lower()
    assert "company name" in summary_lower
    assert "recruiter email" in summary_lower
    assert "posting url" in summary_lower
    assert "legitimate" in summary_lower
    assert "decision-support signal rather than proof of authenticity or fraud" in summary_lower


def test_explanation_failure_still_persists_analysis_with_original_verdict(
    tmp_path: Path,
) -> None:
    class _FailingExplanationService(ExplanationService):
        def generate(self, _data: ExplanationInput):
            raise RuntimeError("Unexpected explanation formatting error")

    repo = _InMemoryAnalysisRepo()
    ml_stub = _FakeMLService(loaded=True, label=MlLabel.FAKE, probability=0.84)
    svc = AnalysisService(
        repo=repo,
        ml_service=ml_stub,
        rules_service=RulesService(),
        settings=Settings(
            model_path=str(tmp_path / "m.pkl"),
            model_threshold_path=str(tmp_path / "t.pkl"),
            model_metadata_path=str(tmp_path / "meta.json"),
        ),
        explanation_service=_FailingExplanationService(),
    )

    req = AnalysisCreateRequest(
        posting_type=PostingType.JOB,
        job_title="Urgent Data Entry Operator",
        company_name=None,
        description=(
            "Work from home with no interview required. Pay a registration fee of Rs 1,500 "
            "and send your Aadhaar details today to get started immediately."
        ),
    )

    user_id = uuid4()
    created = svc.create_analysis(user_id, req)

    # Original ML result, risk level, and red flags are preserved; explanation is marked failed.
    assert created.ml_result.label == MlLabel.FAKE
    assert created.ml_result.fake_probability == 0.84
    assert created.risk_level == RiskLevel.HIGH
    assert any(f.code == RedFlagCode.UPFRONT_FEE_REQUESTED for f in created.red_flags)
    assert created.explanation.status == ExplanationStatus.FAILED
    assert created.explanation.summary is None
    assert created.explanation.recommendations == []

    # Retrying when generation fails again still returns status="failed" cleanly
    retried = svc.retry_explanation(user_id, created.id)
    assert retried.explanation.status == ExplanationStatus.FAILED
    assert retried.explanation.summary is None
    assert retried.explanation.recommendations == []

    # Failed retry remains retryable and succeeds once generation recovers
    recovered_svc = AnalysisService(
        repo=repo,
        ml_service=ml_stub,
        rules_service=RulesService(),
        settings=svc._settings,
        explanation_service=ExplanationService(daily_retry_limit=5),
    )
    recovered = recovered_svc.retry_explanation(user_id, created.id)
    assert recovered.explanation.status == ExplanationStatus.COMPLETED
    assert recovered.explanation.summary is not None
    assert len(recovered.explanation.recommendations) >= 2


def test_retry_limiter_rolling_24h_thread_safety_and_non_consumption_on_404_409(
    tmp_path: Path,
) -> None:
    # 1. Rolling 24-hour window expiry + thread safety
    limiter = ExplanationService(daily_retry_limit=3)
    user_id = uuid4()
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(limiter.check_and_record_retry, user_id, t0) for _ in range(6)]
        results = []
        for fut in futures:
            try:
                fut.result()
                results.append("ok")
            except RateLimitedError:
                results.append("limited")

    assert results.count("ok") == 3
    assert results.count("limited") == 3

    # After 24h + 1s, old attempts expire and retries succeed again
    t_next_day = t0 + timedelta(hours=24, seconds=1)
    other_user = uuid4()
    limiter.check_and_record_retry(other_user, t_next_day)
    # Pruning cleans up expired user entries rather than leaving empty keys behind
    assert user_id not in limiter._retry_timestamps
    assert other_user in limiter._retry_timestamps
    limiter.check_and_record_retry(user_id, t_next_day)

    # 2. HTTP endpoint test: 404 (missing or cross-user) and 409 (completed or pending)
    # do NOT consume retry quota; genuine retries enforce 429
    repo = _InMemoryAnalysisRepo()
    exp_svc = ExplanationService(daily_retry_limit=2)
    analysis_svc = AnalysisService(
        repo=repo,
        ml_service=_FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.20),
        rules_service=RulesService(),
        settings=Settings(
            model_path=str(tmp_path / "m.pkl"),
            model_threshold_path=str(tmp_path / "t.pkl"),
            model_metadata_path=str(tmp_path / "meta.json"),
            explanation_retry_limit=2,
        ),
        explanation_service=exp_svc,
    )

    created = analysis_svc.create_analysis(
        user_id,
        AnalysisCreateRequest(
            posting_type=PostingType.INTERNSHIP,
            job_title="Python Backend Intern",
            company_name="Acme Corp",
            description=(
                "Build backend services with FastAPI, write tests, review code, and collaborate "
                "with engineering mentors throughout the internship."
            ),
        ),
    )
    other_owner_analysis = analysis_svc.create_analysis(
        uuid4(),
        AnalysisCreateRequest(
            posting_type=PostingType.JOB,
            job_title="QA Engineer",
            company_name="Other Corp",
            description=(
                "Write automated integration tests for our web platform and report defects "
                "in sprint planning meetings."
            ),
        ),
    )

    app = create_app(
        Settings(
            model_path=str(tmp_path / "missing_m.pkl"),
            model_threshold_path=str(tmp_path / "missing_t.pkl"),
            model_metadata_path=str(tmp_path / "missing_meta.json"),
            explanation_retry_limit=2,
        )
    )
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )
    app.dependency_overrides[get_analysis_service] = lambda: analysis_svc

    with TestClient(app) as client:
        # 404 (missing ID and another user's existing analysis) must NOT consume retry quota
        for _ in range(3):
            missing_resp = client.post(f"/api/v1/analyses/{uuid4()}/explanation")
            assert missing_resp.status_code == 404
            cross_user_resp = client.post(f"/api/v1/analyses/{other_owner_analysis.id}/explanation")
            assert cross_user_resp.status_code == 404

        # 409 (already completed and pending) must NOT consume retry quota
        for _ in range(3):
            conflict_resp = client.post(f"/api/v1/analyses/{created.id}/explanation")
            assert conflict_resp.status_code == 409
            assert conflict_resp.json()["error"]["code"] == "CONFLICT"

        repo.rows[str(created.id)]["explanation_status"] = ExplanationStatus.PENDING.value
        for _ in range(3):
            pending_resp = client.post(f"/api/v1/analyses/{created.id}/explanation")
            assert pending_resp.status_code == 409
            assert pending_resp.json()["error"]["code"] == "CONFLICT"

        # Genuine retry #1 (from failed -> completed)
        repo.rows[str(created.id)]["explanation_status"] = ExplanationStatus.FAILED.value
        retry_1 = client.post(f"/api/v1/analyses/{created.id}/explanation")
        assert retry_1.status_code == 200
        assert retry_1.json()["explanation"]["status"] == "completed"

        # Genuine retry #2 (from skipped -> completed)
        repo.rows[str(created.id)]["explanation_status"] = ExplanationStatus.SKIPPED.value
        retry_2 = client.post(f"/api/v1/analyses/{created.id}/explanation")
        assert retry_2.status_code == 200
        assert retry_2.json()["explanation"]["status"] == "completed"

        # Genuine retry #3 -> exceeds limit of 2 -> 429 RATE_LIMITED
        repo.rows[str(created.id)]["explanation_status"] = ExplanationStatus.FAILED.value
        retry_3 = client.post(f"/api/v1/analyses/{created.id}/explanation")
        assert retry_3.status_code == 429
        assert retry_3.json()["error"]["code"] == "RATE_LIMITED"


def test_lifespan_and_real_deps_share_single_explanation_service_instance(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    settings = Settings(
        model_path=str(tmp_path / "missing_m.pkl"),
        model_threshold_path=str(tmp_path / "missing_t.pkl"),
        model_metadata_path=str(tmp_path / "missing_meta.json"),
        explanation_retry_limit=2,
    )
    repo = _InMemoryAnalysisRepo()
    user_id = uuid4()

    # Exercise real get_analysis_service -> get_explanation_service dependency chain
    monkeypatch.setattr(deps, "AnalysisRepository", lambda _factory: repo)

    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    with TestClient(app) as client:
        assert isinstance(app.state.explanation_service, ExplanationService)
        lifespan_instance = app.state.explanation_service
        assert lifespan_instance._daily_retry_limit == 2

        seed_service = AnalysisService(
            repo=repo,
            ml_service=_FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.22),
            rules_service=RulesService(),
            settings=settings,
            explanation_service=lifespan_instance,
        )
        created = seed_service.create_analysis(
            user_id,
            AnalysisCreateRequest(
                posting_type=PostingType.INTERNSHIP,
                job_title="Backend Engineering Intern",
                company_name="Acme Corp",
                description=(
                    "Work with our backend engineering team to build tested FastAPI endpoints "
                    "and participate in architecture reviews."
                ),
            ),
        )

        # Trigger retries through the un-overridden FastAPI dependency chain
        repo.rows[str(created.id)]["explanation_status"] = ExplanationStatus.FAILED.value
        r1 = client.post(f"/api/v1/analyses/{created.id}/explanation")
        assert r1.status_code == 200

        repo.rows[str(created.id)]["explanation_status"] = ExplanationStatus.SKIPPED.value
        r2 = client.post(f"/api/v1/analyses/{created.id}/explanation")
        assert r2.status_code == 200

        repo.rows[str(created.id)]["explanation_status"] = ExplanationStatus.FAILED.value
        r3 = client.post(f"/api/v1/analyses/{created.id}/explanation")
        assert r3.status_code == 429
        assert app.state.explanation_service is lifespan_instance


def test_get_explanation_service_fallback_initialization_is_thread_safe(
    tmp_path: Path,
) -> None:
    app_without_lifespan = FastAPI()
    settings = Settings(
        model_path=str(tmp_path / "m.pkl"),
        model_threshold_path=str(tmp_path / "t.pkl"),
        model_metadata_path=str(tmp_path / "meta.json"),
        explanation_retry_limit=4,
    )
    fake_request = SimpleNamespace(app=app_without_lifespan)
    barrier = threading.Barrier(8)

    def _resolve() -> ExplanationService:
        barrier.wait()
        return get_explanation_service(fake_request, settings=settings)

    with ThreadPoolExecutor(max_workers=8) as pool:
        resolved = [fut.result() for fut in [pool.submit(_resolve) for _ in range(8)]]

    assert len({id(svc) for svc in resolved}) == 1
    assert resolved[0]._daily_retry_limit == 4
