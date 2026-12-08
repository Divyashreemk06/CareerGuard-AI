from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_analysis_service
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ConflictError,
    InternalServerError,
    ModelUnavailableError,
    NotFoundError,
    RateLimitedError,
)
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisSummaryResponse,
    FeedbackUpsertRequest,
    MlResultSchema,
)
from app.schemas.common import (
    ExplanationStatus,
    MlLabel,
    PostingType,
    RedFlagCode,
    RiskLevel,
    UserRole,
)
from app.services.analysis_service import AnalysisService
from app.services.ml_service import MLService
from app.services.rules_service import RulesService


class _InMemoryAnalysisRepo:
    """In-memory test double mirroring AnalysisRepository methods without live Supabase."""

    def __init__(self, recent_count: int = 0, fail_on_create: bool = False) -> None:
        self.recent_count = recent_count
        self.fail_on_create = fail_on_create
        self.rows: dict[str, dict[str, Any]] = {}
        self.last_created_data: dict[str, Any] | None = None
        self.last_created_flags: list[dict[str, Any]] | None = None

    def count_recent_by_user(self, _user_id: UUID, _since: datetime) -> int:
        return self.recent_count

    def create_analysis(
        self,
        analysis_data: dict[str, Any],
        red_flags: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if self.fail_on_create:
            raise RuntimeError("Simulated Supabase write failure")
        self.last_created_data = analysis_data
        self.last_created_flags = red_flags
        analysis_id = str(uuid4())
        now = datetime.now(timezone.utc)
        row = {
            "id": analysis_id,
            **analysis_data,
            "analysis_red_flags": red_flags,
            "analysis_feedback": [],
            "created_at": now.isoformat(),
        }
        self.rows[analysis_id] = row
        return row

    def get_by_id_for_user(self, analysis_id: UUID, user_id: UUID) -> dict[str, Any] | None:
        row = self.rows.get(str(analysis_id))
        if row and row["user_id"] == str(user_id):
            return row
        return None

    def list_for_user(self, user_id: UUID, page: int, page_size: int, **_filters) -> tuple[list[dict[str, Any]], int]:
        items = [r for r in self.rows.values() if r["user_id"] == str(user_id)]
        offset = (page - 1) * page_size
        return items[offset : offset + page_size], len(items)

    def delete_for_user(self, analysis_id: UUID, user_id: UUID) -> bool:
        row = self.rows.get(str(analysis_id))
        if row and row["user_id"] == str(user_id):
            del self.rows[str(analysis_id)]
            return True
        return False

    def update_explanation(
        self,
        analysis_id: UUID,
        user_id: UUID,
        status: str,
        summary: str | None,
        recommendations: list[str],
    ) -> dict[str, Any] | None:
        row = self.get_by_id_for_user(analysis_id, user_id)
        if not row:
            return None
        row["explanation_status"] = status
        row["explanation_summary"] = summary
        row["explanation_recommendations"] = recommendations
        return row

    def upsert_feedback(
        self,
        analysis_id: UUID,
        user_id: UUID,
        is_correct: bool,
        comment: str | None,
    ) -> dict[str, Any]:
        row = self.get_by_id_for_user(analysis_id, user_id)
        feedback_row = {
            "analysis_id": str(analysis_id),
            "user_id": str(user_id),
            "is_correct": is_correct,
            "comment": comment,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if row is not None:
            row["analysis_feedback"] = [feedback_row]
        return feedback_row


class _FakeMLService:
    """Deterministic MLService stub for testing disagreement, escalation, and unavailability."""

    def __init__(
        self,
        loaded: bool = True,
        label: MlLabel = MlLabel.LEGITIMATE,
        probability: float = 0.2,
    ) -> None:
        self._loaded = loaded
        self._label = label
        self._probability = probability
        self.last_input_text: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    @property
    def model_version(self) -> str:
        if not self._loaded:
            raise ModelUnavailableError("ML model is not loaded.")
        return "test-svm-v1"

    def predict(self, text: str) -> tuple[MlLabel, float]:
        if not self._loaded:
            raise ModelUnavailableError("ML model is not loaded.")
        self.last_input_text = text
        return self._label, self._probability


def _load_real_ml_service() -> MLService:
    settings = get_settings()
    svc = MLService(
        model_path=settings.resolved_model_path,
        threshold_path=settings.resolved_model_threshold_path,
        metadata_path=settings.resolved_model_metadata_path,
    )
    assert svc.load() is True
    return svc


def _clean_request(**overrides) -> AnalysisCreateRequest:
    data = {
        "posting_type": PostingType.INTERNSHIP,
        "job_title": "Software Engineering Intern",
        "company_name": "Acme Cloud Systems Pvt Ltd",
        "location": "Bengaluru",
        "salary_text": "INR 25,000/month",
        "contact_email": "careers@acmecloud.com",
        "contact_phone": None,
        "posting_url": "https://acmecloud.com/careers/swe-intern",
        "description": (
            "Join our backend platform engineering team to build scalable REST APIs with "
            "Python, FastAPI, and PostgreSQL. You will write automated unit and integration "
            "tests, participate in peer code reviews, document service interfaces, and "
            "collaborate closely with senior mentors during weekly sprint planning. "
            "Selection includes an online coding exercise and two technical interviews."
        ),
    }
    data.update(overrides)
    return AnalysisCreateRequest(**data)


def test_create_analysis_legitimate_posting_with_no_red_flags() -> None:
    ml_service = _load_real_ml_service()
    repo = _InMemoryAnalysisRepo()
    service = AnalysisService(repo, ml_service, RulesService(), get_settings())

    result = service.create_analysis(uuid4(), _clean_request())

    assert result.ml_result.label == MlLabel.LEGITIMATE
    assert 0.0 <= result.ml_result.fake_probability < 0.5
    assert result.red_flags == []
    assert result.risk_level == RiskLevel.LOW
    assert result.explanation.status == ExplanationStatus.COMPLETED
    assert isinstance(result.explanation.summary, str) and len(result.explanation.summary) > 20
    assert len(result.explanation.recommendations) >= 1
    assert result.feedback is None
    assert repo.last_created_data is not None
    assert repo.last_created_flags == []


def test_create_analysis_fake_posting_with_multiple_red_flags() -> None:
    ml_service = _load_real_ml_service()
    repo = _InMemoryAnalysisRepo()
    service = AnalysisService(repo, ml_service, RulesService(), get_settings())

    payload = _clean_request(
        job_title="Urgent Data Entry Work From Home",
        company_name=None,
        location="Remote",
        salary_text="Earn 50000 weekly guaranteed",
        contact_email="hr.fastcash@gmail.com",
        posting_url="https://bit.ly/fast-job",
        description=(
            "No interview required, immediate joining today! Earn guaranteed income typing "
            "forms from home. Contact hr.fastcash@gmail.com or WhatsApp only. Pay Rs 1,500 "
            "refundable registration and security deposit fee before receiving offer letter."
        ),
    )

    result = service.create_analysis(uuid4(), payload)

    assert result.ml_result.label == MlLabel.FAKE
    assert result.ml_result.fake_probability >= 0.5
    flag_codes = {flag.code for flag in result.red_flags}
    assert RedFlagCode.UPFRONT_FEE_REQUESTED in flag_codes
    assert RedFlagCode.INSTANT_OFFER_NO_INTERVIEW in flag_codes
    assert RedFlagCode.MESSAGING_APP_CONTACT_ONLY in flag_codes
    assert RedFlagCode.FREE_EMAIL_DOMAIN in flag_codes
    assert RedFlagCode.MISSING_COMPANY_INFO in flag_codes
    assert RedFlagCode.SUSPICIOUS_URL in flag_codes
    assert result.risk_level == RiskLevel.HIGH


def test_ml_and_rules_disagreement_preserves_distinct_fields() -> None:
    # Case 1: ML predicts legitimate (low score 0.18), 1 high-severity rule triggers -> MEDIUM risk.
    repo_1 = _InMemoryAnalysisRepo()
    svc_1 = AnalysisService(
        repo_1,
        _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.18),
        RulesService(),
        get_settings(),
    )
    res_1 = svc_1.create_analysis(
        uuid4(),
        _clean_request(
            description=(
                f"{_clean_request().description} Candidates must pay a registration fee upfront."
            )
        ),
    )
    assert res_1.ml_result.label == MlLabel.LEGITIMATE
    assert res_1.ml_result.fake_probability == 0.18
    assert any(f.code == RedFlagCode.UPFRONT_FEE_REQUESTED for f in res_1.red_flags)
    assert res_1.risk_level == RiskLevel.MEDIUM

    # Case 2: ML predicts fake (high score 0.85), 0 red flags trigger -> ML stays FAKE, risk is HIGH.
    repo_2 = _InMemoryAnalysisRepo()
    svc_2 = AnalysisService(
        repo_2,
        _FakeMLService(loaded=True, label=MlLabel.FAKE, probability=0.85),
        RulesService(),
        get_settings(),
    )
    res_2 = svc_2.create_analysis(uuid4(), _clean_request())
    assert res_2.ml_result.label == MlLabel.FAKE
    assert res_2.red_flags == []
    assert res_2.risk_level == RiskLevel.HIGH


def test_risk_level_escalates_to_high_on_two_high_flags_despite_low_ml_score() -> None:
    repo = _InMemoryAnalysisRepo()
    svc = AnalysisService(
        repo,
        _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.12),
        RulesService(),
        get_settings(),
    )
    payload = _clean_request(
        description=(
            f"{_clean_request().description} Pay a processing fee and share your Aadhaar and OTP."
        )
    )

    result = svc.create_analysis(uuid4(), payload)
    assert result.ml_result.label == MlLabel.LEGITIMATE
    assert result.risk_level == RiskLevel.HIGH


def test_missing_optional_fields_handled_safely() -> None:
    ml_stub = _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.25)
    repo = _InMemoryAnalysisRepo()
    svc = AnalysisService(repo, ml_stub, RulesService(), get_settings())

    payload = AnalysisCreateRequest(
        posting_type=PostingType.JOB,
        job_title="Junior Python Developer",
        company_name=None,
        location=None,
        salary_text=None,
        contact_email=None,
        contact_phone=None,
        posting_url=None,
        description=(
            "Develop backend web services, maintain SQL queries, write unit tests, and work "
            "with senior engineers across sprint cycles in an established engineering group."
        ),
    )

    result = svc.create_analysis(uuid4(), payload)
    assert result.company_name is None
    assert result.location is None
    assert result.posting_url is None
    assert ml_stub.last_input_text is not None
    assert ml_stub.last_input_text.startswith("Junior Python Developer Develop backend")
    assert any(f.code == RedFlagCode.MISSING_COMPANY_INFO for f in result.red_flags)


def test_ml_model_unavailable_raises_503_before_persistence() -> None:
    repo = _InMemoryAnalysisRepo()
    svc = AnalysisService(
        repo,
        _FakeMLService(loaded=False),
        RulesService(),
        get_settings(),
    )

    with pytest.raises(ModelUnavailableError):
        svc.create_analysis(uuid4(), _clean_request())
    assert repo.last_created_data is None


def test_repository_failure_and_daily_rate_limit_handling() -> None:
    # Repository write failure -> 500 InternalServerError
    failing_repo = _InMemoryAnalysisRepo(fail_on_create=True)
    svc_fail = AnalysisService(
        failing_repo,
        _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.20),
        RulesService(),
        get_settings(),
    )
    with pytest.raises(InternalServerError):
        svc_fail.create_analysis(uuid4(), _clean_request())

    # Daily limit reached -> 429 RateLimitedError
    limited_repo = _InMemoryAnalysisRepo(recent_count=20)
    svc_limited = AnalysisService(
        limited_repo,
        _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.20),
        RulesService(),
        get_settings(),
    )
    with pytest.raises(RateLimitedError):
        svc_limited.create_analysis(uuid4(), _clean_request())


def test_history_detail_feedback_retry_delete_and_api_route(tmp_path: Path) -> None:
    user_id = uuid4()
    other_user_id = uuid4()
    repo = _InMemoryAnalysisRepo()
    svc = AnalysisService(
        repo,
        _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.22),
        RulesService(),
        Settings(
            model_path=str(tmp_path / "m.pkl"),
            model_threshold_path=str(tmp_path / "t.pkl"),
            model_metadata_path=str(tmp_path / "meta.json"),
        ),
    )

    created = svc.create_analysis(user_id, _clean_request())
    fetched = svc.get_analysis(user_id, created.id)
    assert fetched.id == created.id

    with pytest.raises(NotFoundError):
        svc.get_analysis(other_user_id, created.id)

    listed = svc.list_analyses(user_id, page=1, page_size=10)
    assert listed.total_items == 1
    assert listed.items[0].id == created.id
    assert listed.items[0].has_feedback is False

    feedback = svc.upsert_feedback(
        user_id,
        created.id,
        FeedbackUpsertRequest(is_correct=True, comment="Looks accurate."),
    )
    assert feedback.is_correct is True

    # Completed explanation -> retry must raise 409 ConflictError
    with pytest.raises(ConflictError):
        svc.retry_explanation(user_id, created.id)

    # Simulate failed explanation -> retry succeeds and marks explanation completed
    repo.rows[str(created.id)]["explanation_status"] = ExplanationStatus.FAILED.value
    repo.rows[str(created.id)]["explanation_summary"] = None
    repo.rows[str(created.id)]["explanation_recommendations"] = []
    retried = svc.retry_explanation(user_id, created.id)
    assert retried.explanation.status == ExplanationStatus.COMPLETED
    assert retried.explanation.summary is not None
    assert len(retried.explanation.recommendations) >= 1

    svc.delete_analysis(user_id, created.id)
    with pytest.raises(NotFoundError):
        svc.delete_analysis(user_id, created.id)

    # Verify POST /api/v1/analyses HTTP response shape via FastAPI TestClient
    app = create_app(
        Settings(
            model_path=str(tmp_path / "missing_m.pkl"),
            model_threshold_path=str(tmp_path / "missing_t.pkl"),
            model_metadata_path=str(tmp_path / "missing_meta.json"),
        )
    )
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Test Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )
    app.dependency_overrides[get_analysis_service] = lambda: svc

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/analyses",
            json={
                "posting_type": "internship",
                "job_title": "Backend Intern",
                "company_name": "Acme Corp",
                "description": (
                    "Build APIs with FastAPI, write tests, review code, and collaborate with "
                    "mentors across engineering sprints."
                ),
            },
        )

    assert resp.status_code == 201
    body = resp.json()
    assert body["ml_result"]["label"] == "legitimate"
    assert body["risk_level"] == "low"
    assert body["explanation"]["status"] == "completed"
    assert isinstance(body["explanation"]["summary"], str)
    assert len(body["explanation"]["recommendations"]) >= 1
    assert body["feedback"] is None


def test_analysis_repository_search_sanitizes_postgrest_delimiters() -> None:
    from app.db.repositories import AnalysisRepository

    captured_or_filters: list[str] = []

    class _QueryStub:
        def select(self, *_args, **_kwargs):
            return self

        def eq(self, *_args, **_kwargs):
            return self

        def gte(self, *_args, **_kwargs):
            return self

        def lte(self, *_args, **_kwargs):
            return self

        def or_(self, expr: str):
            captured_or_filters.append(expr)
            return self

        def order(self, *_args, **_kwargs):
            return self

        def range(self, *_args, **_kwargs):
            return self

        def execute(self):
            return type("Resp", (), {"data": [], "count": 0})()

    class _ClientStub:
        def table(self, _name: str):
            return _QueryStub()

    repo = AnalysisRepository(_ClientStub())
    repo.list_for_user(uuid4(), page=1, page_size=10, search="   ")
    assert captured_or_filters == []

    repo.list_for_user(uuid4(), page=1, page_size=10, search="Acme, Corp (Remote)")
    assert captured_or_filters == [
        "job_title.ilike.%Acme Corp Remote%,company_name.ilike.%Acme Corp Remote%"
    ]


def test_save_to_history_false_skips_persistence_while_true_persists() -> None:
    user_id = uuid4()
    repo = _InMemoryAnalysisRepo()
    svc = AnalysisService(
        repo,
        _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.22),
        RulesService(),
        get_settings(),
    )

    ephemeral = svc.create_analysis(user_id, _clean_request(save_to_history=False))
    assert ephemeral.saved_to_history is False
    assert repo.rows == {}
    assert svc.list_analyses(user_id, page=1, page_size=10).total_items == 0

    persisted = svc.create_analysis(user_id, _clean_request(save_to_history=True))
    assert persisted.saved_to_history is True
    assert len(repo.rows) == 1
    assert svc.list_analyses(user_id, page=1, page_size=10).total_items == 1


def test_extract_posting_document_endpoint_and_auth(tmp_path: Path) -> None:
    import io
    from docx import Document

    buf = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Software Engineer Intern at Acme Corp. Build Python APIs and write tests.")
    doc.save(buf)
    docx_bytes = buf.getvalue()

    app = create_app(
        Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="service-role-placeholder",
            supabase_jwt_secret="test-jwt-secret-key-with-at-least-32-chars",
            model_path=str(tmp_path / "missing_m.pkl"),
            model_threshold_path=str(tmp_path / "missing_t.pkl"),
            model_metadata_path=str(tmp_path / "missing_meta.json"),
        )
    )
    with TestClient(app) as unauth_client:
        unauth_resp = unauth_client.post(
            "/api/v1/analyses/extract-document",
            files={"file": ("offer.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert unauth_resp.status_code == 401

    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=uuid4(),
        email="student@example.com",
        role=UserRole.USER,
        full_name="Test Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    with TestClient(app) as client:
        docx_resp = client.post(
            "/api/v1/analyses/extract-document",
            files={
                "file": (
                    "offer.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert docx_resp.status_code == 200
        body = docx_resp.json()
        assert body["file_type"] == "docx"
        assert body["extraction_status"] == "completed"
        assert "Software Engineer Intern at Acme Corp" in body["extracted_text"]

        txt_resp = client.post(
            "/api/v1/analyses/extract-document",
            files={"file": ("job.txt", b"Junior Backend Developer working on FastAPI.", "text/plain")},
        )
        assert txt_resp.status_code == 200
        assert "Junior Backend Developer" in txt_resp.json()["extracted_text"]

        bad_resp = client.post(
            "/api/v1/analyses/extract-document",
            files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
        )
        assert bad_resp.status_code == 422


def test_create_analysis_passes_13_fields_excludes_company_name_and_preserves_minimal_requests() -> None:
    ml_stub = _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.18)
    repo = _InMemoryAnalysisRepo()
    svc = AnalysisService(repo, ml_stub, RulesService(), get_settings())

    # 1. Existing minimal request (all 9 new fields omitted / None) succeeds and preserves company_name in DB
    minimal = svc.create_analysis(
        uuid4(),
        AnalysisCreateRequest(
            posting_type=PostingType.JOB,
            job_title="Junior Engineer",
            company_name="Acme Cloud Ltd",
            description=(
                "Develop Python APIs, write automated unit tests, and collaborate with senior engineers "
                "through code reviews."
            ),
        ),
    )
    assert minimal.company_name == "Acme Cloud Ltd"
    assert ml_stub.last_input_text is not None
    assert "Acme Cloud Ltd" not in ml_stub.last_input_text
    assert ml_stub.last_input_text.startswith("Junior Engineer Develop Python APIs")

    # 2. Full 13-field request preserves exact order and keeps company_name separate from company_profile
    full_payload = AnalysisCreateRequest(
        posting_type=PostingType.INTERNSHIP,
        job_title="ML Intern",
        company_name="HiddenFromMLCorp",
        company_profile="Cloud security startup profile.",
        description=(
            "Build and evaluate NLP classification models, clean training datasets, and document experiments."
        ),
        requirements="Python and scikit-learn experience.",
        benefits="Paid stipend and mentorship.",
        department="AI Research",
        industry="Information Technology",
        function="Engineering",
        employment_type="Full-time",
        required_education="Bachelor's Degree",
        required_experience="Internship",
        salary_text="INR 30,000/month",
        location="Bengaluru",
    )
    res_full = svc.create_analysis(uuid4(), full_payload)
    assert res_full.company_name == "HiddenFromMLCorp"
    assert ml_stub.last_input_text == (
        "ML Intern Cloud security startup profile. Build and evaluate NLP classification models, "
        "clean training datasets, and document experiments. Python and scikit-learn experience. "
        "Paid stipend and mentorship. AI Research Information Technology Engineering Full-time "
        "Bachelor's Degree Internship INR 30,000/month Bengaluru"
    )
    assert "HiddenFromMLCorp" not in ml_stub.last_input_text


def test_ml_risk_score_aliases_fake_probability_and_marks_uncalibrated() -> None:
    user_id = uuid4()
    repo = _InMemoryAnalysisRepo()
    ml_stub = _FakeMLService(loaded=True, label=MlLabel.FAKE, probability=0.81)
    svc = AnalysisService(repo, ml_stub, RulesService(), get_settings())

    created = svc.create_analysis(user_id, _clean_request())
    assert created.ml_result.fake_probability == 0.81
    assert created.ml_result.ml_risk_score == 0.81
    assert created.ml_result.is_calibrated_probability is False
    assert repo.last_created_data is not None
    assert repo.last_created_data["ml_fake_probability"] == 0.81

    fetched = svc.get_analysis(user_id, created.id)
    assert fetched.ml_result.ml_risk_score == fetched.ml_result.fake_probability == 0.81
    assert fetched.ml_result.is_calibrated_probability is False

    listed = svc.list_analyses(user_id, page=1, page_size=10)
    assert listed.items[0].fake_probability == 0.81
    assert listed.items[0].ml_risk_score == 0.81
    assert listed.items[0].is_calibrated_probability is False

    # Legacy schema callers omitting ml_risk_score still populate ml_risk_score automatically
    legacy_ml = MlResultSchema(label=MlLabel.LEGITIMATE, fake_probability=0.22, model_version="v1")
    assert legacy_ml.ml_risk_score == 0.22
    assert legacy_ml.is_calibrated_probability is False

    legacy_summary = AnalysisSummaryResponse(
        id=uuid4(),
        posting_type=PostingType.JOB,
        job_title="Software Engineer",
        ml_label=MlLabel.LEGITIMATE,
        fake_probability=0.33,
        risk_level=RiskLevel.LOW,
        red_flag_count=0,
        has_feedback=False,
        created_at=datetime.now(timezone.utc),
    )
    assert legacy_summary.ml_risk_score == 0.33
    assert legacy_summary.is_calibrated_probability is False


def _make_text_pdf_bytes(lines: list[str] | None = None) -> bytes:
    """Build a valid minimal PDF containing selectable text lines, or a blank page when None."""
    import io
    from pypdf import PdfWriter

    if lines is None:
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=300)
        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue()

    commands = [b"BT", b"/F1 11 Tf", b"72 740 Td"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            commands.append(b"0 -16 Td")
        commands.append(f"({escaped}) Tj".encode("latin-1", errors="ignore"))
    commands.append(b"ET")
    stream = b"\n".join(commands)

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length " + str(len(stream)).encode("ascii") + b" >> stream\n" + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(out.tell())
        out.write(obj)
    xref_pos = out.tell()
    out.write(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))
    out.write(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return out.getvalue()


def test_pdf_extraction_populates_structured_fields_and_runs_genuine_and_fraud_analysis(
    tmp_path: Path,
) -> None:
    genuine_pdf = _make_text_pdf_bytes(
        [
            "Job Title: Software Engineer Intern",
            "Company Name: Verified Cloud Pvt Ltd",
            "Location: Bengaluru, Karnataka",
            "Monthly Stipend: INR 30,000 per month",
            "Work alongside backend engineering mentors on FastAPI services and automated tests.",
            "Candidates never pay any application or registration fee at any stage.",
        ]
    )
    fraud_pdf = _make_text_pdf_bytes(
        [
            "Job Title: Remote Data Entry Executive",
            "Company Name: QuickCash Global",
            "Location: Remote",
            "Salary: Rs. 50,000 per month",
            "Direct selection without interview. Pay registration fee Rs 1999 via UPI.",
            "Send Aadhaar copy and OTP on WhatsApp +91 9876543210 to hr.quickcash@gmail.com.",
        ]
    )
    blank_pdf = _make_text_pdf_bytes(None)

    app = create_app(
        Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="service-role-placeholder",
            supabase_jwt_secret="test-jwt-secret-key-with-at-least-32-chars",
            model_path=str(tmp_path / "missing_m.pkl"),
            model_threshold_path=str(tmp_path / "missing_t.pkl"),
            model_metadata_path=str(tmp_path / "missing_meta.json"),
        )
    )
    user_id = uuid4()
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="student@example.com",
        role=UserRole.USER,
        full_name="Test Student",
        college=None,
        created_at=datetime.now(timezone.utc),
    )

    with TestClient(app) as client:
        # 1. Genuine offer PDF extraction
        g_resp = client.post(
            "/api/v1/analyses/extract-document",
            files={"file": ("genuine_offer.pdf", genuine_pdf, "application/pdf")},
        )
        assert g_resp.status_code == 200
        g_body = g_resp.json()
        assert g_body["file_type"] == "pdf"
        assert g_body["extraction_status"] == "completed"
        assert g_body["extracted_fields"]["job_title"] == "Software Engineer Intern"
        assert g_body["extracted_fields"]["company_name"] == "Verified Cloud Pvt Ltd"
        assert g_body["extracted_fields"]["location"] == "Bengaluru, Karnataka"
        assert g_body["extracted_fields"]["salary_text"] == "INR 30,000 per month"
        assert g_body["extracted_fields"]["posting_type"] == "internship"

        # 2. Fraudulent offer PDF extraction
        f_resp = client.post(
            "/api/v1/analyses/extract-document",
            files={"file": ("fraud_offer.pdf", fraud_pdf, "application/pdf")},
        )
        assert f_resp.status_code == 200
        f_body = f_resp.json()
        assert f_body["extraction_status"] == "completed"
        assert f_body["extracted_fields"]["job_title"] == "Remote Data Entry Executive"
        assert f_body["extracted_fields"]["company_name"] == "QuickCash Global"
        assert f_body["extracted_fields"]["location"] == "Remote"
        assert f_body["extracted_fields"]["salary_text"] == "Rs. 50,000 per month"
        assert f_body["extracted_fields"]["contact_email"] == "hr.quickcash@gmail.com"

        # 3. Scanned / empty PDF returns scanned_or_empty with no extracted fields
        b_resp = client.post(
            "/api/v1/analyses/extract-document",
            files={"file": ("scanned.pdf", blank_pdf, "application/pdf")},
        )
        assert b_resp.status_code == 200
        b_body = b_resp.json()
        assert b_body["extraction_status"] == "scanned_or_empty"
        assert b_body["extracted_text"] is None
        assert b_body["extracted_fields"] is None

        # 4. Invalid file type, MIME mismatch, corrupted PDF, and oversized file return 422
        assert (
            client.post(
                "/api/v1/analyses/extract-document",
                files={"file": ("payload.exe", b"MZ\x90\x00", "application/octet-stream")},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/analyses/extract-document",
                files={"file": ("spoof.pdf", genuine_pdf, "text/plain")},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/analyses/extract-document",
                files={"file": ("bad.pdf", b"%PDF-1.4 broken-corrupt", "application/pdf")},
            ).status_code
            == 422
        )
        oversized = b"%PDF-1.4 " + (b"A" * (5 * 1024 * 1024 + 64))
        assert (
            client.post(
                "/api/v1/analyses/extract-document",
                files={"file": ("huge.pdf", oversized, "application/pdf")},
            ).status_code
            == 422
        )

    # 5. AnalysisCreateRequest accepts extracted_text when manual description is omitted
    #    and runs genuine vs fraudulent extracted PDF text through AnalysisService
    repo = _InMemoryAnalysisRepo()
    genuine_ml = _FakeMLService(loaded=True, label=MlLabel.LEGITIMATE, probability=0.08)
    genuine_svc = AnalysisService(repo, genuine_ml, RulesService(), get_settings())
    g_req = AnalysisCreateRequest(
        posting_type=PostingType(g_body["extracted_fields"]["posting_type"]),
        job_title=g_body["extracted_fields"]["job_title"],
        company_name=g_body["extracted_fields"]["company_name"],
        location=g_body["extracted_fields"]["location"],
        salary_text=g_body["extracted_fields"]["salary_text"],
        description="",
        extracted_text=g_body["extracted_text"],
    )
    g_analysis = genuine_svc.create_analysis(user_id, g_req)
    assert g_analysis.risk_level == RiskLevel.LOW
    assert g_analysis.red_flags == []

    fraud_ml = _FakeMLService(loaded=True, label=MlLabel.FAKE, probability=0.92)
    fraud_svc = AnalysisService(repo, fraud_ml, RulesService(), get_settings())
    f_req = AnalysisCreateRequest(
        posting_type=PostingType(f_body["extracted_fields"]["posting_type"]),
        job_title=f_body["extracted_fields"]["job_title"],
        company_name=f_body["extracted_fields"]["company_name"],
        location=f_body["extracted_fields"]["location"],
        salary_text=f_body["extracted_fields"]["salary_text"],
        contact_email=f_body["extracted_fields"]["contact_email"],
        contact_phone=f_body["extracted_fields"]["contact_phone"],
        description="",
        extracted_text=f_body["extracted_text"],
    )
    f_analysis = fraud_svc.create_analysis(user_id, f_req)
    assert f_analysis.risk_level == RiskLevel.HIGH
    flag_codes = {flag.code for flag in f_analysis.red_flags}
    assert RedFlagCode.UPFRONT_FEE_REQUESTED in flag_codes
    assert RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED in flag_codes
