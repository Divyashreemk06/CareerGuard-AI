from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import io
import json
import logging
from pathlib import PurePosixPath
import re
from typing import Any, TypeVar
from uuid import UUID, uuid4
import zipfile

from docx import Document
import httpx
from pypdf import PdfReader

from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    BadRequestError,
    InternalServerError,
    NotFoundError,
)
from app.db.repositories import ResumeRepository
from app.schemas.resume import (
    ExtractionStatus,
    ParsedResumeSchema,
    ResumeFileType,
    ResumeResponse,
    ResumeSkillsResponse,
    ResumeSkillsUpdateRequest,
)
from app.services.resume_parser import ResumeParser, _dedupe_add

logger = logging.getLogger(__name__)
_T = TypeVar("_T")

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"
_GENERIC_UPLOAD_MIMES = frozenset({"", "application/octet-stream", "binary/octet-stream"})
_MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_MAX_EXTRACTED_TEXT_CHARS = 50_000


@dataclass(frozen=True)
class _ParsedResume:
    file_type: ResumeFileType
    mime_type: str
    safe_display_name: str
    safe_storage_filename: str
    extracted_text: str | None
    extraction_status: ExtractionStatus
    extraction_note: str | None


def _raise_validation_error(field: str, message: str) -> None:
    raise AppError(
        status_code=422,
        code="VALIDATION_ERROR",
        message="Resume file validation failed.",
        details=[{"field": field, "message": message}],
    )


def _sanitize_filename(
    raw_name: str | None,
    allowed_exts: frozenset[str] = frozenset({"pdf", "docx"}),
) -> tuple[str, str, str]:
    """Strip path traversal segments and return (display_name, safe_storage_name, extension)."""
    if not raw_name or "\x00" in raw_name:
        _raise_validation_error("file", "A valid file name is required.")

    normalized = raw_name.replace("\\", "/").strip()
    base_name = PurePosixPath(normalized).name
    if not base_name or base_name in {".", ".."}:
        _raise_validation_error("file", "A valid file name is required.")

    if "." not in base_name:
        _raise_validation_error("file", "Unsupported file type. Upload a PDF or DOCX file.")

    stem, ext = base_name.rsplit(".", 1)
    ext_lower = ext.lower()
    if ext_lower not in allowed_exts:
        allowed_label = ", ".join(sorted(e.upper() for e in allowed_exts))
        _raise_validation_error("file", f"Unsupported file type. Upload a {allowed_label} file.")

    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or "resume"
    safe_stem = safe_stem[:80]
    display_name = f"{safe_stem}.{ext_lower}"[:255]
    safe_storage_name = f"{uuid4().hex[:12]}_{safe_stem}.{ext_lower}"
    return display_name, safe_storage_name, ext_lower


def _clean_extracted_text(raw_text: str) -> str:
    no_nul = raw_text.replace("\x00", "")
    lines = [" ".join(line.split()) for line in no_nul.splitlines()]
    collapsed = "\n".join(line for line in lines if line)
    return collapsed[:_MAX_EXTRACTED_TEXT_CHARS]


def _extract_pdf_text(content: bytes) -> tuple[str | None, ExtractionStatus, str | None]:
    if not content.lstrip().startswith(b"%PDF-"):
        _raise_validation_error("file", "File content is not a valid PDF document.")

    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
        if reader.is_encrypted:
            try:
                decrypt_result = reader.decrypt("")
            except Exception as exc:
                raise ValueError("Encrypted PDF cannot be read.") from exc
            if decrypt_result == 0:
                _raise_validation_error(
                    "file",
                    "Password-protected PDFs are not supported. Upload an unlocked PDF.",
                )
        if len(reader.pages) == 0:
            _raise_validation_error("file", "The uploaded PDF contains no pages.")

        chunks: list[str] = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            if page_text.strip():
                chunks.append(page_text)
    except AppError:
        raise
    except Exception as exc:
        logger.warning("Corrupted PDF rejected: %s", type(exc).__name__)
        _raise_validation_error("file", "The uploaded PDF appears corrupted or unreadable.")

    cleaned = _clean_extracted_text("\n".join(chunks))
    if not cleaned:
        return (
            None,
            ExtractionStatus.SCANNED_OR_EMPTY,
            "No selectable text was found in this PDF (it may be scanned or image-based; OCR is not enabled).",
        )
    return (
        cleaned,
        ExtractionStatus.COMPLETED,
        f"Extracted {len(cleaned)} characters from PDF.",
    )


def _extract_docx_text(content: bytes) -> tuple[str | None, ExtractionStatus, str | None]:
    buf = io.BytesIO(content)
    if not zipfile.is_zipfile(buf):
        _raise_validation_error("file", "File content is not a valid DOCX document.")

    try:
        buf.seek(0)
        with zipfile.ZipFile(buf, "r") as zf:
            names = set(zf.namelist())
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                _raise_validation_error("file", "File content is not a valid DOCX document.")
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > _MAX_DOCX_UNCOMPRESSED_BYTES:
                _raise_validation_error("file", "DOCX document exceeds safe expansion limits.")

        buf.seek(0)
        document = Document(buf)
        parts: list[str] = [p.text for p in document.paragraphs if p.text and p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                row_text = " ".join(
                    cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()
                )
                if row_text:
                    parts.append(row_text)
    except AppError:
        raise
    except Exception as exc:
        logger.warning("Corrupted DOCX rejected: %s", type(exc).__name__)
        _raise_validation_error("file", "The uploaded DOCX document appears corrupted or unreadable.")

    cleaned = _clean_extracted_text("\n".join(parts))
    if not cleaned:
        return (
            None,
            ExtractionStatus.SCANNED_OR_EMPTY,
            "No readable text paragraphs were found in this DOCX document.",
        )
    return (
        cleaned,
        ExtractionStatus.COMPLETED,
        f"Extracted {len(cleaned)} characters from DOCX.",
    )


def extract_posting_document_text(
    raw_filename: str | None,
    declared_content_type: str | None,
    content: bytes,
    max_size_bytes: int = 5 * 1024 * 1024,
    max_chars: int = 10_000,
) -> tuple[str, str, str | None, ExtractionStatus, str | None]:
    """Extract cleaned text from an uploaded PDF, DOCX, or TXT posting without storing it."""
    if not content:
        _raise_validation_error("file", "Uploaded file is empty.")
    if len(content) > max_size_bytes:
        _raise_validation_error("file", "File exceeds the maximum allowed size of 5 MB.")

    display_name, _, ext = _sanitize_filename(
        raw_filename,
        allowed_exts=frozenset({"pdf", "docx", "txt"}),
    )
    expected_mimes = {
        "pdf": PDF_MIME,
        "docx": DOCX_MIME,
        "txt": "text/plain",
    }
    normalized_mime = (declared_content_type or "").split(";", 1)[0].strip().lower()
    if (
        normalized_mime
        and normalized_mime not in _GENERIC_UPLOAD_MIMES
        and normalized_mime != expected_mimes[ext]
    ):
        _raise_validation_error(
            "file",
            f"Content type '{normalized_mime}' does not match '.{ext}' document format.",
        )

    if ext == "pdf":
        extracted, status, note = _extract_pdf_text(content)
    elif ext == "docx":
        extracted, status, note = _extract_docx_text(content)
    else:
        try:
            decoded = content.decode("utf-8")
        except UnicodeDecodeError:
            decoded = content.decode("latin-1", errors="ignore")
        cleaned_txt = _clean_extracted_text(decoded)
        if not cleaned_txt:
            extracted, status, note = (
                None,
                ExtractionStatus.SCANNED_OR_EMPTY,
                "No readable text was found in this text file.",
            )
        else:
            extracted, status, note = (
                cleaned_txt,
                ExtractionStatus.COMPLETED,
                f"Extracted {len(cleaned_txt)} characters from text file.",
            )

    truncated = extracted[:max_chars] if extracted else None
    if extracted and len(extracted) > max_chars:
        note = f"Extracted first {max_chars:,} characters (maximum posting description length)."
    return display_name, ext, truncated, status, note


def _first_nonempty_group(pattern: re.Pattern[str], text: str, max_len: int) -> str | None:
    match = pattern.search(text)
    if not match:
        return None
    raw = next((g for g in match.groups() if g and g.strip()), None)
    if not raw:
        return None
    cleaned = " ".join(raw.split()).strip(" -:;,.")
    if len(cleaned) < 2:
        return None
    return cleaned[:max_len]


def extract_posting_document_fields(text: str | None) -> dict[str, Any] | None:
    """Heuristically extract structured posting fields from document text without altering raw text."""
    if not text or not text.strip():
        return None

    normalized = text.replace("\r\n", "\n").strip()

    job_title = (
        _first_nonempty_group(
            re.compile(
                r"(?im)^(?:job\s*title|role|position(?:\s*title)?|designation|internship\s*role)\s*[:\-]\s*([^\n]+)$"
            ),
            normalized,
            200,
        )
        or _first_nonempty_group(
            re.compile(
                r"(?i)\b(?:offer\s+you\s+the\s+(?:position|role)|selected\s+for\s+the\s+(?:position|role)|appointed\s+as)\s+(?:of\s+)?([A-Za-z0-9][A-Za-z0-9 /&+()-]{2,120}?)(?=\s+(?:at|with|in|from|effective|on)\b|[.,;\n]|$)"
            ),
            normalized,
            200,
        )
        or _first_nonempty_group(
            re.compile(
                r"(?im)^subject\s*[:\-]\s*(?:offer\s*(?:letter|of\s*employment)|internship\s*offer)\s*[-–:]\s*([^\n]+)$"
            ),
            normalized,
            200,
        )
    )
    if job_title and len(job_title) < 3:
        job_title = None

    company_name = (
        _first_nonempty_group(
            re.compile(
                r"(?im)^(?:company(?:\s*name)?|organization|employer)\s*[:\-]\s*([^\n]+)$"
            ),
            normalized,
            200,
        )
        or _first_nonempty_group(
            re.compile(
                r"(?i)\b(?:welcome\s+to|join)\s+([A-Z][A-Za-z0-9&.,' -]{2,100}?)(?=\s+(?:as\s+a|as\s+an|team|family)\b|[!.,;\n]|$)"
            ),
            normalized,
            200,
        )
        or _first_nonempty_group(
            re.compile(
                r"(?im)^([A-Z][A-Za-z0-9&.,' -]{2,80}?\s+(?:Pvt\.?\s*Ltd\.?|Private\s+Limited|Limited|Ltd\.?|Inc\.?|LLC|LLP|Technologies|Solutions|Systems|Labs|Corp\.?))\s*$"
            ),
            normalized,
            200,
        )
    )

    location = (
        _first_nonempty_group(
            re.compile(
                r"(?im)^(?:work\s*location|job\s*location|office\s*location|location|work\s*mode|place\s*of\s*posting)\s*[:\-]\s*([^\n]+)$"
            ),
            normalized,
            200,
        )
        or _first_nonempty_group(
            re.compile(
                r"(?i)\b(Remote\s*\([^)\n]{2,40}\)|Work\s+from\s+Home|Hybrid\s*[-–:]\s*[A-Z][A-Za-z\s,]{2,40})\b"
            ),
            normalized,
            200,
        )
    )

    salary_text = (
        _first_nonempty_group(
            re.compile(
                r"(?im)^(?:salary(?:\s*range)?|monthly\s*stipend|stipend|compensation|package|ctc|remuneration|pay)\s*[:\-]\s*([^\n]+)$"
            ),
            normalized,
            100,
        )
        or _first_nonempty_group(
            re.compile(
                r"(?i)((?:₹|Rs\.?|INR|\$|USD|EUR|£)\s?\d[\d,]*(?:\s*(?:-|to|–)\s*(?:₹|Rs\.?|INR|\$|USD|EUR|£)?\s?\d[\d,]*)?(?:\s*(?:per\s*(?:month|annum|year|week|hour)|/\s*(?:month|mo|year|yr|annum)|LPA|CTC|p\.a\.|pm))?)"
            ),
            normalized,
            100,
        )
    )

    email_match = re.search(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", normalized)
    contact_email = email_match.group(0)[:254] if email_match else None

    phone_match = re.search(
        r"(?im)(?:phone|mobile|whatsapp|contact(?:\s*(?:no|number))?|tel)\s*[:\-]\s*(\+?[0-9][0-9\s\-()]{6,22})",
        normalized,
    )
    contact_phone = " ".join(phone_match.group(1).split())[:30] if phone_match else None

    url_match = re.search(r"https?://[^\s<>\"')\]]+", normalized)
    posting_url = url_match.group(0).rstrip(".,;")[:2048] if url_match else None

    posting_type: str | None = None
    title_or_head = f"{job_title or ''}\n{normalized[:500]}"
    if re.search(r"(?i)\b(?:intern|internship|stipend)\b", title_or_head):
        posting_type = "internship"
    elif job_title:
        posting_type = "job"

    extracted = {
        "posting_type": posting_type,
        "job_title": job_title,
        "company_name": company_name,
        "location": location,
        "salary_text": salary_text,
        "contact_email": contact_email,
        "contact_phone": contact_phone,
        "posting_url": posting_url,
    }
    if not any(v is not None for v in extracted.values()):
        return None
    return extracted


def _is_missing_resumes_table_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    code = str(getattr(exc, "code", "") or "").upper()
    return code == "PGRST205" or ("resumes" in msg and "schema cache" in msg)


def _is_permission_denied_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    code = str(getattr(exc, "code", "") or "").upper()
    return code == "42501" or "permission denied for table resumes" in msg


def _is_missing_skills_column_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    code = str(getattr(exc, "code", "") or "").upper()
    return code in {"PGRST204", "42703"} and (
        "extracted_skills" in msg or "skills_updated_at" in msg or "column" in msg
    )


class ResumeService:
    """Secure resume validation, Supabase Storage persistence, metadata tracking, and extraction."""

    def __init__(
        self,
        repo: ResumeRepository,
        bucket_name: str = "user-resumes",
        max_size_bytes: int = 5 * 1024 * 1024,
        settings: Settings | None = None,
    ) -> None:
        self._repo = repo
        self._bucket_name = bucket_name
        self._max_size_bytes = max_size_bytes
        self._settings = settings

    @property
    def _gemini_configured(self) -> bool:
        return bool(self._settings and self._settings.is_gemini_configured)

    @staticmethod
    def _run_db(operation: Callable[[], _T], action_name: str, default_msg: str) -> _T:
        try:
            return operation()
        except AppError:
            raise
        except Exception as exc:
            logger.exception(
                "Resume operation failure during %s: %s (code=%s)",
                action_name,
                type(exc).__name__,
                getattr(exc, "code", None),
            )
            if _is_missing_resumes_table_error(exc):
                raise InternalServerError(
                    "Database schema update required: apply supabase/migrations/20261204000002_resumes_and_storage.sql."
                ) from exc
            if _is_permission_denied_error(exc):
                raise InternalServerError(
                    "Database permissions update required: apply supabase/migrations/20261204000003_grant_resumes_privileges.sql."
                ) from exc
            if _is_missing_skills_column_error(exc):
                raise InternalServerError(
                    "Database schema update required: apply supabase/migrations/20261208000001_resume_skills.sql."
                ) from exc
            raise InternalServerError(default_msg) from exc

    @staticmethod
    def _to_response(
        row: dict[str, Any],
        *,
        include_redaction_reminders: bool = True,
    ) -> ResumeResponse:
        extracted_text = row.get("extracted_text") or ""
        created_at = row["created_at"]
        updated_at = row.get("updated_at") or created_at
        extraction_status = ExtractionStatus(str(row.get("extraction_status") or "pending"))
        parsed_data = ResumeParser.parse(
            extracted_text,
            extraction_status=extraction_status,
        )
        redaction_warnings = (
            ResumeParser.scan_sensitive_patterns(extracted_text)
            if include_redaction_reminders and extraction_status == ExtractionStatus.COMPLETED
            else []
        )
        return ResumeResponse(
            id=UUID(str(row["id"])),
            file_name=str(row["file_name"]),
            file_type=ResumeFileType(str(row["file_type"])),
            file_size=int(row["file_size"]),
            size_bytes=int(row["file_size"]),
            extraction_status=extraction_status,
            extraction_note=row.get("extraction_note"),
            extracted_char_count=len(extracted_text),
            parsed_data=parsed_data,
            storage_access="private_authenticated_only",
            redaction_warnings=redaction_warnings,
            created_at=created_at,
            updated_at=updated_at,
            uploaded_at=updated_at,
        )

    def _validate_and_extract(
        self,
        raw_filename: str | None,
        declared_content_type: str | None,
        content: bytes,
    ) -> _ParsedResume:
        if not content:
            _raise_validation_error("file", "Uploaded file is empty.")
        if len(content) > self._max_size_bytes:
            _raise_validation_error("file", "File exceeds the maximum allowed size of 5 MB.")

        display_name, safe_storage_name, ext = _sanitize_filename(raw_filename)
        expected_mime = PDF_MIME if ext == "pdf" else DOCX_MIME
        normalized_mime = (declared_content_type or "").split(";", 1)[0].strip().lower()
        if normalized_mime and normalized_mime not in _GENERIC_UPLOAD_MIMES and normalized_mime != expected_mime:
            _raise_validation_error(
                "file",
                f"Content type '{normalized_mime}' does not match '.{ext}' resume format.",
            )

        if ext == "pdf":
            extracted_text, status, note = _extract_pdf_text(content)
            file_type = ResumeFileType.PDF
        else:
            extracted_text, status, note = _extract_docx_text(content)
            file_type = ResumeFileType.DOCX

        return _ParsedResume(
            file_type=file_type,
            mime_type=expected_mime,
            safe_display_name=display_name,
            safe_storage_filename=safe_storage_name,
            extracted_text=extracted_text,
            extraction_status=status,
            extraction_note=note,
        )

    def get_resume(
        self,
        user_id: UUID,
        *,
        include_redaction_reminders: bool = True,
    ) -> ResumeResponse | None:
        row = self._run_db(
            lambda: self._repo.get_by_user_id(user_id),
            "get_resume",
            "Failed to load resume details.",
        )
        return (
            self._to_response(row, include_redaction_reminders=include_redaction_reminders)
            if row is not None
            else None
        )

    def get_parsed_resume(self, user_id: UUID) -> ParsedResumeSchema:
        row = self._run_db(
            lambda: self._repo.get_by_user_id(user_id),
            "get_parsed_resume",
            "Failed to load parsed resume details.",
        )
        if row is None:
            raise NotFoundError("No resume found for this account.")
        extracted_text = row.get("extracted_text") or ""
        extraction_status = ExtractionStatus(str(row.get("extraction_status") or "pending"))
        return ResumeParser.parse(extracted_text, extraction_status=extraction_status)

    def upload_resume(
        self,
        user_id: UUID,
        raw_filename: str | None,
        declared_content_type: str | None,
        content: bytes,
        *,
        include_redaction_reminders: bool = True,
    ) -> ResumeResponse:
        parsed = self._validate_and_extract(raw_filename, declared_content_type, content)
        existing = self._run_db(
            lambda: self._repo.get_by_user_id(user_id),
            "get_existing_resume_before_upload",
            "Failed to check existing resume.",
        )

        storage_path = f"{user_id}/{parsed.safe_storage_filename}"
        self._run_db(
            lambda: self._repo.upload_file(
                self._bucket_name,
                storage_path,
                content,
                parsed.mime_type,
            ),
            "upload_resume_storage",
            "Failed to store resume file in private storage.",
        )

        record = {
            "user_id": str(user_id),
            "file_name": parsed.safe_display_name,
            "storage_path": storage_path,
            "file_type": parsed.file_type.value,
            "file_size": len(content),
            "extracted_text": parsed.extracted_text,
            "extraction_status": parsed.extraction_status.value,
            "extraction_note": parsed.extraction_note,
        }

        try:
            saved_row = self._run_db(
                lambda: self._repo.upsert_for_user(record),
                "save_resume_metadata",
                "Failed to save resume metadata.",
            )
        except Exception:
            try:
                self._repo.delete_file(self._bucket_name, storage_path)
            except Exception:
                logger.warning("Rollback cleanup of storage object failed after DB error.")
            raise

        old_storage_path = existing.get("storage_path") if existing else None
        if old_storage_path and old_storage_path != storage_path:
            try:
                self._repo.delete_file(self._bucket_name, str(old_storage_path))
            except Exception:
                logger.warning("Failed to remove previous resume object for user %s.", user_id)

        return self._to_response(
            saved_row,
            include_redaction_reminders=include_redaction_reminders,
        )

    def download_resume(self, user_id: UUID) -> tuple[bytes, str, str]:
        row = self._run_db(
            lambda: self._repo.get_by_user_id(user_id),
            "get_resume_for_download",
            "Failed to look up resume.",
        )
        if row is None:
            raise NotFoundError("No resume uploaded for this account.")

        storage_path = str(row["storage_path"])
        if not storage_path.startswith(f"{user_id}/"):
            raise BadRequestError("Invalid resume storage ownership.")

        data = self._run_db(
            lambda: self._repo.download_file(self._bucket_name, storage_path),
            "download_resume_storage",
            "Failed to retrieve resume file from private storage.",
        )
        file_type = str(row["file_type"])
        mime_type = PDF_MIME if file_type == ResumeFileType.PDF.value else DOCX_MIME
        return data, str(row["file_name"]), mime_type

    def delete_resume(self, user_id: UUID) -> None:
        deleted_row = self._run_db(
            lambda: self._repo.delete_by_user_id(user_id),
            "delete_resume_metadata",
            "Failed to delete resume metadata.",
        )
        if deleted_row is None:
            raise NotFoundError("No resume uploaded for this account.")

        storage_path = deleted_row.get("storage_path")
        if storage_path:
            self._run_db(
                lambda: self._repo.delete_file(self._bucket_name, str(storage_path)),
                "delete_resume_storage",
                "Failed to remove resume file from private storage.",
            )

    def _call_gemini_skill_extractor(self, scrubbed_text: str) -> dict[str, list[str]] | None:
        if not self._gemini_configured or not self._settings or not scrubbed_text.strip():
            return None

        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._settings.gemini_model}:generateContent"
        )
        prompt = (
            "Extract ONLY skills, programming languages, frameworks, tools, and engineering "
            "competencies that appear verbatim in the resume text below. "
            "NEVER invent or infer unlisted skills. Return compact JSON with exact keys: "
            "technical_skills, programming_languages, frameworks, tools, competencies.\n\n"
            f"RESUME TEXT:\n{scrubbed_text[:12000]}"
        )
        try:
            with httpx.Client(timeout=self._settings.gemini_timeout_seconds) as client:
                resp = client.post(
                    endpoint,
                    headers={
                        "x-goog-api-key": self._settings.gemini_api_key.strip(),
                        "Content-Type": "application/json",
                    },
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
                    },
                )
            if resp.status_code != 200:
                logger.warning("Gemini skill enhancement skipped: status=%s", resp.status_code)
                return None
            payload = resp.json()
            text = (
                payload.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            parsed = json.loads(text)
            if not isinstance(parsed, dict):
                return None
            grounded: dict[str, list[str]] = {}
            for key in (
                "technical_skills",
                "programming_languages",
                "frameworks",
                "tools",
                "competencies",
            ):
                items = parsed.get(key) or []
                verified: list[str] = []
                if isinstance(items, list):
                    for raw_item in items:
                        if isinstance(raw_item, str) and ResumeParser.is_skill_grounded_in_text(
                            raw_item, scrubbed_text
                        ):
                            _dedupe_add(verified, raw_item)
                grounded[key] = verified
            return grounded
        except Exception as exc:
            logger.warning("Gemini skill enhancement failed safely: %s", type(exc).__name__)
            return None

    def _build_skills_response(
        self,
        row: dict[str, Any],
        stored_override: dict[str, Any] | None = None,
        persisted: bool = True,
        extra_notes: list[str] | None = None,
    ) -> ResumeSkillsResponse:
        extraction_status = ExtractionStatus(str(row.get("extraction_status") or "pending"))
        raw_saved = stored_override if stored_override is not None else row.get("extracted_skills")
        notes = list(extra_notes or [])

        if isinstance(raw_saved, dict):
            return ResumeSkillsResponse(
                resume_id=UUID(str(row["id"])),
                file_name=str(row["file_name"]),
                file_type=ResumeFileType(str(row["file_type"])),
                extraction_status=extraction_status,
                extraction_method=str(raw_saved.get("extraction_method") or "deterministic"),
                gemini_configured=self._gemini_configured,
                gemini_enhanced=bool(raw_saved.get("gemini_enhanced", False)),
                user_corrected=bool(raw_saved.get("user_corrected", False)),
                persisted=persisted,
                technical_skills=[str(s) for s in (raw_saved.get("technical_skills") or [])],
                programming_languages=[str(s) for s in (raw_saved.get("programming_languages") or [])],
                frameworks=[str(s) for s in (raw_saved.get("frameworks") or [])],
                tools=[str(s) for s in (raw_saved.get("tools") or [])],
                competencies=[str(s) for s in (raw_saved.get("competencies") or [])],
                updated_at=row.get("skills_updated_at") or row.get("updated_at"),
                notes=notes,
            )

        extracted_text = row.get("extracted_text") or ""
        bundle = ResumeParser.extract_skills_bundle(
            extracted_text, extraction_status=extraction_status
        )
        if extraction_status == ExtractionStatus.SCANNED_OR_EMPTY:
            notes.append(
                "No selectable text was found in this resume. Upload a text-based PDF or DOCX, or add skills manually."
            )
        return ResumeSkillsResponse(
            resume_id=UUID(str(row["id"])),
            file_name=str(row["file_name"]),
            file_type=ResumeFileType(str(row["file_type"])),
            extraction_status=extraction_status,
            extraction_method="deterministic",
            gemini_configured=self._gemini_configured,
            gemini_enhanced=False,
            user_corrected=False,
            persisted=persisted,
            technical_skills=bundle["technical_skills"],
            programming_languages=bundle["programming_languages"],
            frameworks=bundle["frameworks"],
            tools=bundle["tools"],
            competencies=bundle["competencies"],
            updated_at=row.get("skills_updated_at") or row.get("updated_at"),
            notes=notes,
        )

    def get_resume_skills(self, user_id: UUID) -> ResumeSkillsResponse:
        row = self._run_db(
            lambda: self._repo.get_by_user_id(user_id),
            "get_resume_skills",
            "Failed to load resume skills.",
        )
        if row is None:
            raise NotFoundError("No resume uploaded for this account.")
        return self._build_skills_response(row)

    def extract_resume_skills(
        self,
        user_id: UUID,
        *,
        use_gemini: bool = False,
    ) -> ResumeSkillsResponse:
        row = self._run_db(
            lambda: self._repo.get_by_user_id(user_id),
            "get_resume_for_skill_extraction",
            "Failed to look up resume.",
        )
        if row is None:
            raise NotFoundError("No resume uploaded for this account.")

        storage_path = str(row["storage_path"])
        if not storage_path.startswith(f"{user_id}/"):
            raise BadRequestError("Invalid resume storage ownership.")

        data = self._run_db(
            lambda: self._repo.download_file(self._bucket_name, storage_path),
            "download_resume_for_skill_extraction",
            "Failed to retrieve resume file from private storage.",
        )

        file_type = ResumeFileType(str(row["file_type"]))
        if file_type == ResumeFileType.PDF:
            extracted_text, extraction_status, note = _extract_pdf_text(data)
        else:
            extracted_text, extraction_status, note = _extract_docx_text(data)

        scrubbed = ResumeParser.scrub_for_skill_extraction(extracted_text)
        bundle = ResumeParser.extract_skills_bundle(
            scrubbed,
            extraction_status=extraction_status,
        )
        notes: list[str] = []
        if note:
            notes.append(note)

        gemini_enhanced = False
        extraction_method = "deterministic"
        if use_gemini:
            if not self._gemini_configured:
                notes.append(
                    "Gemini enhancement was requested, but GEMINI_API_KEY is not configured on the backend. Used deterministic extraction."
                )
            elif scrubbed:
                gemini_bundle = self._call_gemini_skill_extractor(scrubbed)
                if gemini_bundle:
                    for key in (
                        "technical_skills",
                        "programming_languages",
                        "frameworks",
                        "tools",
                        "competencies",
                    ):
                        for item in gemini_bundle.get(key, []):
                            _dedupe_add(bundle[key], item)
                    for group_key in ("programming_languages", "frameworks", "tools"):
                        for item in bundle[group_key]:
                            _dedupe_add(bundle["technical_skills"], item)
                    gemini_enhanced = True
                    extraction_method = "deterministic+gemini"

        now_iso = datetime.now(timezone.utc).isoformat()
        skills_payload = {
            "technical_skills": bundle["technical_skills"],
            "programming_languages": bundle["programming_languages"],
            "frameworks": bundle["frameworks"],
            "tools": bundle["tools"],
            "competencies": bundle["competencies"],
            "extraction_method": extraction_method,
            "gemini_enhanced": gemini_enhanced,
            "user_corrected": False,
        }

        persisted = True
        updated_row = row
        try:
            saved = self._repo.update_extracted_skills(user_id, skills_payload, now_iso)
            if saved:
                updated_row = saved
        except Exception as exc:
            if _is_missing_skills_column_error(exc):
                persisted = False
                notes.append(
                    "Database migration 20261208000001_resume_skills.sql is required to save extracted skills to public.resumes."
                )
            else:
                raise InternalServerError("Failed to save extracted resume skills.") from exc

        return self._build_skills_response(
            updated_row,
            stored_override=skills_payload,
            persisted=persisted,
            extra_notes=notes,
        )

    def update_resume_skills(
        self,
        user_id: UUID,
        payload: ResumeSkillsUpdateRequest,
    ) -> ResumeSkillsResponse:
        existing = self._run_db(
            lambda: self._repo.get_by_user_id(user_id),
            "get_resume_before_skill_update",
            "Failed to look up resume.",
        )
        if existing is None:
            raise NotFoundError("No resume uploaded for this account.")

        storage_path = str(existing["storage_path"])
        if not storage_path.startswith(f"{user_id}/"):
            raise BadRequestError("Invalid resume storage ownership.")

        merged_technical: list[str] = list(payload.technical_skills)
        for group in (payload.programming_languages, payload.frameworks, payload.tools):
            for item in group:
                _dedupe_add(merged_technical, item)

        skills_payload = {
            "technical_skills": merged_technical[:60],
            "programming_languages": list(payload.programming_languages),
            "frameworks": list(payload.frameworks),
            "tools": list(payload.tools),
            "competencies": list(payload.competencies),
            "extraction_method": "manual_review",
            "gemini_enhanced": False,
            "user_corrected": True,
        }
        now_iso = datetime.now(timezone.utc).isoformat()
        updated_row = self._run_db(
            lambda: self._repo.update_extracted_skills(user_id, skills_payload, now_iso),
            "update_resume_skills",
            "Failed to update resume skills.",
        )
        return self._build_skills_response(
            updated_row or existing,
            stored_override=skills_payload,
            persisted=True,
        )
