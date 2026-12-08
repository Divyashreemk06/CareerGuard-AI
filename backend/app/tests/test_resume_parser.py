from datetime import datetime, timezone
import io
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.api.deps import get_profile_service, get_resume_service
from app.core.config import Settings
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.common import UserRole
from app.schemas.resume import ExtractionStatus
from app.services.profile_service import ProfileService
from app.services.resume_parser import ResumeParser
from app.services.resume_service import DOCX_MIME, PDF_MIME, ResumeService

RICH_RESUME_TEXT = """
Ananya Deshmukh
Bengaluru, Karnataka
ananya.deshmukh@example.edu | +91 98765 43210
https://linkedin.com/in/ananyadeshmukh | https://github.com/ananyad | https://ananya.dev

CAREER OBJECTIVE
Aspiring backend and machine learning engineer seeking impactful software internships in building secure developer platforms.

EDUCATION
B.E. in Computer Science and Engineering, R.V. College of Engineering, Bengaluru (2022 - 2026)
CGPA: 9.15/10
Pre-University / Class XII, National Public School (2022) - 96.4%

TECHNICAL SKILLS
Programming Languages: Python, TypeScript, Java, SQL
Frameworks & Libraries: FastAPI, React, Next.js, Scikit-learn, Tailwind CSS
Databases: PostgreSQL, Supabase, Redis
Tools & DevOps: Git, Docker, GitHub Actions, Pytest
Cloud Platforms: AWS, Google Cloud Platform
Core Competencies: REST APIs, Data Structures, Agile

WORK EXPERIENCE
Software Engineering Intern | FinSecure Labs | May 2025 - Jul 2025
- Built FastAPI microservices and PostgreSQL query pipelines for KYC verification.
- Reduced API p95 latency by 35% through index optimization and caching.

Backend Trainee | CloudSprint Systems | Dec 2024 - Feb 2025
- Implemented automated test suites with Pytest covering 40+ endpoints.

PROJECTS
CareerGuard Scam Classifier (https://github.com/ananyad/careerguard)
Built an NLP job-scam detection engine using Scikit-learn, FastAPI, React, and Supabase.

Campus Event Hub
Developed a role-based college event portal using TypeScript, PostgreSQL, and Docker.

CERTIFICATIONS
AWS Certified Cloud Practitioner - Amazon Web Services (2025)
Deep Learning Specialization - Coursera / DeepLearning.AI (2024)
"""


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-placeholder",
        supabase_jwt_secret="test-jwt-secret-key-with-at-least-32-chars",
        model_path=str(tmp_path / "missing.pkl"),
        model_threshold_path=str(tmp_path / "missing-thr.pkl"),
    )


def _make_pdf_from_lines(lines: list[str]) -> bytes:
    """Build a valid multi-line uncompressed PDF so pypdf extracts clean lines."""
    stream_parts = [b"BT /F1 11 Tf 48 760 Td 14 TL\n"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            stream_parts.append(f"({escaped}) Tj\n".encode("latin-1", errors="ignore"))
        else:
            stream_parts.append(f"T* ({escaped}) Tj\n".encode("latin-1", errors="ignore"))
    stream_parts.append(b"ET")
    stream = b"".join(stream_parts)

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
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return out.getvalue()


def _make_blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_docx_bytes(text: str) -> bytes:
    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class _InMemoryResumeRepo:
    def __init__(self) -> None:
        self.rows_by_user: dict[str, dict[str, Any]] = {}
        self.storage_objects: dict[str, bytes] = {}

    def get_by_user_id(self, user_id: UUID) -> dict[str, Any] | None:
        row = self.rows_by_user.get(str(user_id))
        return dict(row) if row is not None else None

    def upsert_for_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        uid = str(payload["user_id"])
        existing = self.rows_by_user.get(uid)
        now = datetime.now(timezone.utc).isoformat()
        row = {
            "id": existing["id"] if existing else str(uuid4()),
            "created_at": existing["created_at"] if existing else now,
            "updated_at": now,
            **payload,
        }
        self.rows_by_user[uid] = row
        return dict(row)

    def delete_by_user_id(self, user_id: UUID) -> dict[str, Any] | None:
        return self.rows_by_user.pop(str(user_id), None)

    def upload_file(self, _bucket: str, storage_path: str, content: bytes, _content_type: str) -> None:
        self.storage_objects[storage_path] = content

    def download_file(self, _bucket: str, storage_path: str) -> bytes:
        return self.storage_objects[storage_path]

    def delete_file(self, _bucket: str, storage_path: str) -> None:
        self.storage_objects.pop(storage_path, None)


class _InMemoryProfileRepo:
    def __init__(self, initial_row: dict[str, Any]) -> None:
        self.rows: dict[str, dict[str, Any]] = {str(initial_row["id"]): dict(initial_row)}

    def get_by_id(self, user_id: UUID) -> dict[str, Any] | None:
        row = self.rows.get(str(user_id))
        return dict(row) if row is not None else None

    def update_by_id(self, user_id: UUID, fields: dict[str, Any]) -> dict[str, Any] | None:
        row = self.rows.get(str(user_id))
        if row is None:
            return None
        row.update(fields)
        row["updated_at"] = datetime.now(timezone.utc).isoformat()
        return dict(row)


def _auth_user(user_id: UUID, email: str = "ananya.deshmukh@example.edu") -> AuthenticatedUser:
    return AuthenticatedUser(
        id=user_id,
        email=email,
        role=UserRole.USER,
        full_name="Existing Profile Name",
        college="Old College",
        created_at=datetime.now(timezone.utc),
    )


def test_parser_extracts_personal_education_skills_experience_projects_and_certifications() -> None:
    parsed = ResumeParser.parse(RICH_RESUME_TEXT)

    # Personal info
    assert parsed.personal_info.full_name == "Ananya Deshmukh"
    assert parsed.personal_info.email == "ananya.deshmukh@example.edu"
    assert parsed.personal_info.phone_number is not None and "9876543210" in parsed.personal_info.phone_number.replace(" ", "")
    assert parsed.personal_info.linkedin_url == "https://linkedin.com/in/ananyadeshmukh"
    assert parsed.personal_info.github_url == "https://github.com/ananyad"
    assert parsed.personal_info.portfolio_url == "https://ananya.dev"

    # Education (multiple entries)
    assert len(parsed.education) >= 2
    primary_edu = parsed.education[0]
    assert primary_edu.degree is not None and "B.E" in primary_edu.degree
    assert primary_edu.graduation_year == 2026
    assert primary_edu.cgpa_or_percentage is not None and "9.15" in primary_edu.cgpa_or_percentage

    # Categorized skills
    assert "Python" in parsed.skills.programming_languages
    assert "TypeScript" in parsed.skills.programming_languages
    assert "FastAPI" in parsed.skills.frameworks
    assert "React" in parsed.skills.frameworks
    assert "PostgreSQL" in parsed.skills.databases
    assert "Docker" in parsed.skills.development_tools
    assert "AWS" in parsed.skills.cloud_platforms

    # Work experience (multiple entries)
    assert len(parsed.work_experience) >= 2
    assert parsed.work_experience[0].job_title == "Software Engineering Intern"
    assert parsed.work_experience[0].company_name == "FinSecure Labs"
    assert len(parsed.work_experience[0].responsibilities) >= 1

    # Projects & certifications
    assert len(parsed.projects) >= 2
    assert any("CareerGuard" in (p.project_name or "") for p in parsed.projects)
    assert len(parsed.certifications) >= 2
    assert any("AWS Certified Cloud Practitioner" in (c.certification_name or "") for c in parsed.certifications)

    # Career objective & profile autofill mapping
    assert parsed.career_objective is not None and "backend" in parsed.career_objective.lower()
    assert parsed.profile_autofill.full_name == "Ananya Deshmukh"
    assert parsed.profile_autofill.graduation_year == 2026
    assert "Python" in parsed.profile_autofill.programming_languages
    assert "FastAPI" in parsed.profile_autofill.technical_skills
    assert parsed.requires_ocr is False


def test_parser_handles_missing_sections_and_unidentified_fields_without_fabrication() -> None:
    sparse_text = """
    Rohan Verma
    rohan.verma@example.com
    Python, SQL
    """
    parsed = ResumeParser.parse(sparse_text)
    assert parsed.personal_info.full_name == "Rohan Verma"
    assert parsed.personal_info.email == "rohan.verma@example.com"
    assert parsed.education == []
    assert parsed.work_experience == []
    assert parsed.projects == []
    assert parsed.certifications == []
    assert parsed.career_objective is None
    assert "education" in parsed.unidentified_fields
    assert "work_experience" in parsed.unidentified_fields
    assert "projects" in parsed.unidentified_fields
    assert "certifications" in parsed.unidentified_fields


def test_parser_strips_sensitive_pii_aadhaar_pan_bank_and_secrets() -> None:
    sensitive_text = """
    Vikram Nair
    vikram@example.com | +91 91234 56789
    Aadhaar Number: 1234 5678 9012
    PAN Card: ABCDE1234F
    Bank Account: 9876543210123456 IFSC: SBIN0001234
    Credit Card: 4532 1234 5678 9012 CVV: 842
    OTP: 482910 Password: supersecretpassword123

    CAREER OBJECTIVE
    Software engineer focused on Python backend systems. Aadhaar 1234 5678 9012 PAN ABCDE1234F.

    TECHNICAL SKILLS
    Python, FastAPI
    """
    parsed = ResumeParser.parse(sensitive_text)
    serialized = parsed.model_dump_json()

    for forbidden in (
        "1234 5678 9012",
        "ABCDE1234F",
        "SBIN0001234",
        "9876543210123456",
        "4532 1234 5678 9012",
        "supersecretpassword123",
        "482910",
    ):
        assert forbidden not in serialized

    assert parsed.personal_info.full_name == "Vikram Nair"
    assert parsed.personal_info.email == "vikram@example.com"
    assert "Python" in parsed.skills.programming_languages


def test_resume_upload_pdf_docx_parsed_endpoint_isolation_malformed_and_scanned(tmp_path: Path) -> None:
    user_a = uuid4()
    user_b = uuid4()
    active_user = {"user": _auth_user(user_a, "ananya.deshmukh@example.edu")}
    repo = _InMemoryResumeRepo()

    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(repo)
    app.dependency_overrides[get_current_user] = lambda: active_user["user"]

    pdf_lines = [line.strip() for line in RICH_RESUME_TEXT.strip().splitlines() if line.strip()]
    pdf_bytes = _make_pdf_from_lines(pdf_lines)
    docx_bytes = _make_docx_bytes(RICH_RESUME_TEXT)
    scanned_pdf = _make_blank_pdf()

    with TestClient(app) as client:
        # 1. PDF upload + parsed_data returned
        res_pdf = client.post(
            "/api/v1/resume/upload",
            files={"file": ("ananya_resume.pdf", pdf_bytes, PDF_MIME)},
        )
        assert res_pdf.status_code == 201
        body_pdf = res_pdf.json()
        assert "extracted_text" not in body_pdf
        assert "storage_path" not in body_pdf
        assert body_pdf["parsed_data"]["personal_info"]["full_name"] == "Ananya Deshmukh"
        assert "Python" in body_pdf["parsed_data"]["skills"]["programming_languages"]

        # 2. Dedicated GET /api/v1/resume/parsed endpoint returns same parsed data
        res_parsed = client.get("/api/v1/resume/parsed")
        assert res_parsed.status_code == 200
        parsed_json = res_parsed.json()
        assert parsed_json["profile_autofill"]["full_name"] == "Ananya Deshmukh"
        assert parsed_json["requires_ocr"] is False

        # 3. Cross-user isolation: User B gets 404 on User A's parsed endpoint
        active_user["user"] = _auth_user(user_b, "other@example.edu")
        res_b_parsed = client.get("/api/v1/resume/parsed")
        assert res_b_parsed.status_code == 404

        # 4. Switch back to User A and upload DOCX
        active_user["user"] = _auth_user(user_a, "ananya.deshmukh@example.edu")
        res_docx = client.post(
            "/api/v1/resume/upload",
            files={"file": ("ananya_resume.docx", docx_bytes, DOCX_MIME)},
        )
        assert res_docx.status_code == 201
        body_docx = res_docx.json()
        assert body_docx["file_type"] == "docx"
        assert len(body_docx["parsed_data"]["work_experience"]) >= 2
        assert len(body_docx["parsed_data"]["certifications"]) >= 2

        # 5. Scanned/image-only PDF returns requires_ocr=True without fabricating details
        res_scanned = client.post(
            "/api/v1/resume/upload",
            files={"file": ("scanned_scan.pdf", scanned_pdf, PDF_MIME)},
        )
        assert res_scanned.status_code == 201
        scanned_body = res_scanned.json()
        assert scanned_body["extraction_status"] == ExtractionStatus.SCANNED_OR_EMPTY.value
        assert scanned_body["parsed_data"]["requires_ocr"] is True
        assert scanned_body["parsed_data"]["personal_info"]["full_name"] is None

        # 6. Malformed/corrupted PDF & DOCX files are rejected cleanly (422)
        bad_pdf = client.post(
            "/api/v1/resume/upload",
            files={"file": ("broken.pdf", b"not-a-valid-pdf", PDF_MIME)},
        )
        assert bad_pdf.status_code == 422

        bad_docx = client.post(
            "/api/v1/resume/upload",
            files={"file": ("broken.docx", b"not-a-valid-zip-docx", DOCX_MIME)},
        )
        assert bad_docx.status_code == 422


def test_unauthenticated_parsed_resume_endpoint_requires_auth(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        res = client.get("/api/v1/resume/parsed")
        assert res.status_code in (401, 403)


def test_profile_update_applies_only_approved_autofill_fields_preserving_existing_data(tmp_path: Path) -> None:
    user_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()
    initial_profile = {
        "id": str(user_id),
        "email": "student@example.edu",
        "full_name": "Existing User Name",
        "phone_number": None,
        "date_of_birth": None,
        "college": "Existing College",
        "college_name": "Existing College",
        "degree": None,
        "department": None,
        "academic_year": None,
        "semester": None,
        "usn": None,
        "graduation_year": None,
        "career_objective": "My carefully written existing objective.",
        "career_interests": [],
        "technical_skills": [],
        "programming_languages": [],
        "specialization": None,
        "linkedin_url": None,
        "github_url": None,
        "portfolio_url": None,
        "theme_preference": "light",
        "notification_preferences": {},
        "role": "user",
        "created_at": now,
        "updated_at": now,
    }
    profile_repo = _InMemoryProfileRepo(initial_profile)
    resume_repo = _InMemoryResumeRepo()

    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_profile_service] = lambda: ProfileService(profile_repo)
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(resume_repo)
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id, "student@example.edu")

    with TestClient(app) as client:
        docx_bytes = _make_docx_bytes(RICH_RESUME_TEXT)
        up = client.post(
            "/api/v1/resume/upload",
            files={"file": ("resume.docx", docx_bytes, DOCX_MIME)},
        )
        assert up.status_code == 201
        autofill = up.json()["parsed_data"]["profile_autofill"]

        # Simulate frontend user approving only previously empty fields (keeping full_name, college_name, career_objective)
        approved_payload = {
            "degree": autofill["degree"],
            "graduation_year": autofill["graduation_year"],
            "technical_skills": autofill["technical_skills"],
            "programming_languages": autofill["programming_languages"],
            "linkedin_url": autofill["linkedin_url"],
            "github_url": autofill["github_url"],
            "portfolio_url": autofill["portfolio_url"],
        }
        patch_res = client.patch("/api/v1/me", json=approved_payload)
        assert patch_res.status_code == 200
        updated = patch_res.json()

        # Approved fields applied
        assert updated["degree"] == autofill["degree"]
        assert updated["graduation_year"] == 2026
        assert "Python" in updated["programming_languages"]
        assert updated["linkedin_url"] == "https://linkedin.com/in/ananyadeshmukh"

        # Existing fields preserved untouched
        assert updated["full_name"] == "Existing User Name"
        assert updated["college_name"] == "Existing College"
        assert updated["career_objective"] == "My carefully written existing objective."
