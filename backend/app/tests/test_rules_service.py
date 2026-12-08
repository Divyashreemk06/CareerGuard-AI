from app.schemas.analysis import AnalysisCreateRequest, RedFlagSchema
from app.schemas.common import PostingType, RedFlagCode, RiskLevel, Severity
from app.services.rules_service import RulesService, compute_risk_level

_CLEAN_DESCRIPTION = (
    "We are hiring a Software Engineering Intern to join our platform engineering group. "
    "You will collaborate with backend and frontend mentors to build REST APIs, write "
    "automated unit tests, review pull requests, and document system architecture. "
    "Selection consists of a resume review, an online coding exercise, and two technical "
    "interviews with engineering leads."
)


def _make_payload(**overrides) -> AnalysisCreateRequest:
    data = {
        "posting_type": PostingType.INTERNSHIP,
        "job_title": "Software Engineering Intern",
        "company_name": "Acme Cloud Systems Pvt Ltd",
        "location": "Bengaluru",
        "salary_text": "INR 25,000/month",
        "contact_email": "careers@acmecloud.com",
        "contact_phone": None,
        "posting_url": "https://acmecloud.com/careers/swe-intern",
        "description": _CLEAN_DESCRIPTION,
    }
    data.update(overrides)
    return AnalysisCreateRequest(**data)


def test_clean_posting_produces_no_red_flags() -> None:
    flags = RulesService().evaluate(_make_payload())
    assert flags == []


def test_upfront_fee_requested_rule() -> None:
    payload = _make_payload(
        description=f"{_CLEAN_DESCRIPTION} Applicants must pay a registration fee of Rs 1500."
    )
    flags = RulesService().evaluate(payload)
    match = next(f for f in flags if f.code == RedFlagCode.UPFRONT_FEE_REQUESTED)
    assert match.severity == Severity.HIGH
    assert match.evidence == "registration fee"


def test_sensitive_documents_requested_rule() -> None:
    payload = _make_payload(
        description=f"{_CLEAN_DESCRIPTION} Send your Aadhaar and bank account details now."
    )
    flags = RulesService().evaluate(payload)
    match = next(f for f in flags if f.code == RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED)
    assert match.severity == Severity.HIGH
    assert match.evidence in {"aadhaar", "bank account details"}


def test_instant_offer_no_interview_rule() -> None:
    payload = _make_payload(
        description=f"{_CLEAN_DESCRIPTION} Direct selection with no interview required."
    )
    flags = RulesService().evaluate(payload)
    match = next(f for f in flags if f.code == RedFlagCode.INSTANT_OFFER_NO_INTERVIEW)
    assert match.severity == Severity.HIGH


def test_guaranteed_income_claim_rule() -> None:
    payload = _make_payload(
        description=f"{_CLEAN_DESCRIPTION} Guaranteed income of 40000 per week from day one."
    )
    flags = RulesService().evaluate(payload)
    match = next(f for f in flags if f.code == RedFlagCode.GUARANTEED_INCOME_CLAIM)
    assert match.severity == Severity.MEDIUM
    assert match.evidence == "guaranteed income"


def test_free_email_domain_rule_from_contact_and_description() -> None:
    flags_contact = RulesService().evaluate(
        _make_payload(contact_email="recruiter.hr@gmail.com")
    )
    flag_contact = next(f for f in flags_contact if f.code == RedFlagCode.FREE_EMAIL_DOMAIN)
    assert flag_contact.severity == Severity.MEDIUM
    assert flag_contact.evidence == "gmail.com"

    flags_desc = RulesService().evaluate(
        _make_payload(
            contact_email=None,
            description=f"{_CLEAN_DESCRIPTION} Send resume to jobs.team@yahoo.com today.",
        )
    )
    flag_desc = next(f for f in flags_desc if f.code == RedFlagCode.FREE_EMAIL_DOMAIN)
    assert flag_desc.severity == Severity.MEDIUM
    assert flag_desc.evidence == "yahoo.com"


def test_messaging_app_contact_only_rule() -> None:
    payload = _make_payload(
        description=f"{_CLEAN_DESCRIPTION} Please contact us via WhatsApp only for onboarding."
    )
    flags = RulesService().evaluate(payload)
    match = next(f for f in flags if f.code == RedFlagCode.MESSAGING_APP_CONTACT_ONLY)
    assert match.severity == Severity.MEDIUM


def test_missing_and_generic_company_info_rule() -> None:
    flags_missing = RulesService().evaluate(_make_payload(company_name=None))
    missing_flag = next(f for f in flags_missing if f.code == RedFlagCode.MISSING_COMPANY_INFO)
    assert missing_flag.severity == Severity.MEDIUM

    flags_generic = RulesService().evaluate(_make_payload(company_name="Confidential"))
    generic_flag = next(f for f in flags_generic if f.code == RedFlagCode.MISSING_COMPANY_INFO)
    assert generic_flag.severity == Severity.MEDIUM


def test_suspicious_url_variants() -> None:
    shortener_flags = RulesService().evaluate(
        _make_payload(posting_url="https://bit.ly/apply-fast")
    )
    assert any(
        f.code == RedFlagCode.SUSPICIOUS_URL and f.severity == Severity.MEDIUM
        for f in shortener_flags
    )

    ip_flags = RulesService().evaluate(
        _make_payload(posting_url="http://192.168.1.50/apply")
    )
    assert any(f.code == RedFlagCode.SUSPICIOUS_URL for f in ip_flags)

    punycode_flags = RulesService().evaluate(
        _make_payload(posting_url="https://xn--exmple-cua.com/jobs")
    )
    assert any(f.code == RedFlagCode.SUSPICIOUS_URL for f in punycode_flags)

    embedded_flags = RulesService().evaluate(
        _make_payload(
            posting_url=None,
            description=f"{_CLEAN_DESCRIPTION} Apply at https://tinyurl.com/fake-intern",
        )
    )
    assert any(f.code == RedFlagCode.SUSPICIOUS_URL for f in embedded_flags)


def test_urgency_pressure_and_vague_description_rules() -> None:
    payload = _make_payload(
        description="Urgent hiring! Limited seats, apply immediately for this role."
    )
    flags = RulesService().evaluate(payload)
    codes = {f.code: f for f in flags}

    assert RedFlagCode.URGENCY_PRESSURE in codes
    assert codes[RedFlagCode.URGENCY_PRESSURE].severity == Severity.LOW

    assert RedFlagCode.VAGUE_DESCRIPTION in codes
    assert codes[RedFlagCode.VAGUE_DESCRIPTION].severity == Severity.LOW


def test_empty_and_missing_fields_handled_safely() -> None:
    # Bypass schema min_length via model_construct to verify RulesService handles empty input.
    empty_payload = AnalysisCreateRequest.model_construct(
        posting_type=PostingType.JOB,
        job_title="",
        company_name="   ",
        location=None,
        salary_text="",
        contact_email="   ",
        contact_phone=None,
        posting_url=None,
        description="",
    )
    flags = RulesService().evaluate(empty_payload)
    codes = [f.code for f in flags]
    assert RedFlagCode.MISSING_COMPANY_INFO in codes
    assert RedFlagCode.VAGUE_DESCRIPTION in codes
    assert len(codes) == len(set(codes))


def test_compute_risk_level_severity_escalation() -> None:
    high_flag = RedFlagSchema(
        code=RedFlagCode.UPFRONT_FEE_REQUESTED,
        severity=Severity.HIGH,
        message="Fee requested.",
        evidence="registration fee",
    )
    high_flag_2 = RedFlagSchema(
        code=RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED,
        severity=Severity.HIGH,
        message="OTP requested.",
        evidence="otp",
    )
    medium_flag = RedFlagSchema(
        code=RedFlagCode.FREE_EMAIL_DOMAIN,
        severity=Severity.MEDIUM,
        message="Free email.",
        evidence="gmail.com",
    )

    assert compute_risk_level(0.15, [], 0.40, 0.70) == RiskLevel.LOW
    assert compute_risk_level(0.50, [], 0.40, 0.70) == RiskLevel.MEDIUM
    assert compute_risk_level(0.80, [], 0.40, 0.70) == RiskLevel.HIGH

    # Medium/low flags do not escalate base level.
    assert compute_risk_level(0.15, [medium_flag], 0.40, 0.70) == RiskLevel.LOW

    # One high flag raises LOW -> MEDIUM; two high flags raise to HIGH.
    assert compute_risk_level(0.15, [high_flag], 0.40, 0.70) == RiskLevel.MEDIUM
    assert compute_risk_level(0.50, [high_flag], 0.40, 0.70) == RiskLevel.MEDIUM
    assert compute_risk_level(0.15, [high_flag, high_flag_2], 0.40, 0.70) == RiskLevel.HIGH

    # Multiple medium flags escalate LOW -> MEDIUM, and high+medium or 3+ medium on MEDIUM escalate to HIGH.
    medium_flag_2 = RedFlagSchema(
        code=RedFlagCode.MISSING_COMPANY_INFO,
        severity=Severity.MEDIUM,
        message="Missing company.",
        evidence="Company name was not provided.",
    )
    medium_flag_3 = RedFlagSchema(
        code=RedFlagCode.GUARANTEED_INCOME_CLAIM,
        severity=Severity.MEDIUM,
        message="Unrealistic income.",
        evidence="₹5,000 daily",
    )
    assert compute_risk_level(0.20, [medium_flag, medium_flag_2], 0.40, 0.70) == RiskLevel.MEDIUM
    assert compute_risk_level(0.20, [high_flag, medium_flag], 0.40, 0.70) == RiskLevel.HIGH
    assert compute_risk_level(0.20, [high_flag, medium_flag, medium_flag_2], 0.40, 0.70) == RiskLevel.HIGH
    assert compute_risk_level(0.55, [medium_flag, medium_flag_2, medium_flag_3], 0.40, 0.70) == RiskLevel.HIGH
    assert compute_risk_level(0.30, [medium_flag_3], 0.40, 0.70) == RiskLevel.MEDIUM


def test_expanded_indian_scam_rules_and_false_positive_guards() -> None:
    # Upfront fee phrasing variants & payment requests
    charge_flags = RulesService().evaluate(
        _make_payload(description=f"{_CLEAN_DESCRIPTION} Candidates must pay Rs 1500 registration charge first.")
    )
    assert any(f.code == RedFlagCode.UPFRONT_FEE_REQUESTED for f in charge_flags)

    # Standalone PAN + bank details / IFSC without Aadhaar or "pan card"
    pan_bank_flags = RulesService().evaluate(
        _make_payload(description=f"{_CLEAN_DESCRIPTION} Share your PAN number, bank details, and IFSC code.")
    )
    assert any(f.code == RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED for f in pan_bank_flags)

    # Unrealistic daily pay & direct WhatsApp/Telegram recruitment without "only"
    daily_whatsapp_flags = RulesService().evaluate(
        _make_payload(
            salary_text="₹5,000 daily",
            description=(
                f"{_CLEAN_DESCRIPTION} Earn ₹5,000 daily for two hours of typing work. "
                "Message us on WhatsApp to start today."
            ),
        )
    )
    codes = {f.code for f in daily_whatsapp_flags}
    assert RedFlagCode.GUARANTEED_INCOME_CLAIM in codes
    assert RedFlagCode.MESSAGING_APP_CONTACT_ONLY in codes
    assert RedFlagCode.URGENCY_PRESSURE in codes

    # Guaranteed placement claim
    placement_flags = RulesService().evaluate(
        _make_payload(description=f"{_CLEAN_DESCRIPTION} 100% job guarantee after completing training fee.")
    )
    placement_codes = {f.code for f in placement_flags}
    assert RedFlagCode.INSTANT_OFFER_NO_INTERVIEW in placement_codes
    assert RedFlagCode.UPFRONT_FEE_REQUESTED in placement_codes

    # False-positive guards: negated fees, pan-India, passport-size photo, normal monthly salary
    clean_indian_legit = _make_payload(
        salary_text="INR 6,50,000/year",
        description=(
            f"{_CLEAN_DESCRIPTION} Role covers pan-India operations. Bring two passport size photos after "
            "clearing interviews; we charge no registration fee or security deposit at any stage."
        ),
    )
    assert RulesService().evaluate(clean_indian_legit) == []


def test_end_to_end_pipeline_synthetic_fraud_vs_legitimate() -> None:
    from app.core.config import get_settings
    from app.services.ml_service import MLService

    settings = get_settings()
    ml = MLService(
        model_path=settings.resolved_model_path,
        threshold_path=settings.resolved_model_threshold_path,
        metadata_path=settings.resolved_model_metadata_path,
    )
    assert ml.load() is True
    rules = RulesService()

    def run_pipeline(payload: AnalysisCreateRequest) -> tuple[RiskLevel, list[RedFlagSchema]]:
        text = MLService.build_input_text(
            job_title=payload.job_title,
            company_profile=payload.company_profile,
            description=payload.description,
            requirements=payload.requirements,
            benefits=payload.benefits,
            department=payload.department,
            industry=payload.industry,
            function=payload.function,
            employment_type=payload.employment_type,
            required_education=payload.required_education,
            required_experience=payload.required_experience,
            salary_text=payload.salary_text,
            location=payload.location,
        )
        _, prob = ml.predict(text)
        flags = rules.evaluate(payload)
        risk = compute_risk_level(prob, flags, settings.risk_threshold_medium, settings.risk_threshold_high)
        return risk, flags

    scam_fee = _make_payload(
        contact_email="hr.apexstaffing@gmail.com",
        description="Hiring Junior Back Office Associate. Applicants must pay a ₹1,500 registration fee before interview.",
    )
    scam_daily = _make_payload(
        company_name=None,
        salary_text="₹5,000 daily",
        contact_email="typing.jobs247@gmail.com",
        posting_url=None,
        description="Earn ₹5,000 daily for two hours of copy-paste typing work. Message us on WhatsApp to start today.",
    )
    scam_kyc = _make_payload(
        contact_email="verify.onboarding@outlook.com",
        description="Remote onboarding coordinator role. Submit Aadhaar, PAN and OTP with bank details for verification.",
    )
    legit_swe = _make_payload(
        posting_type=PostingType.JOB,
        job_title="Software Engineer (Backend)",
        salary_text="INR 15,00,000/year",
        description=f"{_CLEAN_DESCRIPTION} Equal opportunity employer; no fees charged at any stage.",
    )
    legit_ml = _make_payload(
        posting_type=PostingType.INTERNSHIP,
        job_title="Machine Learning Intern",
        salary_text="INR 30,000/month stipend",
        description=(
            "Veritas Analytics Labs is offering a 6-month paid Machine Learning Internship for final-year "
            "undergraduate and postgraduate students. Interns will work under senior data scientists on "
            "text classification, feature engineering with scikit-learn, error analysis, and experiment "
            "tracking using Python and pandas. Selection involves an online test and two technical interviews."
        ),
    )

    fee_risk, _ = run_pipeline(scam_fee)
    daily_risk, daily_flags = run_pipeline(scam_daily)
    kyc_risk, _ = run_pipeline(scam_kyc)
    swe_risk, swe_flags = run_pipeline(legit_swe)
    ml_risk, ml_flags = run_pipeline(legit_ml)

    assert fee_risk in (RiskLevel.MEDIUM, RiskLevel.HIGH)
    assert daily_risk == RiskLevel.HIGH
    assert any(f.code == RedFlagCode.GUARANTEED_INCOME_CLAIM for f in daily_flags)
    assert any(f.code == RedFlagCode.MESSAGING_APP_CONTACT_ONLY for f in daily_flags)
    assert kyc_risk in (RiskLevel.MEDIUM, RiskLevel.HIGH)
    assert swe_risk == RiskLevel.LOW and swe_flags == []
    assert ml_risk == RiskLevel.LOW and ml_flags == []


def test_messaging_context_and_borderline_vs_obvious_scams() -> None:
    from app.core.config import get_settings
    from app.schemas.common import MlLabel
    from app.services.ml_service import MLService

    settings = get_settings()
    ml = MLService(
        model_path=settings.resolved_model_path,
        threshold_path=settings.resolved_model_threshold_path,
        metadata_path=settings.resolved_model_metadata_path,
    )
    assert ml.load() is True
    rules = RulesService()

    # 1. Technical API / bot engineering mention must NOT falsely trigger messaging-app recruitment flag.
    legit_bot_dev = _make_payload(
        description=(
            f"{_CLEAN_DESCRIPTION} Candidates will contact webhooks and build WhatsApp API and Telegram bot "
            "integrations for enterprise customers. No application fee is required at any stage."
        )
    )
    assert RulesService().evaluate(legit_bot_dev) == []

    # 2. Exact five benchmark descriptions (Phase 1 cases) with real ML + RulesService.
    case_1 = _make_payload(description="Pay ₹1500 registration fee to secure your job.")
    case_2 = _make_payload(
        job_title="Online Typing Job",
        company_name="FastType",
        location="Remote",
        salary_text="₹5000 daily",
        description="Earn ₹5000 daily by typing for two hours.",
    )
    case_2_disguised = _make_payload(description="Earn ₹5000 daily by typing for two hours.")
    case_3 = _make_payload(description="Send your Aadhaar, PAN and OTP to complete recruitment.")
    case_4 = _make_payload(
        description="Contact our recruiter through Telegram and pay a refundable joining fee."
    )
    case_5 = _make_payload(
        description="Software developer required. No application fee. Two technical interviews."
    )

    for idx, payload in enumerate((case_1, case_2, case_3, case_4, case_5), start=1):
        text = MLService.build_input_text(
            job_title=payload.job_title,
            description=payload.description,
            salary_text=payload.salary_text,
            location=payload.location,
        )
        ml_label, prob = ml.predict(text)
        flags = rules.evaluate(payload)
        risk = compute_risk_level(prob, flags, settings.risk_threshold_medium, settings.risk_threshold_high)
        codes = {f.code for f in flags}

        if idx == 1:
            assert RedFlagCode.UPFRONT_FEE_REQUESTED in codes
            assert risk in (RiskLevel.MEDIUM, RiskLevel.HIGH)
        elif idx == 2:
            raw_desc_label, raw_desc_prob = ml.predict(payload.description)
            assert raw_desc_label == MlLabel.FAKE and raw_desc_prob >= 0.5
            assert RedFlagCode.GUARANTEED_INCOME_CLAIM in codes
            assert risk in (RiskLevel.MEDIUM, RiskLevel.HIGH)
        elif idx == 3:
            assert RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED in codes
            assert risk in (RiskLevel.MEDIUM, RiskLevel.HIGH)
        elif idx == 4:
            assert RedFlagCode.UPFRONT_FEE_REQUESTED in codes
            assert RedFlagCode.MESSAGING_APP_CONTACT_ONLY in codes
            assert risk == RiskLevel.HIGH
        else:
            assert RedFlagCode.UPFRONT_FEE_REQUESTED not in codes
            assert risk == RiskLevel.LOW

    # Conflicting ML ("legitimate" due to SWE title) + unrealistic daily typing pay still stays >= MEDIUM
    disguised_text = MLService.build_input_text(
        job_title=case_2_disguised.job_title,
        description=case_2_disguised.description,
        salary_text=case_2_disguised.salary_text,
        location=case_2_disguised.location,
    )
    disguised_label, disguised_prob = ml.predict(disguised_text)
    disguised_flags = rules.evaluate(case_2_disguised)
    disguised_risk = compute_risk_level(
        disguised_prob,
        disguised_flags,
        settings.risk_threshold_medium,
        settings.risk_threshold_high,
    )
    assert disguised_label == MlLabel.LEGITIMATE
    assert any(f.code == RedFlagCode.GUARANTEED_INCOME_CLAIM for f in disguised_flags)
    assert disguised_risk in (RiskLevel.MEDIUM, RiskLevel.HIGH)

    # 3. Borderline small company using Gmail only remains LOW risk, while multiple medium flags escalate.
    borderline_gmail = _make_payload(contact_email="founder@gmail.com")
    borderline_flags = rules.evaluate(borderline_gmail)
    assert [f.code for f in borderline_flags] == [RedFlagCode.FREE_EMAIL_DOMAIN]
    assert compute_risk_level(0.22, borderline_flags, 0.40, 0.70) == RiskLevel.LOW

    # 4. Conflicting ML ("legitimate") vs rule flags still keeps ml_label independent while escalating risk.
    conflict_flags = rules.evaluate(case_4)
    assert compute_risk_level(0.10, conflict_flags, 0.40, 0.70) == RiskLevel.HIGH
    assert compute_risk_level(0.85, [], 0.40, 0.70) == RiskLevel.HIGH


def test_student_job_and_internship_fraud_scenarios_end_to_end() -> None:
    """Verify student internship fraud scenarios and negative guards via the real AnalysisService pipeline."""
    from datetime import datetime, timezone
    from uuid import uuid4

    from app.core.config import get_settings
    from app.schemas.common import MlLabel
    from app.services.analysis_service import AnalysisService
    from app.services.explanation_service import ExplanationService
    from app.services.ml_service import MLService

    class _StubRepo:
        def count_recent_by_user(self, _user_id, _since) -> int:
            return 0

        def create_analysis(self, analysis_data, red_flags):
            return {
                "id": str(uuid4()),
                **analysis_data,
                "analysis_red_flags": red_flags,
                "analysis_feedback": [],
                "created_at": datetime.now(timezone.utc).isoformat(),
            }

    settings = get_settings()
    ml = MLService(
        settings.resolved_model_path,
        settings.resolved_model_threshold_path,
        settings.resolved_model_metadata_path,
    )
    assert ml.load() is True
    service = AnalysisService(
        repo=_StubRepo(),
        ml_service=ml,
        rules_service=RulesService(),
        explanation_service=ExplanationService(),
        settings=settings,
    )
    uid = uuid4()

    def run_case(title: str, company: str | None, description: str):
        return service.create_analysis(
            uid,
            AnalysisCreateRequest(
                posting_type=PostingType.INTERNSHIP,
                job_title=title,
                company_name=company,
                description=description,
            ),
        )

    # Cases 1-5: High-risk student scams (tested both with omitted and supplied company_name).
    c1 = run_case(
        "Online Internship for College Students",
        None,
        "We are hiring college students for a work-from-home internship. Pay ₹999 registration fee "
        "to confirm your internship seat. Earn ₹20,000 per month. No interview required.",
    )
    assert c1.risk_level == RiskLevel.HIGH
    assert {f.code for f in c1.red_flags} >= {
        RedFlagCode.UPFRONT_FEE_REQUESTED,
        RedFlagCode.INSTANT_OFFER_NO_INTERVIEW,
    }

    c2 = run_case(
        "Guaranteed Campus Placement Program",
        None,
        "Final-year students can get guaranteed placement in top IT companies. Pay ₹2,500 for "
        "placement registration. Our team will arrange your job without any technical interview.",
    )
    assert c2.risk_level == RiskLevel.HIGH
    assert {f.code for f in c2.red_flags} >= {
        RedFlagCode.UPFRONT_FEE_REQUESTED,
        RedFlagCode.INSTANT_OFFER_NO_INTERVIEW,
    }

    c3_desc = (
        "Students can earn ₹1,500 daily by completing simple online tasks. Send your Aadhaar, PAN, "
        "bank account details and OTP to verify your identity and activate salary payments."
    )
    for comp in (None, "TaskHub Pvt Ltd"):
        c3 = run_case("Student Work From Home Assistant", comp, c3_desc)
        assert c3.risk_level == RiskLevel.HIGH
        assert {f.code for f in c3.red_flags} >= {
            RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED,
            RedFlagCode.GUARANTEED_INCOME_CLAIM,
        }

    c4 = run_case(
        "Remote Software Development Intern",
        None,
        "We offer remote internships for engineering students. Selected candidates must pay a "
        "refundable ₹5,000 laptop security deposit before receiving company equipment. Contact HR only through Telegram.",
    )
    assert c4.risk_level == RiskLevel.HIGH
    assert {f.code for f in c4.red_flags} >= {
        RedFlagCode.UPFRONT_FEE_REQUESTED,
        RedFlagCode.MESSAGING_APP_CONTACT_ONLY,
    }

    c5 = run_case(
        "Part-Time Data Entry Operator",
        None,
        "Earn ₹8,000 daily by typing documents for two hours. No experience required. Students must "
        "pay ₹1,500 software activation charges before starting work. Guaranteed payment.",
    )
    assert c5.risk_level == RiskLevel.HIGH
    assert {f.code for f in c5.red_flags} >= {
        RedFlagCode.UPFRONT_FEE_REQUESTED,
        RedFlagCode.GUARANTEED_INCOME_CLAIM,
    }

    # Case 6: Unpaid internship must not automatically escalate to HIGH.
    c6 = run_case(
        "Digital Marketing Intern",
        None,
        "We are offering a three-month unpaid digital marketing internship for college students. "
        "Interns must complete weekly assignments. A certificate will be provided after successful "
        "completion. Apply using your resume.",
    )
    assert c6.risk_level in (RiskLevel.LOW, RiskLevel.MEDIUM)

    # Case 7: WhatsApp recruitment + explicit lack of company website/email.
    c7_desc = (
        "We are recruiting college students for remote customer support. Earn ₹18,000 per month. "
        "Send your resume to our WhatsApp recruiter. No company website or official email is available."
    )
    for comp in (None, "QuickHire Solutions"):
        c7 = run_case("Customer Support Student Intern", comp, c7_desc)
        assert c7.risk_level in (RiskLevel.MEDIUM, RiskLevel.HIGH)
        assert {f.code for f in c7.red_flags} >= {
            RedFlagCode.MESSAGING_APP_CONTACT_ONLY,
            RedFlagCode.MISSING_COMPANY_INFO,
        }

    # Case 8: Training fee before placement.
    c8 = run_case(
        "Java Developer Internship",
        None,
        "Fresh graduates and final-year students can join our Java developer internship. Complete a "
        "30-day training program and then attend placement interviews. Training costs ₹3,000, payable before joining.",
    )
    assert c8.risk_level in (RiskLevel.MEDIUM, RiskLevel.HIGH)
    assert RedFlagCode.UPFRONT_FEE_REQUESTED in {f.code for f in c8.red_flags}

    # Case 9: Genuine software internship with negative fee wording ("No application fee is required").
    c9 = run_case(
        "Software Engineering Intern",
        "ABC Technologies",
        "ABC Technologies is hiring final-year computer science students for a six-month software "
        "engineering internship. Monthly stipend is ₹15,000. Candidates must submit a resume and "
        "attend two technical interviews. Applications are accepted through the official company "
        "careers website. No application fee is required.",
    )
    assert c9.ml_result.label == MlLabel.LEGITIMATE
    assert c9.red_flags == []
    assert c9.risk_level == RiskLevel.LOW

    # Case 10: Genuine campus research internship ("no registration charges") with LEGITIMATE ML label
    # and zero red flags must resolve to LOW despite weak sub-0.50 margin uncertainty (0.4609).
    c10 = run_case(
        "Campus Research Intern",
        "University Research Department",
        "Our university research department is inviting undergraduate students for a summer research "
        "internship. Students will work with faculty mentors on a supervised project. Selected candidates "
        "receive a stipend of ₹8,000 per month. Apply using your college email address and academic "
        "resume. There are no registration charges.",
    )
    assert c10.ml_result.label == MlLabel.LEGITIMATE
    assert c10.red_flags == []
    assert c10.risk_level == RiskLevel.LOW

    # Additional genuine university research internship regression case.
    uni_research = run_case(
        "Undergraduate AI Lab Research Intern",
        "Indian Institute of Technology Research Lab",
        "Our university AI research lab invites B.Tech and M.Sc students for a summer academic "
        "internship working with faculty advisors on machine learning reproducibility benchmarks. "
        "Monthly stipend is INR 12,000. Apply via institutional email with CV and transcript; "
        "shortlisted applicants attend a faculty panel interview. No application or registration fee.",
    )
    assert uni_research.ml_result.label == MlLabel.LEGITIMATE
    assert uni_research.red_flags == []
    assert uni_research.risk_level == RiskLevel.LOW

    # Legitimate daily field travel allowance does not false-positive as GUARANTEED_INCOME_CLAIM
    # and stays LOW when no red flags exist and ML predicts LEGITIMATE.
    legit_daily_desc = (
        "Site engineering intern allowance is Rs 1,500 daily for field travel reimbursement "
        "alongside structured mentoring, project documentation deliverables, weekly reviews "
        "with senior civil engineers, and two technical interview rounds. Apply through the "
        "official company careers portal with no charges or deposits."
    )
    assert RedFlagCode.GUARANTEED_INCOME_CLAIM not in {
        f.code for f in RulesService().evaluate(_make_payload(description=legit_daily_desc))
    }
    legit_daily_res = run_case(
        "Civil Site Engineering Intern",
        "Larsen Infrastructure Systems Pvt Ltd",
        legit_daily_desc,
    )
    assert legit_daily_res.ml_result.label == MlLabel.LEGITIMATE
    assert legit_daily_res.red_flags == []
    assert legit_daily_res.risk_level == RiskLevel.LOW


def test_compute_risk_level_sub_boundary_uncertainty_vs_corroboration() -> None:
    """Weak legitimate sub-0.50 uncertainty resolves to LOW only when zero red flags exist."""
    from app.schemas.common import MlLabel

    low_flag = RedFlagSchema(
        code=RedFlagCode.URGENCY_PRESSURE,
        severity=Severity.LOW,
        message="Urgency pressure.",
        evidence="apply immediately",
    )
    medium_flag = RedFlagSchema(
        code=RedFlagCode.FREE_EMAIL_DOMAIN,
        severity=Severity.MEDIUM,
        message="Free email.",
        evidence="gmail.com",
    )
    high_flag = RedFlagSchema(
        code=RedFlagCode.UPFRONT_FEE_REQUESTED,
        severity=Severity.HIGH,
        message="Upfront fee.",
        evidence="pay ₹999",
    )

    # Weak uncertainty on legitimate side with zero red flags -> LOW
    assert compute_risk_level(0.4609, [], 0.40, 0.70, ml_label=MlLabel.LEGITIMATE) == RiskLevel.LOW
    assert compute_risk_level(0.4609, [], 0.40, 0.70) == RiskLevel.LOW

    # Weak uncertainty with any corroborating flag -> MEDIUM (or HIGH for serious combinations)
    assert compute_risk_level(0.4609, [low_flag], 0.40, 0.70, ml_label=MlLabel.LEGITIMATE) == RiskLevel.MEDIUM
    assert compute_risk_level(0.4609, [medium_flag], 0.40, 0.70, ml_label=MlLabel.LEGITIMATE) == RiskLevel.MEDIUM
    assert compute_risk_level(0.4609, [high_flag, medium_flag], 0.40, 0.70, ml_label=MlLabel.LEGITIMATE) == RiskLevel.HIGH

    # ML 'fake' label at or above 0.50 stays at least MEDIUM even with zero red flags
    assert compute_risk_level(0.50, [], 0.40, 0.70, ml_label=MlLabel.FAKE) == RiskLevel.MEDIUM
    assert compute_risk_level(0.75, [], 0.40, 0.70, ml_label=MlLabel.FAKE) == RiskLevel.HIGH


def test_upfront_fee_negation_and_multi_context_regression_tc22() -> None:
    """Regression suite for TC-22: negated fee phrases must not trigger, while real fee requests must."""
    rules = RulesService()

    # 1. Exact TC-22 phrasing: intervening words between "never" and "registration fee"
    tc22_payload = _make_payload(
        job_title="Payroll & Travel Reimbursement Specialist",
        company_name="SilverOak Manufacturing Ltd",
        description=(
            "Manage monthly employee payroll runs, verify approved travel expense reimbursement claims, "
            "process vendor bank transfers in SAP ERP, and audit statutory TDS filings. "
            "Candidates never pay any application or registration fee; never share personal OTPs externally. "
            "Selection comprises an accounting test and two structured interviews."
        ),
    )
    tc22_flags = rules.evaluate(tc22_payload)
    assert RedFlagCode.UPFRONT_FEE_REQUESTED not in {f.code for f in tc22_flags}
    assert RedFlagCode.SENSITIVE_DOCUMENTS_REQUESTED not in {f.code for f in tc22_flags}
    assert tc22_flags == []

    # 2. Explicit fee negation & longer intervening list phrasing
    negated_variants = [
        f"{_CLEAN_DESCRIPTION} There is no registration fee for applying.",
        f"{_CLEAN_DESCRIPTION} We never charge candidates any upfront, application, or registration fee.",
        f"{_CLEAN_DESCRIPTION} Applicants do not need to pay any security deposit at any stage.",
        f"{_CLEAN_DESCRIPTION} We don't charge a training fee or onboarding charge.",
    ]
    for desc in negated_variants:
        flags = rules.evaluate(_make_payload(description=desc))
        assert RedFlagCode.UPFRONT_FEE_REQUESTED not in {f.code for f in flags}, desc

    # 3. Direct fee requests must continue to trigger HIGH-severity UPFRONT_FEE_REQUESTED
    direct_scams = [
        f"{_CLEAN_DESCRIPTION} Candidates must pay Rs 1,500 registration fee before interview.",
        f"{_CLEAN_DESCRIPTION} Deposit a refundable security deposit of INR 2,000 via UPI.",
        f"{_CLEAN_DESCRIPTION} Pay Rs 999 onboarding fee to receive your offer letter.",
    ]
    for desc in direct_scams:
        flags = rules.evaluate(_make_payload(description=desc))
        fee_flag = next((f for f in flags if f.code == RedFlagCode.UPFRONT_FEE_REQUESTED), None)
        assert fee_flag is not None and fee_flag.severity == Severity.HIGH, desc

    # 4. Positive fee request despite negation-like wording elsewhere in same sentence
    positive_with_negation_elsewhere = [
        f"{_CLEAN_DESCRIPTION} No resume required, pay Rs 1,500 registration fee via UPI today.",
        f"{_CLEAN_DESCRIPTION} No interview required, candidates must pay registration fee before onboarding.",
        f"{_CLEAN_DESCRIPTION} Not a scam: pay Rs 500 application fee via GPay.",
        f"{_CLEAN_DESCRIPTION} Pay Rs 1,000 security deposit with no interview needed.",
    ]
    for desc in positive_with_negation_elsewhere:
        flags = rules.evaluate(_make_payload(description=desc))
        fee_flag = next((f for f in flags if f.code == RedFlagCode.UPFRONT_FEE_REQUESTED), None)
        assert fee_flag is not None and fee_flag.severity == Severity.HIGH, desc

    # 5. Multiple sentences with different fee contexts (first sentence negated, second requests fee)
    multi_sentence = (
        f"{_CLEAN_DESCRIPTION} Candidates never pay an application fee for screening. "
        "However, shortlisted applicants must pay Rs 1,500 registration fee before joining."
    )
    multi_flags = rules.evaluate(_make_payload(description=multi_sentence))
    multi_fee = next((f for f in multi_flags if f.code == RedFlagCode.UPFRONT_FEE_REQUESTED), None)
    assert multi_fee is not None and multi_fee.severity == Severity.HIGH
