from collections.abc import Callable
from datetime import date, datetime
from typing import Any
from uuid import UUID

from supabase import Client

from app.schemas.common import PostingType, ReportReason, ReportStatus, RiskLevel


class _BaseRepository:
    def __init__(self, client_or_factory: Client | Callable[[], Client]) -> None:
        self._client_or_factory = client_or_factory

    @property
    def _client(self) -> Client:
        if callable(self._client_or_factory):
            return self._client_or_factory()
        return self._client_or_factory


class ProfileRepository(_BaseRepository):
    """Data access for the `profiles` table (DATABASE_SCHEMA.md §4.2)."""

    def get_by_id(self, user_id: UUID) -> dict[str, Any] | None:
        response = (
            self._client.table("profiles")
            .select("*")
            .eq("id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def update_by_id(self, user_id: UUID, fields: dict[str, Any]) -> dict[str, Any] | None:
        if not fields:
            return self.get_by_id(user_id)
        response = (
            self._client.table("profiles")
            .update(fields)
            .eq("id", str(user_id))
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def delete_auth_user(self, user_id: UUID) -> None:
        """Delete user from Supabase Auth (cascades to public.profiles and owned data)."""
        self._client.auth.admin.delete_user(str(user_id))


class ResumeRepository(_BaseRepository):
    """Data access for `public.resumes` metadata and private Supabase Storage files."""

    _BASE_RESUME_COLS = (
        "id, user_id, file_name, storage_path, file_type, file_size, "
        "extraction_status, extraction_note, extracted_text, created_at, updated_at"
    )
    _EXTENDED_RESUME_COLS = (
        f"{_BASE_RESUME_COLS}, extracted_skills, skills_updated_at"
    )

    def get_by_user_id(self, user_id: UUID) -> dict[str, Any] | None:
        try:
            response = (
                self._client.table("resumes")
                .select(self._EXTENDED_RESUME_COLS)
                .eq("user_id", str(user_id))
                .limit(1)
                .execute()
            )
        except Exception as exc:
            msg = str(exc).lower()
            code = str(getattr(exc, "code", "") or "").upper()
            if code in {"PGRST204", "42703"} or "extracted_skills" in msg or "skills_updated_at" in msg:
                response = (
                    self._client.table("resumes")
                    .select(self._BASE_RESUME_COLS)
                    .eq("user_id", str(user_id))
                    .limit(1)
                    .execute()
                )
            else:
                raise
        rows = response.data or []
        return rows[0] if rows else None

    def upsert_for_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = (
            self._client.table("resumes")
            .upsert(payload, on_conflict="user_id")
            .execute()
        )
        return response.data[0]

    def update_extracted_skills(
        self,
        user_id: UUID,
        extracted_skills: dict[str, Any],
        skills_updated_at: str,
    ) -> dict[str, Any] | None:
        response = (
            self._client.table("resumes")
            .update(
                {
                    "extracted_skills": extracted_skills,
                    "skills_updated_at": skills_updated_at,
                }
            )
            .eq("user_id", str(user_id))
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def delete_by_user_id(self, user_id: UUID) -> dict[str, Any] | None:
        existing = self.get_by_user_id(user_id)
        if existing is None:
            return None
        self._client.table("resumes").delete().eq("user_id", str(user_id)).execute()
        return existing

    def upload_file(self, bucket: str, storage_path: str, content: bytes, content_type: str) -> None:
        self._client.storage.from_(bucket).upload(
            path=storage_path,
            file=content,
            file_options={"content-type": content_type, "upsert": "true"},
        )

    def download_file(self, bucket: str, storage_path: str) -> bytes:
        return self._client.storage.from_(bucket).download(path=storage_path)

    def delete_file(self, bucket: str, storage_path: str) -> None:
        self._client.storage.from_(bucket).remove(paths=[storage_path])

    def count_all(self) -> int:
        response = (
            self._client.table("profiles")
            .select("id", count="exact")
            .limit(1)
            .execute()
        )
        return response.count or 0


class AnalysisRepository(_BaseRepository):
    """Data access for `analyses`, `analysis_red_flags`, and `analysis_feedback`."""

    def count_recent_by_user(self, user_id: UUID, since: datetime) -> int:
        response = (
            self._client.table("analyses")
            .select("id", count="exact")
            .eq("user_id", str(user_id))
            .gte("created_at", since.isoformat())
            .limit(1)
            .execute()
        )
        return response.count or 0

    def create_analysis(
        self,
        analysis_data: dict[str, Any],
        red_flags: list[dict[str, Any]],
    ) -> dict[str, Any]:
        inserted = self._client.table("analyses").insert(analysis_data).execute()
        row = inserted.data[0]
        if red_flags:
            flag_rows = [
                {
                    "analysis_id": row["id"],
                    "code": flag["code"],
                    "severity": flag["severity"],
                    "message": flag["message"],
                    "evidence": flag.get("evidence"),
                }
                for flag in red_flags
            ]
            self._client.table("analysis_red_flags").insert(flag_rows).execute()
        return row

    def get_by_id_for_user(self, analysis_id: UUID, user_id: UUID) -> dict[str, Any] | None:
        response = (
            self._client.table("analyses")
            .select("*, analysis_red_flags(*), analysis_feedback(*)")
            .eq("id", str(analysis_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def list_for_user(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        risk_level: RiskLevel | None = None,
        posting_type: PostingType | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        query = (
            self._client.table("analyses")
            .select("*, analysis_red_flags(id), analysis_feedback(id)", count="exact")
            .eq("user_id", str(user_id))
        )
        if risk_level is not None:
            query = query.eq("risk_level", risk_level.value)
        if posting_type is not None:
            query = query.eq("posting_type", posting_type.value)
        if from_date is not None:
            query = query.gte("created_at", f"{from_date.isoformat()}T00:00:00Z")
        if to_date is not None:
            query = query.lte("created_at", f"{to_date.isoformat()}T23:59:59.999999Z")
        if search and search.strip():
            # Prevent commas/parentheses in user search input from breaking PostgREST .or_() syntax.
            sanitized = " ".join(
                search.strip().replace(",", " ").replace("(", " ").replace(")", " ").split()
            )
            if sanitized:
                query = query.or_(
                    f"job_title.ilike.%{sanitized}%,company_name.ilike.%{sanitized}%"
                )

        offset = (page - 1) * page_size
        response = (
            query.order("created_at", desc=True)
            .range(offset, offset + page_size - 1)
            .execute()
        )
        return (response.data or []), (response.count or 0)

    def delete_for_user(self, analysis_id: UUID, user_id: UUID) -> bool:
        response = (
            self._client.table("analyses")
            .delete()
            .eq("id", str(analysis_id))
            .eq("user_id", str(user_id))
            .execute()
        )
        return bool(response.data)

    def update_explanation(
        self,
        analysis_id: UUID,
        user_id: UUID,
        status: str,
        summary: str | None,
        recommendations: list[str],
    ) -> dict[str, Any] | None:
        response = (
            self._client.table("analyses")
            .update(
                {
                    "explanation_status": status,
                    "explanation_summary": summary,
                    "explanation_recommendations": recommendations,
                }
            )
            .eq("id", str(analysis_id))
            .eq("user_id", str(user_id))
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def upsert_feedback(
        self,
        analysis_id: UUID,
        user_id: UUID,
        is_correct: bool,
        comment: str | None,
    ) -> dict[str, Any]:
        payload = {
            "analysis_id": str(analysis_id),
            "user_id": str(user_id),
            "is_correct": is_correct,
            "comment": comment,
        }
        response = (
            self._client.table("analysis_feedback")
            .upsert(payload, on_conflict="analysis_id,user_id")
            .execute()
        )
        return response.data[0]

    def count_all(self) -> int:
        response = (
            self._client.table("analyses")
            .select("id", count="exact")
            .limit(1)
            .execute()
        )
        return response.count or 0

    def count_by_risk_level(self, user_id: UUID | None = None) -> dict[str, int]:
        counts: dict[str, int] = {}
        for level in RiskLevel:
            query = (
                self._client.table("analyses")
                .select("id", count="exact")
                .eq("risk_level", level.value)
            )
            if user_id is not None:
                query = query.eq("user_id", str(user_id))
            response = query.limit(1).execute()
            counts[level.value] = response.count or 0
        return counts

    def count_by_posting_type(self, user_id: UUID) -> dict[str, int]:
        counts: dict[str, int] = {}
        for posting_type in PostingType:
            response = (
                self._client.table("analyses")
                .select("id", count="exact")
                .eq("user_id", str(user_id))
                .eq("posting_type", posting_type.value)
                .limit(1)
                .execute()
            )
            counts[posting_type.value] = response.count or 0
        return counts

    def get_feedback_counts(self) -> dict[str, int]:
        correct_resp = (
            self._client.table("analysis_feedback")
            .select("id", count="exact")
            .eq("is_correct", True)
            .limit(1)
            .execute()
        )
        incorrect_resp = (
            self._client.table("analysis_feedback")
            .select("id", count="exact")
            .eq("is_correct", False)
            .limit(1)
            .execute()
        )
        marked_correct = correct_resp.count or 0
        marked_incorrect = incorrect_resp.count or 0
        return {
            "total": marked_correct + marked_incorrect,
            "marked_correct": marked_correct,
            "marked_incorrect": marked_incorrect,
        }


class ReportRepository(_BaseRepository):
    """Data access for the `reports` table (DATABASE_SCHEMA.md §4.6)."""

    def count_recent_by_user(self, user_id: UUID, since: datetime) -> int:
        response = (
            self._client.table("reports")
            .select("id", count="exact")
            .eq("user_id", str(user_id))
            .gte("created_at", since.isoformat())
            .limit(1)
            .execute()
        )
        return response.count or 0

    def create_report(self, report_data: dict[str, Any]) -> dict[str, Any]:
        response = self._client.table("reports").insert(report_data).execute()
        return response.data[0]

    def get_by_id_for_user(self, report_id: UUID, user_id: UUID) -> dict[str, Any] | None:
        response = (
            self._client.table("reports")
            .select("*")
            .eq("id", str(report_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def list_for_user(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        status: ReportStatus | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        query = (
            self._client.table("reports")
            .select("*", count="exact")
            .eq("user_id", str(user_id))
        )
        if status is not None:
            query = query.eq("status", status.value)
        offset = (page - 1) * page_size
        response = (
            query.order("created_at", desc=True)
            .range(offset, offset + page_size - 1)
            .execute()
        )
        return (response.data or []), (response.count or 0)

    def get_by_id_admin(self, report_id: UUID) -> dict[str, Any] | None:
        response = (
            self._client.table("reports")
            .select("*, reporter:profiles!reports_user_id_fkey(id, full_name)")
            .eq("id", str(report_id))
            .limit(1)
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def list_all_admin(
        self,
        page: int,
        page_size: int,
        status: ReportStatus | None = None,
        reason: ReportReason | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        query = self._client.table("reports").select(
            "*, reporter:profiles!reports_user_id_fkey(id, full_name)",
            count="exact",
        )
        if status is not None:
            query = query.eq("status", status.value)
        if reason is not None:
            query = query.eq("reason", reason.value)
        offset = (page - 1) * page_size
        response = (
            query.order("created_at", desc=True)
            .range(offset, offset + page_size - 1)
            .execute()
        )
        return (response.data or []), (response.count or 0)

    def update_admin(self, report_id: UUID, fields: dict[str, Any]) -> dict[str, Any] | None:
        response = (
            self._client.table("reports")
            .update(fields)
            .eq("id", str(report_id))
            .execute()
        )
        rows = response.data or []
        if not rows:
            return None
        return self.get_by_id_admin(report_id)

    def count_by_user(self, user_id: UUID) -> int:
        response = (
            self._client.table("reports")
            .select("id", count="exact")
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        return response.count or 0

    def count_by_status(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for status in ReportStatus:
            response = (
                self._client.table("reports")
                .select("id", count="exact")
                .eq("status", status.value)
                .limit(1)
                .execute()
            )
            counts[status.value] = response.count or 0
        return counts


class NotificationRepository(_BaseRepository):
    """Data access for `public.notifications` delivery tracking and user notification history."""

    def get_by_dedupe_key(self, user_id: UUID, dedupe_key: str) -> dict[str, Any] | None:
        response = (
            self._client.table("notifications")
            .select("*")
            .eq("user_id", str(user_id))
            .eq("dedupe_key", dedupe_key)
            .limit(1)
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = self._client.table("notifications").insert(payload).execute()
        return response.data[0]

    def update_for_user(
        self, notification_id: UUID, user_id: UUID, fields: dict[str, Any]
    ) -> dict[str, Any] | None:
        response = (
            self._client.table("notifications")
            .update(fields)
            .eq("id", str(notification_id))
            .eq("user_id", str(user_id))
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None

    def list_for_user(
        self,
        user_id: UUID,
        limit: int = 20,
    ) -> tuple[list[dict[str, Any]], int, int]:
        rows_resp = (
            self._client.table("notifications")
            .select("*", count="exact")
            .eq("user_id", str(user_id))
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        unread_resp = (
            self._client.table("notifications")
            .select("id", count="exact")
            .eq("user_id", str(user_id))
            .eq("is_read", False)
            .limit(1)
            .execute()
        )
        return (rows_resp.data or []), (rows_resp.count or 0), (unread_resp.count or 0)
