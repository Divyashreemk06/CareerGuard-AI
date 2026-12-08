from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import re
import threading
from uuid import UUID

from app.core.exceptions import RateLimitedError
from app.schemas.chatbot import (
    ChatbotMatchType,
    ChatbotQueryResponse,
    ChatbotRouteLink,
    ChatbotSuggestionsResponse,
)

# Minimum similarity score and margin required for fuzzy fallback matching.
CONFIDENCE_THRESHOLD = 0.42
AMBIGUITY_MARGIN = 0.05
HIGH_CONFIDENCE_OVERRIDE = 0.72

_GREETING_MESSAGE = (
    "Hi! I am the CareerGuard AI Portal Help Assistant. Ask me how to submit postings, "
    "read risk levels and red flags, check history, submit feedback, or manage reports."
)

_DEFAULT_SUGGESTED_QUESTIONS: tuple[str, ...] = (
    "What is CareerGuard AI?",
    "How do I analyze a posting?",
    "What do low, medium, and high risk mean?",
    "What are red flags?",
    "How do I view analysis details?",
    "How do I submit feedback?",
)

_FALLBACK_REPLY = (
    "I can only help with navigating and understanding the CareerGuard AI portal, and I wasn't "
    "sure which part you meant. Try asking about submitting a posting, risk levels, red flags, "
    "analysis history, feedback, reports, failed analyses, or logging out—or pick a question below."
)

_STOP_WORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "into",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "or",
        "please",
        "see",
        "should",
        "tell",
        "the",
        "their",
        "there",
        "this",
        "to",
        "use",
        "using",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "you",
        "your",
    }
)

_TOKEN_SYNONYMS: dict[str, str] = {
    "analyse": "analyze",
    "analysed": "analyzed",
    "analysing": "analyzing",
    "scam": "fake",
    "scams": "fake",
    "fraudulent": "fake",
    "fraud": "fake",
    "legit": "legitimate",
    "genuine": "legitimate",
    "real": "legitimate",
    "signin": "login",
    "signout": "logout",
    "signup": "register",
    "flagged": "flag",
    "flags": "flag",
    "feedbacks": "feedback",
    "reports": "report",
    "reported": "report",
    "reporting": "report",
    "analyses": "analysis",
    "warnings": "warning",
    "errors": "error",
    "failed": "fail",
    "failing": "fail",
    "fails": "fail",
    "retries": "retry",
    "retrying": "retry",
    "downloading": "download",
    "generating": "generate",
    "navigating": "navigate",
    "navigation": "navigate",
    "logging": "log",
    "logged": "log",
    "logs": "log",
    "posting": "post",
    "postings": "post",
    "jobs": "job",
    "internships": "internship",
    "details": "detail",
    "explanations": "explanation",
    "precautions": "precaution",
    "recommendations": "recommendation",
    "listings": "listing",
    "submitted": "submit",
    "submitting": "submit",
    "uploaded": "upload",
    "uploading": "upload",
}

_GREETING_ONLY_PHRASES: frozenset[str] = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "hey there",
        "hi there",
        "hello there",
        "good morning",
        "good afternoon",
        "good evening",
        "thanks",
        "thank you",
        "thank you so much",
        "ok thanks",
        "help",
        "menu",
        "start",
    }
)


@dataclass(frozen=True)
class FAQEntry:
    id: str
    question: str
    category: str
    patterns: tuple[str, ...]
    keywords: tuple[tuple[str, float], ...]
    negative_keywords: tuple[str, ...]
    answer: str
    suggested_routes: tuple[tuple[str, str], ...]
    follow_ups: tuple[str, ...]


_FAQ_ENTRIES: tuple[FAQEntry, ...] = (
    FAQEntry(
        id="what_is_careerguard",
        question="What is CareerGuard AI?",
        category="overview",
        patterns=(
            "what is careerguard ai",
            "about careerguard ai",
            "how does careerguard work",
            "what does this portal do",
            "explain careerguard ai",
        ),
        keywords=(
            ("careerguard", 2.0),
            ("portal", 1.0),
            ("purpose", 1.5),
            ("overview", 1.5),
            ("system", 1.0),
        ),
        negative_keywords=("logout", "feedback", "report", "history"),
        answer=(
            "CareerGuard AI is a decision-support portal that helps you screen job and internship "
            "postings for potential fraud signals. It combines a Linear SVM + TF-IDF text model "
            "(which produces a verdict and an uncalibrated margin-derived risk score), 10 deterministic "
            "red-flag rule checks, and plain-language precautions. It does not verify companies "
            "legally or guarantee that any job is genuine or fake."
        ),
        suggested_routes=(
            ("Open Analyse Job", "/analyze"),
            ("Open Dashboard", "/dashboard"),
        ),
        follow_ups=(
            "How do I analyze a posting?",
            "What do low, medium, and high risk mean?",
            "What are red flags?",
        ),
    ),
    FAQEntry(
        id="register_and_login",
        question="How do I register and log in?",
        category="auth",
        patterns=(
            "how do i register and log in",
            "how do i create an account and sign in",
            "how to register on careerguard",
            "how do i sign in or reset my password",
            "how do i verify my email",
        ),
        keywords=(
            ("register", 2.2),
            ("create account", 2.2),
            ("log in", 2.2),
            ("login", 2.2),
            ("sign in", 2.2),
            ("password", 1.6),
            ("reset password", 2.0),
            ("verification", 1.5),
        ),
        negative_keywords=("log out", "logout", "sign out"),
        answer=(
            "Authentication uses email and password on the public auth pages: open /register "
            "('Create account') to sign up and /login ('Sign in') to access your workspace. "
            "If email verification is enabled, confirm your inbox link (or resend the email from "
            "the login/registration alert). If you forget your password, click 'Forgot password?' "
            "on /login to reset it via /reset-password."
        ),
        suggested_routes=(("Open Profile", "/profile"),),
        follow_ups=(
            "How do I navigate the dashboard?",
            "How do I log out?",
        ),
    ),
    FAQEntry(
        id="logout",
        question="How do I log out?",
        category="auth",
        patterns=(
            "how do i log out",
            "how to logout",
            "how do i sign out of my account",
            "where is the logout button",
        ),
        keywords=(
            ("log out", 2.5),
            ("logout", 2.5),
            ("sign out", 2.5),
        ),
        negative_keywords=("register", "create account", "sign up", "log in", "login", "sign in"),
        answer=(
            "Click 'Logout' at the bottom of the left navigation sidebar (on smaller screens, open "
            "the top-left menu drawer first). Signing out ends your current session and returns you "
            "to /login."
        ),
        suggested_routes=(("Open Dashboard", "/dashboard"),),
        follow_ups=(
            "How do I register and log in?",
            "How do I navigate the dashboard?",
        ),
    ),
    FAQEntry(
        id="submit_posting",
        question="How do I submit a job or internship posting?",
        category="analyze",
        patterns=(
            "how do i submit a job or internship posting",
            "what fields are required to submit a posting",
            "can i upload a pdf or txt file",
            "how do i paste a job description or url",
        ),
        keywords=(
            ("submit", 1.6),
            ("post", 1.3),
            ("upload", 1.8),
            ("pdf", 2.0),
            ("txt", 2.0),
            ("paste", 1.8),
            ("form", 1.4),
            ("field", 1.4),
            ("url", 1.4),
        ),
        negative_keywords=("report", "feedback", "history", "delete"),
        answer=(
            "Open 'Analyse Job' (/analyze) from the sidebar or top header. Pick one of the input "
            "tabs ('Manual Job Details', 'Job URL & Contact', or 'Offer / PDF Upload'), select Job "
            "or Internship, and fill in Job title (3–200 chars) and Job description (30–10,000 chars) "
            "plus any optional company, pay, email, phone, or http(s) URL details. Note: .txt files "
            "(up to 5 MB) load into the description automatically, while server-side PDF parsing is "
            "not enabled yet—copy PDF text into Job description, and note that URLs are checked for "
            "suspicious domains rather than scraped."
        ),
        suggested_routes=(("Open Analyse Job", "/analyze"),),
        follow_ups=(
            "How do I analyze a posting?",
            "What do low, medium, and high risk mean?",
            "What should I do if an analysis fails?",
        ),
    ),
    FAQEntry(
        id="analyze_posting",
        question="How do I analyze a posting?",
        category="analyze",
        patterns=(
            "how do i analyze a posting",
            "how do i check if a job posting is suspicious",
            "how does the job analysis work",
            "where do i run an analysis",
        ),
        keywords=(
            ("analyze", 2.2),
            ("check", 1.4),
            ("screen", 1.6),
            ("run", 1.4),
            ("pipeline", 1.4),
            ("evaluate", 1.5),
        ),
        negative_keywords=("history", "previous", "fail", "detail", "feedback", "delete"),
        answer=(
            "Go to 'Analyse Job' (/analyze), enter the posting's title, type (job or internship), "
            "and full description (plus any recruiter email, phone, or URL you have), and click "
            "'Analyse Posting'. The backend runs the ML text model, 10 deterministic red-flag checks, "
            "and summary/precaution generation (up to 20 analyses per rolling 24 hours), saves the "
            "record, and takes you straight to the analysis details page."
        ),
        suggested_routes=(("Open Analyse Job", "/analyze"),),
        follow_ups=(
            "How do I submit a job or internship posting?",
            "What do low, medium, and high risk mean?",
            "What are red flags?",
        ),
    ),
    FAQEntry(
        id="risk_levels",
        question="What do low, medium, and high risk mean?",
        category="results",
        patterns=(
            "what do low medium and high risk mean",
            "how is risk level calculated",
            "what does the fraud probability percentage mean",
            "explain risk levels and thresholds",
        ),
        keywords=(
            ("risk level", 2.4),
            ("risk", 1.6),
            ("low", 1.3),
            ("medium", 1.3),
            ("high", 1.3),
            ("score", 1.5),
            ("probability", 1.8),
            ("threshold", 1.8),
            ("uncalibrated", 2.0),
        ),
        negative_keywords=("filter", "feedback", "report", "logout"),
        answer=(
            "Each analysis assigns 'low', 'medium', or 'high' risk by combining the ML text model's "
            "uncalibrated margin-derived risk score (shown as 0%–100%, not a calibrated probability) "
            "with deterministic red-flag severity: Low risk means an ML score below 40% and no "
            "high-severity red flags; Medium risk means an ML score from 40% to 69%, or a low "
            "ML score escalated by 1 high-severity red flag; High risk means an ML score of 70% or "
            "higher, or 2+ high-severity red flags. Risk levels are decision-support signals, not proof."
        ),
        suggested_routes=(
            ("Open Analyse Job", "/analyze"),
            ("Open Analysis History", "/analyses"),
        ),
        follow_ups=(
            "What are red flags?",
            "How do I view analysis details?",
        ),
    ),
    FAQEntry(
        id="red_flags",
        question="What are red flags?",
        category="results",
        patterns=(
            "what are red flags",
            "how do red flag checks work",
            "what do high medium low severity flags mean",
            "why did my analysis show warning flags",
        ),
        keywords=(
            ("red flag", 2.5),
            ("flag", 1.8),
            ("heuristic", 1.8),
            ("severity", 1.4),
            ("rule", 1.5),
            ("upfront fee", 1.5),
            ("aadhaar", 1.5),
        ),
        negative_keywords=("report", "feedback"),
        answer=(
            "Red flags are 10 deterministic rule checks applied to the posting text and contact fields "
            "with low, medium, or high severity—covering upfront fees, sensitive document/OTP "
            "requests, instant no-interview offers, guaranteed-income claims, free email domains, "
            "WhatsApp/Telegram-only contact, missing company info, suspicious URLs, urgency pressure, "
            "and vague descriptions. They appear under 'Red flags & things to check' with matched "
            "text snippets as prompts to verify independently, not definitive proof."
        ),
        suggested_routes=(
            ("Open Analyse Job", "/analyze"),
            ("Open Analysis History", "/analyses"),
        ),
        follow_ups=(
            "What do low, medium, and high risk mean?",
            "How do I generate and view reports?",
        ),
    ),
    FAQEntry(
        id="view_history",
        question="How do I view previous analyses?",
        category="history",
        patterns=(
            "how do i view previous analyses",
            "where can i see my past analyses",
            "how do i search or filter analysis history",
            "how to find old job checks",
        ),
        keywords=(
            ("history", 2.2),
            ("previous", 2.0),
            ("past", 1.8),
            ("old", 1.5),
            ("search", 1.6),
            ("filter", 1.6),
            ("list", 1.3),
        ),
        negative_keywords=("report", "feedback", "fail", "detail"),
        answer=(
            "Open 'Analysis History' (/analyses) from the sidebar, or click 'View all' under "
            "'Recent analysis activity' on your Dashboard (/dashboard). You can search by job title "
            "or company name, filter by Risk level (low/medium/high), Posting type (job/internship), "
            "and From/To dates, page through results (10 per page), or reset with 'Clear all filters'."
        ),
        suggested_routes=(("Open Analysis History", "/analyses"),),
        follow_ups=(
            "How do I view analysis details?",
            "How do I navigate the dashboard?",
        ),
    ),
    FAQEntry(
        id="view_details",
        question="How do I view analysis details?",
        category="history",
        patterns=(
            "how do i view analysis details",
            "where do i see full results and precautions for an analysis",
            "how do i open or delete an analysis",
        ),
        keywords=(
            ("detail", 2.0),
            ("full result", 1.8),
            ("open analysis", 2.0),
            ("delete", 1.8),
            ("snapshot", 1.5),
            ("precaution", 1.5),
        ),
        negative_keywords=("report", "feedback", "fail"),
        answer=(
            "Click any posting in 'Recent analysis activity' on /dashboard or in 'Analysis History' "
            "(/analyses) to open its detail view (/analyses/:id). There you can inspect the ML verdict "
            "and risk score meter, 'Red flags & things to check', 'AI Explanation & Precautions', "
            "the 'Submitted posting snapshot', submit feedback, jump to 'Report posting', or click "
            "'Delete' (which removes the analysis and its flags/feedback while keeping linked reports)."
        ),
        suggested_routes=(("Open Analysis History", "/analyses"),),
        follow_ups=(
            "How do I submit feedback?",
            "How do I generate and view reports?",
            "What should I do if an analysis fails?",
        ),
    ),
    FAQEntry(
        id="submit_feedback",
        question="How do I submit feedback?",
        category="history",
        patterns=(
            "how do i submit feedback",
            "how do i mark an analysis accurate or inaccurate",
            "where can i leave feedback on an analysis",
        ),
        keywords=(
            ("feedback", 2.5),
            ("accurate", 2.0),
            ("inaccurate", 2.0),
            ("helpful", 1.6),
            ("comment", 1.4),
            ("rate", 1.3),
        ),
        negative_keywords=("report", "logout", "register"),
        answer=(
            "Open any analysis detail page (/analyses/:id) and go to the 'Was this analysis helpful?' "
            "card. Choose 'Yes, accurate' or 'Inaccurate', add an optional note (up to 1,000 "
            "characters), and click 'Save feedback'. You can revisit the page anytime to update your "
            "feedback on that analysis."
        ),
        suggested_routes=(("Open Analysis History", "/analyses"),),
        follow_ups=(
            "How do I view analysis details?",
            "How do I generate and view reports?",
        ),
    ),
    FAQEntry(
        id="reports_guide",
        question="How do I generate and view reports?",
        category="reports",
        patterns=(
            "how do i generate and view reports",
            "how do i submit a suspicious posting report",
            "can i download a pdf report",
            "where can i track my submitted reports",
        ),
        keywords=(
            ("report", 2.4),
            ("pdf", 1.4),
            ("download", 1.4),
            ("generate", 1.4),
            ("under review", 1.8),
            ("verified", 1.5),
            ("rejected", 1.5),
        ),
        negative_keywords=("feedback", "logout", "register"),
        answer=(
            "In CareerGuard AI, 'Reports' (/reports) is for submitting and tracking suspicious-posting "
            "reports for admin review (up to 10 reports per rolling 24 hours)—there is no PDF report "
            "export feature. To file one, click 'Report posting' on an analysis detail page (pre-fills "
            "analysis ID, company, and URL) or open 'Reports' (/reports) and click 'Submit report', "
            "include at least one of company name, posting URL, or analysis ID plus a reason and "
            "description (10–2,000 chars). View status updates (pending, under review, verified, "
            "rejected) and admin notes under 'Your reports'."
        ),
        suggested_routes=(("Open Reports", "/reports"),),
        follow_ups=(
            "How do I view analysis details?",
            "How do I navigate the dashboard?",
        ),
    ),
    FAQEntry(
        id="navigate_dashboard",
        question="How do I navigate the dashboard?",
        category="navigation",
        patterns=(
            "how do i navigate the dashboard",
            "what is on the dashboard and sidebar",
            "what pages are in the workspace",
            "what are career guide profile and settings",
        ),
        keywords=(
            ("dashboard", 2.3),
            ("navigate", 2.0),
            ("sidebar", 2.0),
            ("menu", 1.6),
            ("workspace", 1.6),
            ("career guide", 1.8),
            ("profile", 1.6),
            ("settings", 1.6),
            ("summary", 1.4),
        ),
        negative_keywords=("logout", "register"),
        answer=(
            "Your Dashboard (/dashboard) shows four summary cards ('Jobs analysed', 'Suspicious "
            "detected', 'Low-risk verified', and 'Profile completion'), your 5 latest entries under "
            "'Recent analysis activity', and 'Career progress & next steps'. Use the collapsible "
            "left sidebar (or mobile menu drawer) to switch between Dashboard (/dashboard), Analyse Job "
            "(/analyze), Analysis History (/analyses), Reports (/reports), Career Guide (/career, "
            "static safety checklists and role tracks), Profile (/profile, edit full name/college), and "
            "Settings (/settings, currently a Coming Soon placeholder)."
        ),
        suggested_routes=(
            ("Open Dashboard", "/dashboard"),
            ("Open Profile", "/profile"),
        ),
        follow_ups=(
            "How do I view previous analyses?",
            "How do I analyze a posting?",
            "How do I log out?",
        ),
    ),
    FAQEntry(
        id="failed_analysis",
        question="What should I do if an analysis fails?",
        category="troubleshooting",
        patterns=(
            "what should i do if an analysis fails",
            "why did my analysis or explanation fail",
            "how do i retry a failed explanation",
            "what does model unavailable or rate limit error mean",
        ),
        keywords=(
            ("fail", 2.3),
            ("error", 1.8),
            ("retry", 2.4),
            ("skipped", 2.0),
            ("unavailable", 2.0),
            ("timeout", 1.8),
            ("limit", 1.6),
            ("503", 2.0),
            ("429", 2.0),
        ),
        negative_keywords=("logout", "register"),
        answer=(
            "First check which step failed: (1) If submitting on /analyze fails, confirm Job title "
            "is 3–200 chars, Description is 30–10,000 chars, and any URL starts with http:// or "
            "https://; a 429 error means you reached the 20 analyses per 24h limit; a 503 "
            "MODEL_UNAVAILABLE error means the backend ML artifacts are not loaded yet; a 401 error "
            "means you need to sign in again. (2) If your analysis saved on /analyses/:id but "
            "'AI Explanation & Precautions' shows 'failed' or 'skipped', your ML score and red flags "
            "are still saved—click 'Retry AI explanation' (up to 5 retries per 24h)."
        ),
        suggested_routes=(
            ("Open Analyse Job", "/analyze"),
            ("Open Analysis History", "/analyses"),
        ),
        follow_ups=(
            "How do I submit a job or internship posting?",
            "How do I view analysis details?",
        ),
    ),
)

_FAQ_BY_ID: dict[str, FAQEntry] = {entry.id: entry for entry in _FAQ_ENTRIES}


class ChatbotService:
    """Deterministic portal-help FAQ matcher with thread-safe rolling per-user rate limiting.

    Note: The in-memory rate-limit tracker is process-local and intended for single-process
    development; multi-worker production deployments must replace it with shared storage.
    """

    def __init__(self, rate_limit_per_minute: int = 30) -> None:
        self._rate_limit_per_minute = max(1, rate_limit_per_minute)
        self._rate_lock = threading.Lock()
        self._request_timestamps: dict[UUID, deque[datetime]] = {}
        self._indexed_entries = [self._prepare_index(entry) for entry in _FAQ_ENTRIES]

    @staticmethod
    def _normalize_text(text: str) -> str:
        lowered = text.lower().strip()
        lowered = re.sub(r"[^a-z0-9\s]", " ", lowered)
        lowered = re.sub(r"\s+", " ", lowered).strip()
        if not lowered:
            return ""
        words = [_TOKEN_SYNONYMS.get(word, word) for word in lowered.split()]
        return " ".join(words)

    @classmethod
    def _meaningful_tokens(cls, normalized_text: str) -> set[str]:
        return {
            token
            for token in normalized_text.split()
            if len(token) > 1 and token not in _STOP_WORDS
        }

    def _prepare_index(
        self, entry: FAQEntry
    ) -> tuple[FAQEntry, list[str], list[set[str]], list[tuple[str, float]], list[str]]:
        patterns = [self._normalize_text(entry.question)] + [
            self._normalize_text(p) for p in entry.patterns
        ]
        pattern_tokens = [self._meaningful_tokens(p) for p in patterns]
        norm_keywords = [(self._normalize_text(kw), weight) for kw, weight in entry.keywords]
        norm_negatives = [self._normalize_text(neg) for neg in entry.negative_keywords]
        return entry, patterns, pattern_tokens, norm_keywords, norm_negatives

    def check_and_record_rate_limit(
        self, user_id: UUID, now: datetime | None = None
    ) -> None:
        """Enforce a per-user rolling 60-second limit on chatbot query calls."""
        current_time = now or datetime.now(timezone.utc)
        cutoff = current_time - timedelta(seconds=60)

        with self._rate_lock:
            stale_users: list[UUID] = []
            for tracked_user, tracked_history in self._request_timestamps.items():
                while tracked_history and tracked_history[0] <= cutoff:
                    tracked_history.popleft()
                if not tracked_history:
                    stale_users.append(tracked_user)
            for stale_user in stale_users:
                del self._request_timestamps[stale_user]

            history = self._request_timestamps.get(user_id)
            if history is not None and len(history) >= self._rate_limit_per_minute:
                raise RateLimitedError(
                    f"Chatbot rate limit of {self._rate_limit_per_minute} requests per minute reached."
                )

            if history is None:
                history = deque()
                self._request_timestamps[user_id] = history
            history.append(current_time)

    @staticmethod
    def get_suggestions() -> ChatbotSuggestionsResponse:
        return ChatbotSuggestionsResponse(
            greeting=_GREETING_MESSAGE,
            suggested_questions=list(_DEFAULT_SUGGESTED_QUESTIONS),
        )

    @staticmethod
    def _build_faq_response(entry: FAQEntry, confidence: float) -> ChatbotQueryResponse:
        return ChatbotQueryResponse(
            reply=entry.answer,
            match_type=ChatbotMatchType.FAQ,
            matched=True,
            topic_id=entry.id,
            confidence=round(min(max(confidence, 0.0), 1.0), 4),
            suggested_routes=[
                ChatbotRouteLink(label=label, path=path)
                for label, path in entry.suggested_routes
            ],
            suggested_questions=list(entry.follow_ups),
        )

    @staticmethod
    def _build_fallback_response(confidence: float = 0.0) -> ChatbotQueryResponse:
        return ChatbotQueryResponse(
            reply=_FALLBACK_REPLY,
            match_type=ChatbotMatchType.FALLBACK,
            matched=False,
            topic_id=None,
            confidence=round(min(max(confidence, 0.0), 1.0), 4),
            suggested_routes=[],
            suggested_questions=list(_DEFAULT_SUGGESTED_QUESTIONS),
        )

    @staticmethod
    def _detect_out_of_scope(normalized: str) -> ChatbotQueryResponse | None:
        # 1. Requests for another user's private records or raw DB data
        other_user_pattern = re.search(
            r"\b(other user|another user|someone else|other student|other people|all users)\b",
            normalized,
        )
        private_history_pattern = re.search(
            r"\b(show|read|list|fetch|tell)\b.*\b(my|last|latest|recent)\b.*\b(analysis|report|score)\b",
            normalized,
        )
        if other_user_pattern or private_history_pattern:
            return ChatbotQueryResponse(
                reply=(
                    "I cannot access personal analysis records or any other user's information. "
                    "You can view only your own saved checks under Analysis History (/analyses) "
                    "and your own reports under Reports (/reports)."
                ),
                match_type=ChatbotMatchType.OUT_OF_SCOPE,
                matched=False,
                topic_id=None,
                confidence=1.0,
                suggested_routes=[
                    ChatbotRouteLink(label="Open Analysis History", path="/analyses"),
                    ChatbotRouteLink(label="Open Reports", path="/reports"),
                ],
                suggested_questions=[
                    "How do I view previous analyses?",
                    "How do I generate and view reports?",
                ],
            )

        # 2. Requests asking the chatbot to verify a company or guarantee legitimacy
        verify_company_pattern = re.search(
            r"\b(verify|confirm|guarantee|prove|check)\b.*\b(company|employer|recruiter|offer|job|internship|post)\b"
            r"|\bis\s+(?!there\b|it\b|careerguard\b|my\s+(?:account|data|password|profile)\b)"
            r"[a-z0-9\s]{1,60}\b(legitimate|fake|safe)\b",
            normalized,
        )
        how_portal_question = bool(
            re.search(
                r"\b(how do i|how can i|how to|what is|what are|where do i|where can i|what does)\b",
                normalized,
            )
            and re.search(
                r"\b(careerguard|portal|post|analyze|check|red flag|risk|report|job|internship)\b",
                normalized,
            )
            and not re.search(
                r"\b(verify|guarantee|prove)\b.*\b(company|employer|recruiter)\b",
                normalized,
            )
        )
        if verify_company_pattern and not how_portal_question:
            return ChatbotQueryResponse(
                reply=(
                    "I cannot verify employers or guarantee that a job or internship is legitimate "
                    "or fake. To screen a specific posting using the ML text model and 10 red-flag "
                    "checks, submit it on the 'Analyse Job' (/analyze) page—and always confirm "
                    "employers independently."
                ),
                match_type=ChatbotMatchType.OUT_OF_SCOPE,
                matched=False,
                topic_id=None,
                confidence=1.0,
                suggested_routes=[
                    ChatbotRouteLink(label="Open Analyse Job", path="/analyze"),
                ],
                suggested_questions=[
                    "How do I analyze a posting?",
                    "What do low, medium, and high risk mean?",
                ],
            )

        # 3. Requests for resume critique, career coaching, or unrelated external topics
        coaching_pattern = re.search(
            r"\b(review my resume|resume review|write my resume|cover letter|mock interview|"
            r"interview prep|salary negotiation|career advice|what career should)\b",
            normalized,
        )
        if coaching_pattern:
            return ChatbotQueryResponse(
                reply=(
                    "I only answer questions about using the CareerGuard AI portal, not personal "
                    "career coaching or resume review. You can browse static role tracks and safety "
                    "checklists on the 'Career Guide' (/career) page."
                ),
                match_type=ChatbotMatchType.OUT_OF_SCOPE,
                matched=False,
                topic_id=None,
                confidence=1.0,
                suggested_routes=[
                    ChatbotRouteLink(label="Open Career Guide", path="/career"),
                    ChatbotRouteLink(label="Open Dashboard", path="/dashboard"),
                ],
                suggested_questions=[
                    "What is CareerGuard AI?",
                    "How do I navigate the dashboard?",
                ],
            )

        return None

    @classmethod
    def _match_explicit_intent(cls, normalized: str) -> str | None:
        """Match unmistakable portal-action intents before fuzzy scoring."""
        padded = f" {normalized} "
        tokens = set(normalized.split())

        # Explicit conflicting auth actions (e.g. "login or logout?", "sign in vs sign out?") stay ambiguous -> fallback
        has_logout = any(p in padded for p in (" log out ", " logout ", " sign out "))
        has_login = any(
            p in padded
            for p in (
                " log in ",
                " login ",
                " sign in ",
                " register ",
                " create account ",
                " reset password ",
                " forgot password ",
                " verify email ",
            )
        )
        if has_logout and not has_login:
            return "logout"
        if has_login and not has_logout:
            return "register_and_login"
        if has_logout and has_login:
            return None

        # Distinct portal concepts ordered from specific to general
        if any(p in padded for p in (" what is careerguard ", " about careerguard ", " how does careerguard ")):
            return "what_is_careerguard"

        if "feedback" in tokens or any(p in padded for p in (" yes accurate ", " inaccurate ")):
            return "submit_feedback"

        if "report" in tokens and "feedback" not in tokens and "dashboard" not in tokens:
            if "analysis" in tokens and not (
                tokens & {"submit", "pdf", "download", "suspicious", "review", "verified", "rejected", "reason"}
            ):
                if tokens & {"history", "previous", "past", "old", "list", "search", "filter"}:
                    return "view_history"
                return "view_details"
            return "reports_guide"

        if (
            any(p in padded for p in (" upload pdf ", " pdf upload ", " txt file "))
            or (
                "submit" in tokens
                and bool(tokens & {"job", "internship", "post"})
                and "report" not in tokens
                and "feedback" not in tokens
            )
        ):
            return "submit_posting"

        if (
            " red flag " in padded
            or ("red" in tokens and "flag" in tokens)
            or any(
                p in padded
                for p in (
                    " upfront fee ",
                    " sensitive document ",
                    " aadhaar ",
                    " whatsapp only ",
                    " free email domain ",
                )
            )
        ):
            return "red_flags"

        if (
            " risk level " in padded
            or ({"low", "medium", "high"} <= tokens and "risk" in tokens)
            or any(p in padded for p in (" uncalibrated ", " fake probability ", " fraud probability "))
        ):
            return "risk_levels"

        if (
            ("retry" in tokens and ("explanation" in tokens or "analysis" in tokens))
            or (
                ("fail" in tokens or "error" in tokens or "timeout" in tokens or "503" in tokens or "unavailable" in tokens)
                and ("analysis" in tokens or "explanation" in tokens or "model" in tokens)
            )
        ):
            return "failed_analysis"

        if "history" in tokens or (
            ("previous" in tokens or "past" in tokens or "old" in tokens) and "analysis" in tokens
        ):
            return "view_history"

        if ("detail" in tokens and "analysis" in tokens) or ("delete" in tokens and "analysis" in tokens):
            return "view_details"

        if "dashboard" in tokens or any(
            p in padded for p in (" sidebar ", " career guide ", " navigate the portal ", " pages in ")
        ):
            return "navigate_dashboard"

        if "analyze" in tokens and bool(tokens & {"post", "job", "internship"}):
            return "analyze_posting"

        if (
            any(p in padded for p in (" how do i check ", " how can i check ", " how to check "))
            and bool(tokens & {"post", "job", "internship"})
        ):
            return "analyze_posting"

        return None

    def _score_entry(
        self,
        normalized_query: str,
        query_tokens: set[str],
        indexed: tuple[FAQEntry, list[str], list[set[str]], list[tuple[str, float]], list[str]],
    ) -> float:
        entry, patterns, pattern_tokens, norm_keywords, norm_negatives = indexed
        if not query_tokens:
            return 0.0

        # Exact pattern/question hit
        if normalized_query in patterns:
            return 1.0

        # Token overlap F1 against the best-matching pattern
        best_token_f1 = 0.0
        for pat_toks in pattern_tokens:
            if not pat_toks:
                continue
            overlap = len(query_tokens & pat_toks)
            if overlap == 0:
                continue
            precision = overlap / len(query_tokens)
            recall = overlap / len(pat_toks)
            f1 = (2 * precision * recall) / (precision + recall)
            if f1 > best_token_f1:
                best_token_f1 = f1

        # Best sequence similarity ratio across canonical patterns
        best_seq = max(
            SequenceMatcher(None, normalized_query, pat).ratio() for pat in patterns
        )

        # Weighted keyword hit ratio
        padded_query = f" {normalized_query} "
        total_weight = sum(weight for _, weight in norm_keywords) or 1.0
        matched_weight = 0.0
        for kw, weight in norm_keywords:
            if " " in kw:
                if f" {kw} " in padded_query:
                    matched_weight += weight
            elif kw in query_tokens:
                matched_weight += weight
        keyword_ratio = min(1.0, matched_weight / max(2.2, total_weight * 0.45))

        penalty = 0.0
        for neg in norm_negatives:
            if " " in neg:
                if f" {neg} " in padded_query:
                    penalty += 0.35
            elif neg in query_tokens:
                penalty += 0.35

        raw_score = (0.50 * best_token_f1) + (0.25 * best_seq) + (0.25 * keyword_ratio) - penalty
        return max(0.0, min(1.0, raw_score))

    def evaluate_message(self, message: str) -> ChatbotQueryResponse:
        """Deterministically resolve a user message without consuming rate-limit quota."""
        normalized = self._normalize_text(message)
        if not normalized:
            return self._build_fallback_response(confidence=0.0)

        # 1. Pure greeting / courtesy / starter prompt
        if normalized in _GREETING_ONLY_PHRASES:
            return ChatbotQueryResponse(
                reply=_GREETING_MESSAGE,
                match_type=ChatbotMatchType.GREETING,
                matched=True,
                topic_id=None,
                confidence=1.0,
                suggested_routes=[],
                suggested_questions=list(_DEFAULT_SUGGESTED_QUESTIONS),
            )

        # 2. Out-of-scope safety and boundary guards
        out_of_scope = self._detect_out_of_scope(normalized)
        if out_of_scope is not None:
            return out_of_scope

        # 3. Explicit portal-action intent matching
        explicit_topic_id = self._match_explicit_intent(normalized)
        if explicit_topic_id is not None:
            return self._build_faq_response(_FAQ_BY_ID[explicit_topic_id], confidence=0.95)

        # 4. Fuzzy similarity matching with confidence & ambiguity guards
        query_tokens = self._meaningful_tokens(normalized)
        if len(query_tokens) == 0:
            return self._build_fallback_response(confidence=0.0)

        scored: list[tuple[float, FAQEntry]] = []
        for indexed in self._indexed_entries:
            score = self._score_entry(normalized, query_tokens, indexed)
            scored.append((score, indexed[0]))

        scored.sort(key=lambda item: item[0], reverse=True)
        best_score, best_entry = scored[0]
        second_score = scored[1][0] if len(scored) > 1 else 0.0

        if best_score < CONFIDENCE_THRESHOLD:
            return self._build_fallback_response(confidence=best_score)

        if best_score < HIGH_CONFIDENCE_OVERRIDE and (best_score - second_score) < AMBIGUITY_MARGIN:
            return self._build_fallback_response(confidence=best_score)

        return self._build_faq_response(best_entry, confidence=best_score)

    def answer_query(
        self,
        user_id: UUID,
        message: str,
        now: datetime | None = None,
    ) -> ChatbotQueryResponse:
        """Enforce rate limiting for an authenticated user and answer their query."""
        self.check_and_record_rate_limit(user_id=user_id, now=now)
        return self.evaluate_message(message)
