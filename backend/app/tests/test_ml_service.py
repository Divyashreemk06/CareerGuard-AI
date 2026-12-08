import json
from pathlib import Path

from fastapi.testclient import TestClient
import joblib
import numpy as np
import pytest

from app.core.config import Settings, get_settings
from app.core.exceptions import ModelUnavailableError
from app.main import create_app
from app.schemas.common import MlLabel
from app.services.ml_service import MLService


class _ScoreStubModel:
    """Minimal estimator stub for testing raw decision_function vs threshold boundaries."""

    classes_ = np.array([0, 1])

    def __init__(self, score: float) -> None:
        self._score = score

    def decision_function(self, _texts: list[str]) -> np.ndarray:
        return np.array([self._score])


def test_real_ml_artifacts_load_and_predict_genuine_vs_fake() -> None:
    settings = get_settings()
    service = MLService(
        model_path=settings.resolved_model_path,
        threshold_path=settings.resolved_model_threshold_path,
        metadata_path=settings.resolved_model_metadata_path,
    )

    assert service.load() is True
    assert service.is_loaded is True
    assert service.decision_threshold == pytest.approx(-0.07895962919957555)

    genuine_text = MLService.build_input_text(
        job_title="Software Engineering Intern",
        company_name="Acme Cloud Systems",
        location="Bengaluru, India",
        salary_text="INR 25,000/month",
        description=(
            "Join our backend engineering team to build REST APIs with Python and PostgreSQL, "
            "write unit tests, participate in code reviews, and collaborate with senior mentors. "
            "Selection includes an online coding assessment and two technical interviews."
        ),
    )
    genuine_score = service.decision_score(genuine_text)
    genuine_label, genuine_unit_score = service.predict(genuine_text)
    assert genuine_score < service.decision_threshold
    assert genuine_label == MlLabel.LEGITIMATE
    assert 0.0 <= genuine_unit_score < 0.5

    fraud_text = MLService.build_input_text(
        job_title="Urgent Data Entry Work From Home",
        company_name=None,
        location="Remote",
        salary_text="Earn 50000 weekly guaranteed",
        description=(
            "No interview required, immediate joining today! Earn guaranteed income typing "
            "forms from home. Contact hr.fastcash@gmail.com or WhatsApp only. Pay Rs 1,500 "
            "refundable registration and security deposit fee before receiving offer letter."
        ),
    )
    fraud_score = service.decision_score(fraud_text)
    fraud_label, fraud_unit_score = service.predict(fraud_text)
    assert fraud_score >= service.decision_threshold
    assert fraud_label == MlLabel.FAKE
    assert 0.5 <= fraud_unit_score <= 1.0


def test_raw_decision_score_compared_directly_against_raw_threshold(tmp_path: Path) -> None:
    threshold_path = tmp_path / "decision_threshold.pkl"
    model_path = tmp_path / "dummy_model.pkl"
    joblib.dump(-0.07895962919957555, threshold_path)
    model_path.write_bytes(b"placeholder")

    service = MLService(model_path=model_path, threshold_path=threshold_path)

    # -0.05 is negative, yet >= -0.07895962919957555 -> must be classified FAKE.
    service._model = _ScoreStubModel(-0.05)
    service._threshold = -0.07895962919957555
    service._metadata = service._build_default_metadata(service._model, service._threshold)
    label_above, score_above = service.predict("sample")
    assert label_above == MlLabel.FAKE
    assert score_above >= 0.5

    # -0.10 is < -0.07895962919957555 -> must be LEGITIMATE (even though sigmoid(-0.10) > -0.07896).
    service._model = _ScoreStubModel(-0.10)
    label_below, score_below = service.predict("sample")
    assert label_below == MlLabel.LEGITIMATE
    assert score_below < 0.5


def test_missing_model_or_threshold_handled_gracefully(tmp_path: Path) -> None:
    settings = get_settings()

    # Missing model file, valid threshold path
    missing_model_svc = MLService(
        model_path=tmp_path / "nonexistent_model.pkl",
        threshold_path=settings.resolved_model_threshold_path,
    )
    assert missing_model_svc.load() is False
    assert missing_model_svc.is_loaded is False
    with pytest.raises(ModelUnavailableError):
        missing_model_svc.predict("test posting")

    # Valid model file, missing threshold file
    missing_threshold_svc = MLService(
        model_path=settings.resolved_model_path,
        threshold_path=tmp_path / "nonexistent_threshold.pkl",
    )
    assert missing_threshold_svc.load() is False
    assert missing_threshold_svc.is_loaded is False
    with pytest.raises(ModelUnavailableError):
        missing_threshold_svc.get_model_info()


def test_health_and_model_info_endpoints_with_real_artifacts() -> None:
    app = create_app()
    with TestClient(app) as client:
        health = client.get("/api/v1/health")
        info = client.get("/api/v1/model/info")

    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["model_loaded"] is True

    assert info.status_code == 200
    body = info.json()
    assert body["model_version"] == "final-svm-tfidf-v1"
    assert body["algorithm"] == "TfidfVectorizer + LinearSVC"
    assert body["trained_at"] is None
    assert body["dataset_name"] == "fake_job_postings.csv"
    assert body["dataset_source"] == "victor/real-or-fake-fake-jobposting-prediction"
    assert body["classes"] == ["legitimate", "fake"]
    assert body["input_fields"] == [
        "title",
        "company_profile",
        "description",
        "requirements",
        "benefits",
        "department",
        "industry",
        "function",
        "employment_type",
        "required_education",
        "required_experience",
        "salary_range",
        "location",
    ]
    assert body["decision_threshold"] == pytest.approx(-0.07895962919957555)
    assert body["is_calibrated_probability"] is False

    assert body["dataset_summary"]["total_records"] == 17880
    assert body["dataset_summary"]["genuine_records"] == 17014
    assert body["dataset_summary"]["fraudulent_records"] == 866
    assert body["dataset_summary"]["exact_duplicate_rows"] == 0
    assert body["dataset_summary"]["duplicate_combined_text_records"] == 292
    assert body["dataset_summary"]["unique_combined_text_records"] == 17588

    assert body["evaluation_split"]["duplicate_aware"] is True
    assert body["evaluation_split"]["train_records"] == 14299
    assert body["evaluation_split"]["test_records"] == 3581
    assert body["evaluation_split"]["train_genuine"] == 13607
    assert body["evaluation_split"]["train_fraudulent"] == 692
    assert body["evaluation_split"]["test_genuine"] == 3407
    assert body["evaluation_split"]["test_fraudulent"] == 174
    assert body["evaluation_split"]["duplicate_combined_texts_across_train_test"] == 0

    assert body["training_config"]["scikit_learn_version"] is None
    assert body["metrics"]["evaluation_scope"] == "final_exported_model_duplicate_aware_test_split"
    assert body["metrics"]["accuracy"] == pytest.approx(0.9907846970120078)
    assert body["metrics"]["fraud_precision"] == pytest.approx(0.937888198757764)
    assert body["metrics"]["fraud_recall"] == pytest.approx(0.867816091954023)
    assert body["metrics"]["fraud_f1"] == pytest.approx(0.9014925373134328)
    assert body["metrics"]["genuine_precision"] == pytest.approx(0.9932748538011696)
    assert body["metrics"]["genuine_recall"] == pytest.approx(0.9970648664514236)
    assert body["metrics"]["genuine_f1"] == pytest.approx(0.9951662516478688)
    assert body["metrics"]["macro_f1"] == pytest.approx(0.9483293944806508)
    assert body["metrics"]["weighted_f1"] == pytest.approx(0.9906146665336013)
    assert body["metrics"]["pr_auc"] == pytest.approx(0.9490133598428863)
    assert body["metrics"]["confusion_matrix"] == [[3397, 10], [23, 151]]
    assert body["metrics"]["earlier_experiment_cell46"]["confusion_matrix"] == [[3393, 14], [21, 153]]
    assert len(body["limitations"]) >= 3


def test_model_info_handles_missing_and_minimal_optional_metadata(tmp_path: Path) -> None:
    real_settings = get_settings()

    # 1. Missing model_metadata.json falls back cleanly without using .pkl mtime as trained_at
    fallback_service = MLService(
        model_path=real_settings.resolved_model_path,
        threshold_path=real_settings.resolved_model_threshold_path,
        metadata_path=tmp_path / "nonexistent_metadata.json",
    )
    assert fallback_service.load() is True
    fallback_info = fallback_service.get_model_info()
    assert fallback_info.trained_at is None
    assert fallback_info.dataset_name is None
    assert fallback_info.metrics is None
    assert fallback_info.is_calibrated_probability is False
    assert fallback_info.decision_threshold == pytest.approx(-0.07895962919957555)

    # 2. Minimal model_metadata.json omitting all optional fields exposes API safely
    minimal_metadata_path = tmp_path / "minimal_metadata.json"
    minimal_metadata_path.write_text(
        json.dumps(
            {
                "model_version": "minimal-v1",
                "algorithm": "LinearSVC",
                "classes": ["legitimate", "fake"],
                "input_format": "title + description",
            }
        ),
        encoding="utf-8",
    )
    app = create_app(
        Settings(
            _env_file=None,
            model_path=str(real_settings.resolved_model_path),
            model_threshold_path=str(real_settings.resolved_model_threshold_path),
            model_metadata_path=str(minimal_metadata_path),
            cors_allowed_origins="http://localhost:5173",
            supabase_url="https://example.supabase.co",
            supabase_jwt_secret="test-secret-key-with-sufficient-length-32chars",
        )
    )
    with TestClient(app) as client:
        resp = client.get("/api/v1/model/info")

    assert resp.status_code == 200
    body = resp.json()
    assert body["model_version"] == "minimal-v1"
    assert body["trained_at"] is None
    assert body["dataset_name"] is None
    assert body["dataset_source"] is None
    assert body["metrics"] is None
    assert body["dataset_summary"] is None
    assert body["evaluation_split"] is None
    assert body["training_config"] is None
    assert body["limitations"] is None
    assert body["notes"] is None
    assert body["is_calibrated_probability"] is False
    assert body["decision_threshold"] == pytest.approx(-0.07895962919957555)


def test_invalid_metadata_file_marks_model_unavailable(tmp_path: Path) -> None:
    real_settings = get_settings()
    bad_metadata_path = tmp_path / "bad_metadata.json"
    bad_metadata_path.write_text(
        json.dumps({"model_version": "broken-v1"}),
        encoding="utf-8",
    )

    service = MLService(
        model_path=real_settings.resolved_model_path,
        threshold_path=real_settings.resolved_model_threshold_path,
        metadata_path=bad_metadata_path,
    )
    assert service.load() is False
    assert service.is_loaded is False
    assert service.load_error is not None
    with pytest.raises(ModelUnavailableError):
        service.get_model_info()


def test_build_input_text_exact_13_field_order_and_missing_html_behavior() -> None:
    # Exact 13-field order: title -> company_profile -> description -> requirements -> benefits ->
    # department -> industry -> function -> employment_type -> required_education ->
    # required_experience -> salary_range -> location.
    full_text = MLService.build_input_text(
        job_title="01_TITLE",
        company_name="SECRET_COMPANY_NAME_EXCLUDED",
        company_profile="02_COMPANY_PROFILE &amp; <br> mission",
        description="03_DESCRIPTION &nbsp; details",
        requirements="04_REQUIREMENTS",
        benefits="05_BENEFITS",
        department="06_DEPARTMENT",
        industry="07_INDUSTRY",
        function="08_FUNCTION",
        employment_type="09_EMPLOYMENT_TYPE",
        required_education="10_REQUIRED_EDUCATION",
        required_experience="11_REQUIRED_EXPERIENCE",
        salary_text="12_SALARY_RANGE",
        location="13_LOCATION",
    )
    assert "SECRET_COMPANY_NAME_EXCLUDED" not in full_text
    assert full_text == (
        "01_TITLE 02_COMPANY_PROFILE &amp; <br> mission 03_DESCRIPTION &nbsp; details "
        "04_REQUIREMENTS 05_BENEFITS 06_DEPARTMENT 07_INDUSTRY 08_FUNCTION "
        "09_EMPLOYMENT_TYPE 10_REQUIRED_EDUCATION 11_REQUIRED_EXPERIENCE "
        "12_SALARY_RANGE 13_LOCATION"
    )

    # None / whitespace-only values must be omitted cleanly without "None", "nan", or "null".
    sparse_text = MLService.build_input_text(
        job_title="Analyst",
        company_name="Acme Ltd",
        company_profile="   ",
        description="Analyze metrics cleanly.",
        requirements=None,
        benefits="\t\n",
        salary_text=None,
        location="Remote",
    )
    assert sparse_text == "Analyst Analyze metrics cleanly. Remote"
    assert "Acme Ltd" not in sparse_text
    for bad_token in ("None", "nan", "null"):
        assert bad_token not in sparse_text
