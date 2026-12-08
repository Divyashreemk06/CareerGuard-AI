import ipaddress
import re
from urllib.parse import urlsplit

from app.schemas.analysis import AnalysisCreateRequest, RedFlagSchema
from app.schemas.common import MlLabel, RedFlagCode, RiskLevel, Severity

_FREE_EMAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "yahoo.com",
        "outlook.com",
        "hotmail.com",
        "rediffmail.com",
        "icloud.com",
        "proton.me",
        "protonmail.com",
    }
)

_SUSPICIOUS_SHORTENER_HOSTS = frozenset(
    {
        "bit.ly",
        "tinyurl.com",
        "cutt.ly",
        "is.gd",
        "rb.gy",
        "shorturl.at",
        "t.co",
        "ow.ly",
    }
)

_GENERIC_COMPANY_NAMES = frozenset(
    {
        "na",
        "n/a",
        "none",
        "null",
        "unknown",
        "confidential",
        "undisclosed",
        "private",
        "not disclosed",
        "hiring",
        "self",
    }
)

_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"')]+", re.IGNORECASE)
_EMAIL_IN_TEXT_RE = re.compile(r"\b[a-z0-9._%+-]+@([a-z0-9.-]+\.[a-z]{2,})\b", re.IGNORECASE)
_NEGATION_PREFIX_RE = re.compile(
    r"(?:\b(?:no|not|never|without|zero|avoid|neither|nor|don't|do\s+not|does\s+not|did\s+not|won't|will\s+not|cannot|can't)\b"
    r"(?:[\s,/&-]+[\w'/-]+){0,7}[\s,/&-]+)$",
    re.IGNORECASE,
)
_CLAUSE_SPLIT_RE = re.compile(r"[.!?;:\n—]+")
_COMMA_ACTION_LEAD_RE = re.compile(
    r"^(?:pay|deposit|transfer|send|submit|upload|share|provide|attach|instant|direct|guaranteed)\b",
    re.IGNORECASE,
)
_COMMA_CLAUSE_RESET_WORDS = frozenset(
    {
        "pay",
        "deposit",
        "transfer",
        "send",
        "submit",
        "upload",
        "share",
        "provide",
        "attach",
        "must",
        "applicants",
        "candidates",
        "please",
    }
)


def _search_unnegated(pattern: str, text: str) -> re.Match[str] | None:
    """Return the first regex match in text that is not negated within the same clause."""
    for match in re.finditer(pattern, text):
        window = text[max(0, match.start() - 80) : match.start()]
        clause = _CLAUSE_SPLIT_RE.split(window)[-1]
        if "," in clause:
            if _COMMA_ACTION_LEAD_RE.match(match.group(0)):
                clause = clause.rsplit(",", 1)[-1]
            else:
                after_comma = clause.rsplit(",", 1)[-1].strip()
                first_word = after_comma.split(" ", 1)[0] if after_comma else ""
                if first_word in _COMMA_CLAUSE_RESET_WORDS:
                    clause = clause.rsplit(",", 1)[-1]
        if not _NEGATION_PREFIX_RE.search(clause):
            return match
    return None


def _inspect_url(raw_url: str) -> str | None:
    """Return a reason string if a URL uses a shortener, punycode, or raw IP host."""
    try:
        parsed = urlsplit(raw_url.strip())
    except ValueError:
        return "URL format could not be parsed cleanly."

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return None

    if hostname in _SUSPICIOUS_SHORTENER_HOSTS:
        return "URL uses a known link-shortening service."
    if hostname.startswith("xn--") or ".xn--" in hostname:
        return "URL contains an internationalized punycode domain."

    try:
        ipaddress.ip_address(hostname)
        return "URL uses an IP address instead of a domain name."
    except ValueError:
        return None


class RulesService:
    """Detect possible warning signs in job and internship postings using deterministic rules."""

    def evaluate(self, payload: AnalysisCreateRequest) -> list[RedFlagSchema]:
        flags: list[RedFlagSchema] = []
        description = (payload.description or "").strip()
        raw_parts = [
            payload.job_title,
            payload.company_name,
            payload.location,
            payload.salary_text,
            payload.contact_email,
            payload.contact_phone,
            str(payload.posting_url) if payload.posting_url else None,
            description,
        ]
        text = re.sub(
            r"\s+",
            " ",
            " ".join(str(value).strip() for value in raw_parts if value and str(value).strip()),
        ).lower()

        def add_flag(
            code: RedFlagCode,
            severity: Severity,
            message: str,
            evidence: str | None = None,
        ) -> None:
            if any(flag.code == code for flag in flags):
                return
            clean_evidence = evidence.strip()[:300] if evidence and evidence.strip() else None
            flags.append(
                RedFlagSchema(
                    code=code,
                    severity=severity,
                    message=message,
                    evidence=clean_evidence,
                )
            )

        # 1. Requests for upfront payments.
        fee_pattern = (
            r"\b(?:registration\s+(?:fee|fees|charge|charges|amount)|"
            r"processing\s+(?:fee|fees|charge|charges)|"
            r"security\s+deposit|refundable\s+(?:deposit|fee|fees)|caution\s+deposit|"
            r"training\s+(?:fee|fees|charge|charges|cost)|course\s+(?:fee|fees|charge|charges)|"
            r"placement\s+(?:fee|fees|charge|charges)|application\s+(?:fee|fees)|"
            r"kit\s+(?:fee|fees)|joining\s+(?:fee|fees|charge|charges)|"
            r"onboarding\s+(?:fee|fees|charge|charges)|verification\s+(?:fee|fees|charge|charges)|"
            r"document(?:ation)?\s+(?:fee|fees|charge|charges)|"
            r"pay\s+to\s+apply|payment\s+required|upfront\s+payment|"
            r"(?:pay|deposit|transfer|send)\s+(?:a\s+|an\s+|the\s+)?(?:(?:refundable|non[- ]refundable)\s+)?"
            r"(?:(?:₹|(?:rs\.?|inr|\$))\s*\d[\d,]*(?:\.\d+)?|fee\b)|"
            r"(?:pay|transfer|send)\b.{0,25}\b(?:upi|gpay|google\s+pay|phonepe|paytm)\b)"
        )
        fee_match = _search_unnegated(fee_pattern, text)
        if fee_match:
            add_flag(
                RedFlagCode.UPFRONT_FEE_REQUESTED,
                Severity.HIGH,
                "The posting appears to request an upfront payment.",
                fee_match.group(0),
            )

        # 2. Requests for sensitive documents or financial details.
        document_pattern = (
            r"\b(?:aadhaar|aadhar|otp|one[- ]time\s+password|"
            r"pan\s+(?:card|number|no\.?|details|copy|id)|"
            r"passport\b(?!\s*[- ]?\s*size\b)|"
            r"bank\s+(?:account\s+)?(?:details|credentials|number|no\.?|info|information)|"
            r"bank\s+account|ifsc(?:\s+code)?|upi\s*(?:id|pin)|atm\s*pin|cvv|"
            r"debit\s+card|credit\s+card|net\s+banking|"
            r"(?:aadhaar|aadhar|otp|kyc|submit|upload|share|send|provide|attach)\b.{0,30}\bpan\b(?![-\s]*india\b)|"
            r"pan\b(?![-\s]*india\b).{0,20}(?:and|&|,)\s*(?:aadhaar|aadhar|otp|bank))\b"
        )
        document_match = _search_unnegated(document_pattern, text)
        if document_match:
            add_flag(
                RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED,
                Severity.HIGH,
                "The posting mentions sensitive personal or financial information.",
                document_match.group(0),
            )

        # 3. Job offers without a proper interview or guaranteed placement promises.
        instant_offer_pattern = (
            r"\b(?:no\s+interview\s+required|without\s+(?:any\s+)?interview|"
            r"direct\s+selection|instant\s+(?:job\s+)?offer|spot\s+offer|"
            r"selected\s+without\s+interview|"
            r"(?:100%|guaranteed|assured)\s+(?:job|placement)(?:\s+guarantee)?|"
            r"job\s+guarantee)\b"
        )
        instant_match = _search_unnegated(instant_offer_pattern, text)
        if instant_match:
            add_flag(
                RedFlagCode.INSTANT_OFFER_NO_INTERVIEW,
                Severity.HIGH,
                "The posting appears to promise selection without an interview.",
                instant_match.group(0),
            )

        # 4. Guaranteed or unrealistic income claims.
        income_patterns = (
            r"\b(?:guaranteed|assured)\s+(?:income|salary|earnings|pay|payouts?)\b",
            r"\b(?:earn\s+guaranteed|fixed\s+income\s+without\s+work|easy\s+money|quick\s+money|"
            r"daily\s+payouts?|weekly\s+payouts?)\b",
            r"(?:₹|\b(?:rs\.?|inr)\b)\s*(?:[2-9],?\d{3}|\d{2,},?\d{3})(?:\.\d+)?\s*"
            r"(?:/\s*day|per\s+day|a\s+day|daily)\b",
            r"\b(?:earn|make)\b.{0,35}(?:₹|\b(?:rs\.?|inr|\$)\b)\s*\d[\d,]*.{0,35}"
            r"\b(?:daily|per\s+day|a\s+day)\b.{0,60}"
            r"\b(?:typing|copy[- ]?paste|data\s+entry|form\s+filling|mobile|hours?|"
            r"(?:simple|easy|micro|online)\s+tasks?)\b",
        )
        income_match = next(
            (match for pattern in income_patterns if (match := _search_unnegated(pattern, text))),
            None,
        )
        if income_match:
            add_flag(
                RedFlagCode.GUARANTEED_INCOME_CLAIM,
                Severity.MEDIUM,
                "The posting makes a guaranteed or unrealistic income claim.",
                income_match.group(0),
            )

        # 5. Personal/free email providers used as recruiter contacts.
        contact_email = (payload.contact_email or "").strip()
        if "@" in contact_email:
            email_domain = contact_email.rsplit("@", 1)[-1].strip().lower()
            if email_domain in _FREE_EMAIL_DOMAINS:
                add_flag(
                    RedFlagCode.FREE_EMAIL_DOMAIN,
                    Severity.MEDIUM,
                    "The recruiter contact uses a free email provider.",
                    email_domain,
                )
        else:
            for match in _EMAIL_IN_TEXT_RE.finditer(text):
                domain = match.group(1).lower()
                if domain in _FREE_EMAIL_DOMAINS:
                    add_flag(
                        RedFlagCode.FREE_EMAIL_DOMAIN,
                        Severity.MEDIUM,
                        "The recruiter contact uses a free email provider.",
                        domain,
                    )
                    break

        # 6. Messaging-app-based recruitment / contact instructions (evaluated in hiring context).
        messaging_patterns = (
            r"\b(?:contact|message|dm|chat|apply|reach(?:\s+us)?|connect|join|interview|onboarding)\b"
            r"(?:\s+(?:us|me|our|the|hr|recruiter|team|via|on|through|at|to))?"
            r".{0,35}\b(?:whatsapp|telegram)\b(?!\s+(?:api|bot|bots|sdk|webhook|webhooks|integration|integrations)\b)",
            r"\b(?:whatsapp|telegram)\b(?!\s+(?:api|bot|bots|sdk|webhook|webhooks|integration|integrations)\b)"
            r".{0,40}\b(?:contact|message|apply|only|exclusively|hr|recruiter|interview|onboarding)\b",
            r"\bonly\s+(?:via|on|through)\s+(?:whatsapp|telegram)\b",
        )
        messaging_match = next(
            (match for pattern in messaging_patterns if (match := _search_unnegated(pattern, text))),
            None,
        )
        if messaging_match:
            add_flag(
                RedFlagCode.MESSAGING_APP_CONTACT_ONLY,
                Severity.MEDIUM,
                "The posting appears to direct applicants to communicate through a messaging app.",
                messaging_match.group(0),
            )

        # 7. Missing or generic company information.
        company_clean = (payload.company_name or "").strip().lower()
        no_company_presence_match = re.search(
            r"\b(?:no\s+(?:company\s+)?website(?:\s+(?:or|and)\s+(?:official\s+)?email)?|"
            r"no\s+official\s+(?:company\s+)?email(?:\s+(?:or|and)\s+(?:company\s+)?website)?|"
            r"website\s+(?:is\s+)?not\s+available)\b",
            text,
        )
        if not company_clean or company_clean in _GENERIC_COMPANY_NAMES:
            add_flag(
                RedFlagCode.MISSING_COMPANY_INFO,
                Severity.MEDIUM,
                "The posting does not provide a verifiable company name.",
                "Company name was not provided."
                if not company_clean
                else f"Generic company name: {payload.company_name.strip()}",
            )
        elif no_company_presence_match:
            add_flag(
                RedFlagCode.MISSING_COMPANY_INFO,
                Severity.MEDIUM,
                "The posting states that company website or official email information is unavailable.",
                no_company_presence_match.group(0),
            )

        # 8. Suspicious URL characteristics in posting_url or description.
        urls_to_check: list[str] = []
        if payload.posting_url:
            urls_to_check.append(str(payload.posting_url))
        urls_to_check.extend(_URL_IN_TEXT_RE.findall(description))

        for candidate_url in urls_to_check:
            suspicious_reason = _inspect_url(candidate_url)
            if suspicious_reason:
                add_flag(
                    RedFlagCode.SUSPICIOUS_URL,
                    Severity.MEDIUM,
                    "The posting URL has a characteristic that deserves verification.",
                    suspicious_reason,
                )
                break

        # 9. Pressure to act immediately.
        urgency_pattern = (
            r"\b(?:apply immediately|limited time offer|limited seats|limited slots|"
            r"slots filling fast|apply within \d+ hours|urgent hiring|last chance|"
            r"immediate payment|act now|immediate joining|start today|join today|join immediately)\b"
        )
        urgency_match = re.search(urgency_pattern, text)
        if urgency_match:
            add_flag(
                RedFlagCode.URGENCY_PRESSURE,
                Severity.LOW,
                "The posting uses language that pressures applicants to act quickly.",
                urgency_match.group(0),
            )

        # 10. Very short or vague descriptions.
        word_count = len(description.split())
        if word_count < 40:
            add_flag(
                RedFlagCode.VAGUE_DESCRIPTION,
                Severity.LOW,
                "The job description contains very little information.",
                f"Description contains approximately {word_count} words.",
            )

        return flags


def compute_risk_level(
    fake_probability: float,
    red_flags: list[RedFlagSchema],
    medium_threshold: float,
    high_threshold: float,
    ml_label: MlLabel | None = None,
) -> RiskLevel:
    """Combine the ML score and rule-engine findings into a risk level (PROJECT_SPEC.md §7)."""
    if fake_probability >= high_threshold:
        base_level = RiskLevel.HIGH
    elif fake_probability >= medium_threshold:
        # Uncalibrated LinearSVC margins in [-0.405, 0) map to [0.40, 0.50) even though
        # the classifier predicted 'legitimate'. Without any rule corroboration, treat that
        # weak sub-0.50 uncertainty as LOW rather than flagging clean postings as MEDIUM.
        is_legitimate_sub_boundary = fake_probability < 0.5 and (
            ml_label is None or ml_label == MlLabel.LEGITIMATE
        )
        base_level = (
            RiskLevel.LOW
            if (is_legitimate_sub_boundary and not red_flags)
            else RiskLevel.MEDIUM
        )
    else:
        base_level = RiskLevel.LOW

    high_flag_count = sum(1 for flag in red_flags if flag.severity == Severity.HIGH)
    medium_flag_count = sum(1 for flag in red_flags if flag.severity == Severity.MEDIUM)
    low_flag_count = sum(1 for flag in red_flags if flag.severity == Severity.LOW)
    has_strong_medium_signal = any(
        flag.code in (RedFlagCode.GUARANTEED_INCOME_CLAIM, RedFlagCode.MESSAGING_APP_CONTACT_ONLY)
        for flag in red_flags
    )

    if high_flag_count >= 2:
        return RiskLevel.HIGH
    if high_flag_count >= 1 and medium_flag_count >= 1:
        return RiskLevel.HIGH
    if medium_flag_count >= 4 or (base_level == RiskLevel.MEDIUM and medium_flag_count >= 3):
        return RiskLevel.HIGH
    if (
        high_flag_count >= 1
        or medium_flag_count >= 2
        or (has_strong_medium_signal and (low_flag_count >= 1 or fake_probability >= 0.25))
    ) and base_level == RiskLevel.LOW:
        return RiskLevel.MEDIUM
    return base_level
