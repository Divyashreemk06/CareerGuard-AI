from datetime import datetime, timezone
import io
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.api.deps import get_resume_service
from app.core.config import Settings
from app.core.security import AuthenticatedUser, get_current_user
from app.main import create_app
from app.schemas.common import UserRole
from app.services.resume_service import DOCX_MIME, PDF_MIME, ResumeService


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-placeholder",
        supabase_jwt_secret="test-jwt-secret-key-with-at-least-32-chars",
        model_path=str(tmp_path / "missing.pkl"),
        model_threshold_path=str(tmp_path / "missing-thr.pkl"),
    )


def _make_pdf_bytes(blank: bool = False) -> bytes:
    """Build a valid minimal PDF binary (with or without selectable text)."""
    if blank:
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=300)
        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue()

    stream = b"BT /F1 12 Tf 72 720 Td (Asha Rao Software Intern Python FastAPI) Tj ET"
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


def _make_docx_bytes(text: str = "Asha Rao\nBackend Engineer Python PostgreSQL") -> bytes:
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
        self.fail_storage_upload = False
        self.fail_db_upsert = False

    def get_by_user_id(self, user_id: UUID) -> dict[str, Any] | None:
        row = self.rows_by_user.get(str(user_id))
        return dict(row) if row is not None else None

    def upsert_for_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.fail_db_upsert:
            raise RuntimeError("Simulated DB upsert failure")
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

    def update_extracted_skills(
        self, user_id: UUID, extracted_skills: dict[str, Any], skills_updated_at: str
    ) -> dict[str, Any] | None:
        row = self.rows_by_user.get(str(user_id))
        if row is None:
            return None
        row["extracted_skills"] = extracted_skills
        row["skills_updated_at"] = skills_updated_at
        return dict(row)

    def upload_file(self, _bucket: str, storage_path: str, content: bytes, _content_type: str) -> None:
        if self.fail_storage_upload:
            raise RuntimeError("Simulated Supabase Storage outage")
        self.storage_objects[storage_path] = content

    def download_file(self, _bucket: str, storage_path: str) -> bytes:
        if storage_path not in self.storage_objects:
            raise RuntimeError("Object not found in storage")
        return self.storage_objects[storage_path]

    def delete_file(self, _bucket: str, storage_path: str) -> None:
        self.storage_objects.pop(storage_path, None)


def _auth_user(user_id: UUID, email: str = "user@example.com") -> AuthenticatedUser:
    return AuthenticatedUser(
        id=user_id,
        email=email,
        role=UserRole.USER,
        full_name="Test Student",
        college="Test Institute",
        created_at=datetime.now(timezone.utc),
    )


def test_resume_upload_pdf_docx_download_delete_and_extraction(tmp_path: Path) -> None:
    user_a = uuid4()
    user_b = uuid4()
    active_user = {"user": _auth_user(user_a, "a@example.com")}
    repo = _InMemoryResumeRepo()

    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(repo)
    app.dependency_overrides[get_current_user] = lambda: active_user["user"]

    pdf_bytes = _make_pdf_bytes(blank=False)
    docx_bytes = _make_docx_bytes()
    scanned_pdf = _make_pdf_bytes(blank=True)

    with TestClient(app) as client:
        # Initially empty
        empty_res = client.get("/api/v1/resume")
        assert empty_res.status_code == 200
        assert empty_res.json() is None

        # Valid PDF upload with path-traversal filename sanitized safely
        up_pdf = client.post(
            "/api/v1/resume/upload",
            files={"file": ("../../asha_resume.pdf", pdf_bytes, PDF_MIME)},
        )
        assert up_pdf.status_code == 201
        pdf_body = up_pdf.json()
        assert pdf_body["file_name"] == "asha_resume.pdf"
        assert pdf_body["file_type"] == "pdf"
        assert pdf_body["file_size"] == len(pdf_bytes)
        assert pdf_body["extraction_status"] == "completed"
        assert pdf_body["extracted_char_count"] > 10
        assert "extracted_text" not in pdf_body
        assert "storage_path" not in pdf_body
        assert "Asha Rao" in repo.rows_by_user[str(user_a)]["extracted_text"]
        first_storage_path = repo.rows_by_user[str(user_a)]["storage_path"]
        assert first_storage_path.startswith(f"{user_a}/")

        # User B cannot download or delete User A's resume
        active_user["user"] = _auth_user(user_b, "b@example.com")
        b_get = client.get("/api/v1/resume")
        assert b_get.status_code == 200 and b_get.json() is None
        b_dl = client.get("/api/v1/resume/download")
        assert b_dl.status_code == 404
        b_del = client.delete("/api/v1/resume")
        assert b_del.status_code == 404

        # Switch back to User A and download PDF
        active_user["user"] = _auth_user(user_a, "a@example.com")
        dl_pdf = client.get("/api/v1/resume/download")
        assert dl_pdf.status_code == 200
        assert dl_pdf.content == pdf_bytes
        assert dl_pdf.headers["x-content-type-options"] == "nosniff"
        assert dl_pdf.headers["cache-control"] == "no-store"
        assert 'attachment; filename="asha_resume.pdf"' == dl_pdf.headers["content-disposition"]

        # Replace with valid DOCX upload (cleans up previous PDF storage object)
        up_docx = client.post(
            "/api/v1/resume/upload",
            files={"file": ("asha_cv.docx", docx_bytes, DOCX_MIME)},
        )
        assert up_docx.status_code == 201
        docx_body = up_docx.json()
        assert docx_body["file_type"] == "docx"
        assert docx_body["extraction_status"] == "completed"
        assert "Backend Engineer" in repo.rows_by_user[str(user_a)]["extracted_text"]
        assert first_storage_path not in repo.storage_objects

        # Scanned/blank PDF handled honestly without fake OCR claim
        up_blank = client.post(
            "/api/v1/resume/upload",
            files={"file": ("scanned.pdf", scanned_pdf, PDF_MIME)},
        )
        assert up_blank.status_code == 201
        assert up_blank.json()["extraction_status"] == "scanned_or_empty"
        assert "ocr" in up_blank.json()["extraction_note"].lower()

        # Delete resume cleans both DB row and Storage object
        del_res = client.delete("/api/v1/resume")
        assert del_res.status_code == 204
        assert repo.rows_by_user == {}
        assert repo.storage_objects == {}


def test_resume_validation_rejects_oversized_corrupted_and_invalid_types(tmp_path: Path) -> None:
    user_id = uuid4()
    repo = _InMemoryResumeRepo()
    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(repo, max_size_bytes=5 * 1024 * 1024)
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        # Unsupported extension
        bad_ext = client.post(
            "/api/v1/resume/upload",
            files={"file": ("script.exe", b"MZbinary", "application/octet-stream")},
        )
        assert bad_ext.status_code == 422

        # PDF extension with non-PDF bytes
        bad_magic = client.post(
            "/api/v1/resume/upload",
            files={"file": ("fake.pdf", b"not a real pdf file", PDF_MIME)},
        )
        assert bad_magic.status_code == 422

        # Corrupted DOCX bytes
        bad_docx = client.post(
            "/api/v1/resume/upload",
            files={"file": ("broken.docx", b"PK\x03\x04corrupted", DOCX_MIME)},
        )
        assert bad_docx.status_code == 422

        # Oversized (> 5 MB)
        oversized = client.post(
            "/api/v1/resume/upload",
            files={"file": ("huge.pdf", b"%PDF-" + (b"0" * (5 * 1024 * 1024 + 10)), PDF_MIME)},
        )
        assert oversized.status_code == 422


def test_resume_endpoints_require_auth_and_handle_storage_failures(tmp_path: Path) -> None:
    app_unauth = create_app(_make_settings(tmp_path))
    with TestClient(app_unauth) as unauth_client:
        assert unauth_client.get("/api/v1/resume").status_code == 401
        assert unauth_client.get("/api/v1/resume/download").status_code == 401
        assert unauth_client.delete("/api/v1/resume").status_code == 401
        assert (
            unauth_client.post(
                "/api/v1/resume/upload",
                files={"file": ("r.pdf", _make_pdf_bytes(), PDF_MIME)},
            ).status_code
            == 401
        )

    user_id = uuid4()
    repo = _InMemoryResumeRepo()
    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(repo)
    app.dependency_overrides[get_current_user] = lambda: _auth_user(user_id)

    with TestClient(app) as client:
        # Storage outage returns 500 without saving DB metadata
        repo.fail_storage_upload = True
        fail_storage = client.post(
            "/api/v1/resume/upload",
            files={"file": ("resume.pdf", _make_pdf_bytes(), PDF_MIME)},
        )
        assert fail_storage.status_code == 500
        assert repo.rows_by_user == {}

        # DB failure after Storage upload rolls back uploaded Storage object
        repo.fail_storage_upload = False
        repo.fail_db_upsert = True
        fail_db = client.post(
            "/api/v1/resume/upload",
            files={"file": ("resume.pdf", _make_pdf_bytes(), PDF_MIME)},
        )
        assert fail_db.status_code == 500
        assert repo.storage_objects == {}


def test_resume_permission_denied_42501_surfaces_clear_migration_error(tmp_path: Path) -> None:
    class _PermissionDeniedRepo(_InMemoryResumeRepo):
        def get_by_user_id(self, _user_id: UUID):
            raise RuntimeError("{'message': 'permission denied for table resumes', 'code': '42501'}")

    app = create_app(_make_settings(tmp_path))
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(_PermissionDeniedRepo())
    app.dependency_overrides[get_current_user] = lambda: _auth_user(uuid4())

    with TestClient(app) as client:
        res = client.get("/api/v1/resume")
    assert res.status_code == 500
    assert "20261204000003_grant_resumes_privileges.sql" in res.json()["error"]["message"]


def test_resume_skills_extract_correct_persist_and_ownership(tmp_path: Path, monkeypatch) -> None:
    user_a = uuid4()
    user_b = uuid4()
    repo = _InMemoryResumeRepo()
    cfg = Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-placeholder",
        supabase_jwt_secret="test-jwt-secret-key-with-at-least-32-chars",
        gemini_api_key="test-gemini-key",
        model_path=str(tmp_path / "missing.pkl"),
        model_threshold_path=str(tmp_path / "missing-thr.pkl"),
    )
    svc = ResumeService(repo, settings=cfg)

    docx_bytes = _make_docx_bytes(
        "Asha Rao\nSkills: Python, TypeScript, FastAPI, React, PostgreSQL, Docker\n"
        "Built REST APIs, Unit Testing pipelines, and Machine Learning models."
    )

    app_unauth = create_app(cfg)
    with TestClient(app_unauth) as unauth_client:
        assert unauth_client.get("/api/v1/resume/skills").status_code == 401
        assert unauth_client.post("/api/v1/resume/skills/extract").status_code == 401
        assert unauth_client.put("/api/v1/resume/skills", json={"technical_skills": ["Python"]}).status_code == 401

    active_user = {"id": user_a}
    app = create_app(cfg)
    app.dependency_overrides[get_resume_service] = lambda: svc
    app.dependency_overrides[get_current_user] = lambda: _auth_user(active_user["id"])

    # Mock httpx.Client.post to simulate Gemini returning 1 real skill and 2 hallucinated skills
    class _FakeGeminiResp:
        status_code = 200

        @staticmethod
        def json():
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        '{"programming_languages":["Python","Rust"],'
                                        '"frameworks":["FastAPI"],'
                                        '"tools":["Docker"],'
                                        '"competencies":["REST APIs","Quantum Computing"],'
                                        '"technical_skills":["TypeScript","Blockchain"]}'
                                    )
                                }
                            ]
                        }
                    }
                ]
            }

    import httpx

    orig_post = httpx.Client.post

    def _selective_post(self, url, *args, **kwargs):
        if "generativelanguage.googleapis.com" in str(url):
            return _FakeGeminiResp()
        return orig_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", _selective_post)

    with TestClient(app) as client:
        # Upload DOCX for user_a
        up = client.post(
            "/api/v1/resume/upload",
            files={"file": ("resume.docx", docx_bytes, DOCX_MIME)},
        )
        assert up.status_code == 201

        # Extract from private storage with Gemini enhancement -> hallucinated Rust/Quantum Computing/Blockchain dropped
        ext = client.post("/api/v1/resume/skills/extract", json={"use_gemini": True})
        assert ext.status_code == 200
        body = ext.json()
        assert body["gemini_enhanced"] is True
        assert "Python" in body["programming_languages"]
        assert "FastAPI" in body["frameworks"]
        assert "Docker" in body["tools"]
        assert "REST APIs" in body["competencies"]
        assert "Rust" not in body["programming_languages"]
        assert "Quantum Computing" not in body["competencies"]
        assert "Blockchain" not in body["technical_skills"]

        # Manual correction & persistence via PUT /api/v1/resume/skills
        upd = client.put(
            "/api/v1/resume/skills",
            json={
                "technical_skills": ["Python", "FastAPI", "PostgreSQL"],
                "programming_languages": ["Python"],
                "frameworks": ["FastAPI"],
                "tools": ["Docker", "PostgreSQL"],
                "competencies": ["REST APIs", "Unit Testing"],
            },
        )
        assert upd.status_code == 200
        upd_body = upd.json()
        assert upd_body["user_corrected"] is True
        assert upd_body["extraction_method"] == "manual_review"
        assert upd_body["competencies"] == ["REST APIs", "Unit Testing"]

        # GET /api/v1/resume/skills reads persisted manual corrections
        fetched = client.get("/api/v1/resume/skills")
        assert fetched.status_code == 200
        assert fetched.json()["user_corrected"] is True
        assert fetched.json()["tools"] == ["Docker", "PostgreSQL"]

        # Cross-user isolation: user_b cannot read or edit user_a's resume skills
        active_user["id"] = user_b
        assert client.get("/api/v1/resume/skills").status_code == 404
        assert client.post("/api/v1/resume/skills/extract").status_code == 404
        assert client.put("/api/v1/resume/skills", json={"technical_skills": ["Java"]}).status_code == 404


def test_resume_redaction_warnings_respect_preferences_and_never_leak_raw_pii(tmp_path: Path) -> None:
    user_id = uuid4()
    repo = _InMemoryResumeRepo()
    cfg = _make_settings(tmp_path)
    svc = ResumeService(repo, settings=cfg)

    docx_bytes = _make_docx_bytes(
        "Asha Rao\nAadhaar: 1234 5678 9012\nPAN: ABCDE1234F\nSkills: Python, FastAPI"
    )
    app = create_app(cfg)
    app.dependency_overrides[get_resume_service] = lambda: svc

    prefs = {"include_redaction_reminders": True}
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=user_id,
        email="user@example.com",
        role=UserRole.USER,
        full_name="Test Student",
        college=None,
        created_at=datetime.now(timezone.utc),
        profile={"id": str(user_id), "resume_preferences": dict(prefs)},
    )

    with TestClient(app) as client:
        up = client.post(
            "/api/v1/resume/upload",
            files={"file": ("sensitive.docx", docx_bytes, DOCX_MIME)},
        )
        assert up.status_code == 201
        body = up.json()
        assert body["storage_access"] == "private_authenticated_only"
        assert len(body["redaction_warnings"]) >= 2
        joined_warnings = " ".join(body["redaction_warnings"])
        assert "1234 5678 9012" not in joined_warnings
        assert "ABCDE1234F" not in joined_warnings

        prefs["include_redaction_reminders"] = False
        fetched = client.get("/api/v1/resume")
        assert fetched.status_code == 200
        assert fetched.json()["redaction_warnings"] == []
