from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import math
import threading
from uuid import UUID

from app.core.exceptions import RateLimitedError
from app.schemas.analysis import ExplanationSchema, RedFlagSchema
from app.schemas.common import (
    ExplanationStatus,
    MlLabel,
    PostingType,
    RedFlagCode,
    RiskLevel,
    Severity,
)

logger = logging.getLogger(__name__)

_SEVERITY_RANK: dict[Severity, int] = {
    Severity.HIGH: 0,
    Severity.MEDIUM: 1,
    Severity.LOW: 2,
}

_FLAG_RECOMMENDATIONS: dict[RedFlagCode, str] = {
    RedFlagCode.UPFRONT_FEE_REQUESTED: (
        "Do not pay any registration, training, kit, or security deposit fee to apply or receive an offer."
    ),
    RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED: (
        "Do not share Aadhaar, PAN, passport, bank credentials, or OTPs prior to verified onboarding."
    ),
    RedFlagCode.INSTANT_OFFER_NO_INTERVIEW: (
        "Treat offers promised without an interview or formal assessment with caution and confirm the hiring process directly."
    ),
    RedFlagCode.GUARANTEED_INCOME_CLAIM: (
        "Verify unrealistic or guaranteed compensation claims against market norms and a written employment contract."
    ),
    RedFlagCode.FREE_EMAIL_DOMAIN: (
        "Verify that the recruiter can correspond from the employer's official corporate email domain rather than a free email provider."
    ),
    RedFlagCode.MESSAGING_APP_CONTACT_ONLY: (
        "Avoid conducting the entire hiring process over WhatsApp or Telegram alone; request official company email or video communication."
    ),
    RedFlagCode.MISSING_COMPANY_INFO: (
        "Independently verify the employer's legal registration, official website, and physical office details before applying."
    ),
    RedFlagCode.SUSPICIOUS_URL: (
        "Do not click unverified shortened, punycode, or IP-based links; navigate directly to the employer's official careers page."
    ),
    RedFlagCode.URGENCY_PRESSURE: (
        "Take time to verify the opportunity independently and ignore artificial deadlines or pressure to act immediately."
    ),
    RedFlagCode.VAGUE_DESCRIPTION: (
        "Request a clear written outline of role responsibilities, required qualifications, and evaluation steps before proceeding."
    ),
}

_RISK_BASELINE_RECOMMENDATIONS: dict[RiskLevel, tuple[str, ...]] = {
    RiskLevel.HIGH: (
        "Pause before sharing personal documents or attending unverified onboarding steps until the employer is independently confirmed.",
        "Cross-check the role directly on the organization's official careers website or through official company channels.",
    ),
    RiskLevel.MEDIUM: (
        "Verify the company's official domain, recruiter identity, and interview schedule independently before sharing sensitive details.",
        "Confirm all compensation terms and role expectations in writing prior to accepting an offer.",
    ),
    RiskLevel.LOW: (
        "Even with a low risk level, verify the employer's official website and recruiter identity independently before sharing personal information.",
        "Keep a copy of the original posting and interview correspondence for your records.",
    ),
}


@dataclass(frozen=True)
class ExplanationInput:
    """Inputs used to construct a deterministic explanation without mutating verdicts."""

    posting_type: PostingType
    job_title: str
    company_name: str | None
    location: str | None
    salary_text: str | None
    contact_email: str | None
    contact_phone: str | None
    posting_url: str | None
    description: str
    ml_label: MlLabel
    ml_score: float
    risk_level: RiskLevel
    red_flags: list[RedFlagSchema]


class ExplanationService:
    """Deterministic Python explanation, recommendation, and retry-limit service (no external LLMs).

    NOTE ON RETRY RATE LIMITING:
    The rolling 24-hour retry tracker uses a thread-safe, process-local in-memory store so
    ``EXPLANATION_RETRY_LIMIT`` can be enforced without modifying ``DATABASE_SCHEMA.md``.
    Before deploying across multiple worker processes or instances, replace this tracker with
    persistent or shared storage (such as Redis or a dedicated database table).
    """

    def __init__(self, daily_retry_limit: int = 5) -> None:
        self._daily_retry_limit = max(1, daily_retry_limit)
        self._retry_lock = threading.Lock()
        self._retry_timestamps: dict[UUID, deque[datetime]] = {}

    def check_and_record_retry(self, user_id: UUID, now: datetime | None = None) -> None:
        """Enforce the per-user rolling 24-hour retry limit for genuine retry attempts."""
        current_time = now or datetime.now(timezone.utc)
        cutoff = current_time - timedelta(hours=24)

        with self._retry_lock:
            stale_users: list[UUID] = []
            for tracked_user, tracked_history in self._retry_timestamps.items():
                while tracked_history and tracked_history[0] <= cutoff:
                    tracked_history.popleft()
                if not tracked_history:
                    stale_users.append(tracked_user)
            for stale_user in stale_users:
                del self._retry_timestamps[stale_user]

            history = self._retry_timestamps.get(user_id)
            if history is not None and len(history) >= self._daily_retry_limit:
                raise RateLimitedError(
                    f"Explanation retry limit of {self._daily_retry_limit} per 24 hours reached."
                )

            if history is None:
                history = deque()
                self._retry_timestamps[user_id] = history
            history.append(current_time)

    @staticmethod
    def _format_score_percent(score: float) -> str | None:
        if not math.isfinite(score):
            return None
        clamped = min(max(score, 0.0), 1.0)
        return f"{round(clamped * 100)}%"

    @staticmethod
    def _ordered_flags(red_flags: list[RedFlagSchema]) -> list[RedFlagSchema]:
        return sorted(red_flags, key=lambda flag: (_SEVERITY_RANK[flag.severity], flag.code.value))

    def _build_summary(self, data: ExplanationInput) -> str:
        posting_kind = "internship" if data.posting_type == PostingType.INTERNSHIP else "job"
        title_ref = data.job_title.strip() or f"this {posting_kind} posting"
        score_pct = self._format_score_percent(data.ml_score)
        score_phrase = (
            f"an uncalibrated margin-derived risk score of {score_pct}"
            if score_pct is not None
            else "an unavailable (non-finite) margin-derived risk score"
        )

        # 1. Overall risk and accurate uncalibrated ML score description.
        if data.ml_label == MlLabel.FAKE:
            ml_sentence = (
                f"For '{title_ref}', the Linear SVM + TF-IDF model classified the posting text as "
                f"'fake' with {score_phrase}."
            )
        else:
            ml_sentence = (
                f"For '{title_ref}', the Linear SVM + TF-IDF model classified the posting text as "
                f"'legitimate' with {score_phrase}."
            )

        # 2. Risk level + ML/rule interaction without mutating verdicts or fabricating proof.
        ordered_flags = self._ordered_flags(data.red_flags)
        high_flags = [f for f in ordered_flags if f.severity == Severity.HIGH]
        medium_flags = [f for f in ordered_flags if f.severity == Severity.MEDIUM]
        low_flags = [f for f in ordered_flags if f.severity == Severity.LOW]

        if not ordered_flags:
            if data.ml_label == MlLabel.FAKE or data.risk_level in (RiskLevel.HIGH, RiskLevel.MEDIUM):
                signal_sentence = (
                    f"Although no deterministic red-flag patterns were triggered, the model's text "
                    f"features placed the overall risk level at '{data.risk_level.value}'."
                )
            else:
                signal_sentence = (
                    f"No deterministic red-flag patterns were triggered, resulting in a "
                    f"'{data.risk_level.value}' overall risk level."
                )
        else:
            flag_highlights = ", ".join(
                f"{flag.code.value.lower().replace('_', ' ')} ({flag.severity.value})"
                for flag in ordered_flags[:3]
            )
            extra_count = len(ordered_flags) - 3
            extra_note = f" plus {extra_count} more check(s)" if extra_count > 0 else ""

            if (
                data.ml_label == MlLabel.LEGITIMATE
                and (high_flags or len(medium_flags) >= 2)
                and data.risk_level in (RiskLevel.MEDIUM, RiskLevel.HIGH)
            ):
                signal_sentence = (
                    f"While the ML text classification was 'legitimate', deterministic rule checks "
                    f"raised {len(ordered_flags)} warning sign(s) ({flag_highlights}{extra_note}), "
                    f"escalating the overall risk level to '{data.risk_level.value}'."
                )
            else:
                severity_parts = []
                if high_flags:
                    severity_parts.append(f"{len(high_flags)} high-severity")
                if medium_flags:
                    severity_parts.append(f"{len(medium_flags)} medium-severity")
                if low_flags:
                    severity_parts.append(f"{len(low_flags)} low-severity")
                severity_summary = ", ".join(severity_parts)
                signal_sentence = (
                    f"Rule-engine checks also flagged {len(ordered_flags)} item(s) "
                    f"({severity_summary}: {flag_highlights}{extra_note}), resulting in a "
                    f"'{data.risk_level.value}' overall risk level."
                )

        # 3. Missing verification context & decision-support disclaimer.
        missing_details: list[str] = []
        if not (data.company_name and data.company_name.strip()):
            missing_details.append("company name")
        if not (data.contact_email and data.contact_email.strip()):
            missing_details.append("recruiter email")
        if not data.posting_url:
            missing_details.append("posting URL")

        disclaimer = (
            "This assessment is a decision-support signal rather than proof of authenticity or fraud."
        )
        if missing_details:
            missing_note = (
                f"Optional verification fields not provided ({', '.join(missing_details)}) limit "
                f"automated checks and should be confirmed independently. {disclaimer}"
            )
        else:
            missing_note = disclaimer

        return f"{ml_sentence} {signal_sentence} {missing_note}"

    def _build_recommendations(self, data: ExplanationInput) -> list[str]:
        recommendations: list[str] = []
        seen: set[str] = set()

        def add_rec(text: str) -> None:
            if text not in seen:
                seen.add(text)
                recommendations.append(text)

        for flag in self._ordered_flags(data.red_flags):
            rec = _FLAG_RECOMMENDATIONS.get(flag.code)
            if rec:
                add_rec(rec)

        for baseline in _RISK_BASELINE_RECOMMENDATIONS[data.risk_level]:
            if len(recommendations) >= 6:
                break
            add_rec(baseline)

        return recommendations[:6]

    def generate(self, data: ExplanationInput) -> ExplanationSchema:
        """Deterministically generate a completed ExplanationSchema from real analysis outputs."""
        summary = self._build_summary(data)
        recommendations = self._build_recommendations(data)
        return ExplanationSchema(
            status=ExplanationStatus.COMPLETED,
            summary=summary,
            recommendations=recommendations,
        )

    def generate_safe(self, data: ExplanationInput) -> ExplanationSchema:
        """Generate an explanation safely; return status='failed' on unexpected errors."""
        try:
            return self.generate(data)
        except Exception as exc:
            logger.exception(
                "Deterministic explanation generation failed unexpectedly: %s",
                type(exc).__name__,
            )
            return ExplanationSchema(
                status=ExplanationStatus.FAILED,
                summary=None,
                recommendations=[],
            )
