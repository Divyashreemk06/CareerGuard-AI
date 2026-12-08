"""Reproducible ML Audit & Optimization Suite for CareerGuard AI (Phases 1-6).

Runs inside CareerGuard-AI/backend/.venv (Python 3.13 + scikit-learn 1.6.1) so
serialized ml_models/*.pkl artifacts load without InconsistentVersionWarning and
StratifiedGroupKFold natively reproduces the original Colab 14,299 / 3,581 split.

Does NOT modify ml_models/*.pkl, decision_threshold, DB state, or production code.
"""

from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys
import time
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import joblib
import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.metrics import (
    accuracy_score,
    auc,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
REPORTS_DIR = ROOT / "ml_experiments" / "reports"
SCRATCH_DIR = Path(
    r"C:\Users\hayavadana\.gemini\antigravity\brain\7fb05677-aa88-424c-bb10-c0b6b613ee27\scratch"
)
CSV_PATH = SCRATCH_DIR / "fake_job_postings.csv"

sys.path.insert(0, str(BACKEND_DIR))

from app.api.deps import get_analysis_service  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.security import AuthenticatedUser, get_current_user  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas.analysis import AnalysisCreateRequest  # noqa: E402
from app.schemas.common import PostingType, RiskLevel, Severity, UserRole  # noqa: E402
from app.services.analysis_service import AnalysisService  # noqa: E402
from app.services.explanation_service import ExplanationService  # noqa: E402
from app.services.ml_service import MODEL_INPUT_FIELDS, MLService  # noqa: E402
from app.services.rules_service import RulesService, compute_risk_level  # noqa: E402

TEXT_COLUMNS = list(MODEL_INPUT_FIELDS)
NA_TOKENS = frozenset(
    {
        "",
        "#N/A",
        "#N/A N/A",
        "#NA",
        "-1.#IND",
        "-1.#QNAN",
        "-NaN",
        "-nan",
        "1.#IND",
        "1.#QNAN",
        "<NA>",
        "N/A",
        "NA",
        "NULL",
        "NaN",
        "None",
        "n/a",
        "nan",
        "null",
    }
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def compute_binary_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    scores: np.ndarray | None = None,
) -> dict[str, Any]:
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
    ap = float(average_precision_score(y_true, scores)) if scores is not None else None
    pr_trapz = None
    if scores is not None:
        prec_c, rec_c, _ = precision_recall_curve(y_true, scores)
        pr_trapz = float(auc(rec_c, prec_c))
    return {
        "n_samples": int(len(y_true)),
        "confusion_matrix": [[tn, fp], [fn, tp]],
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "fraud_precision": float(precision_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "fraud_recall": float(recall_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "fraud_f1": float(f1_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "genuine_precision": float(precision_score(y_true, y_pred, pos_label=0, zero_division=0)),
        "genuine_recall": float(recall_score(y_true, y_pred, pos_label=0, zero_division=0)),
        "genuine_f1": float(f1_score(y_true, y_pred, pos_label=0, zero_division=0)),
        "macro_f1": float(f1_score(y_true, y_pred, average="macro", zero_division=0)),
        "weighted_f1": float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
        "fpr": float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0,
        "fnr": float(fn / (fn + tp)) if (fn + tp) > 0 else 0.0,
        "pr_auc_ap": ap,
        "pr_auc_trapz": pr_trapz,
    }


def load_dataset() -> tuple[list[dict[str, str]], np.ndarray, np.ndarray]:
    if not CSV_PATH.exists():
        raise FileNotFoundError(f"Required dataset missing: {CSV_PATH}")
    rows: list[dict[str, str]] = []
    texts: list[str] = []
    labels: list[int] = []
    with CSV_PATH.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for raw in reader:
            cleaned_row: dict[str, str] = {}
            for k, v in raw.items():
                cleaned_row[k] = "" if (v is None or v in NA_TOKENS) else v
            rows.append(cleaned_row)
            combined = " ".join(cleaned_row[col] for col in TEXT_COLUMNS)
            texts.append(combined)
            labels.append(int(cleaned_row["fraudulent"]))
    return rows, np.array(texts, dtype=object), np.array(labels, dtype=int)


def top_ngram_contributions(model: Pipeline, text: str, top_k: int = 6) -> tuple[str, str]:
    vec = model.named_steps["tfidf"]
    clf = model.named_steps["classifier"]
    x_vec = vec.transform([text])
    coefs = clf.coef_[0]
    feature_names = vec.get_feature_names_out()
    nz_indices = x_vec.nonzero()[1]
    contribs = []
    for idx in nz_indices:
        val = float(x_vec[0, idx] * coefs[idx])
        contribs.append((val, str(feature_names[idx])))
    pos = sorted([c for c in contribs if c[0] > 0], reverse=True)[:top_k]
    neg = sorted([c for c in contribs if c[0] < 0])[:top_k]
    pos_str = "; ".join(f"{tok} (+{w:.3f})" for w, tok in pos) or "none"
    neg_str = "; ".join(f"{tok} ({w:.3f})" for w, tok in neg) or "none"
    return pos_str, neg_str


def row_to_request(row: dict[str, str], use_profile_placeholder: bool = False) -> AnalysisCreateRequest:
    title = (row.get("title") or "").strip()
    if len(title) < 3:
        title = f"{title} Role".strip()
    desc = (row.get("description") or "").strip()
    if len(desc) < 30:
        desc = f"{desc} {(row.get('requirements') or '').strip()} {(row.get('company_profile') or '').strip()}".strip()
    if len(desc) < 30:
        desc = desc.ljust(30, ".")
    desc = desc[:10000]
    company_name = None
    if use_profile_placeholder and (row.get("company_profile") or "").strip():
        company_name = "Dataset Company Profile Provided"
    return AnalysisCreateRequest(
        posting_type=PostingType.INTERNSHIP if "intern" in title.lower() else PostingType.JOB,
        job_title=title[:200],
        company_name=company_name,
        company_profile=(row.get("company_profile") or "").strip()[:5000] or None,
        location=(row.get("location") or "").strip()[:200] or None,
        salary_text=(row.get("salary_range") or "").strip()[:100] or None,
        description=desc,
        requirements=(row.get("requirements") or "").strip()[:5000] or None,
        benefits=(row.get("benefits") or "").strip()[:5000] or None,
        department=(row.get("department") or "").strip()[:200] or None,
        industry=(row.get("industry") or "").strip()[:200] or None,
        function=(row.get("function") or "").strip()[:200] or None,
        employment_type=(row.get("employment_type") or "").strip()[:100] or None,
        required_education=(row.get("required_education") or "").strip()[:200] or None,
        required_experience=(row.get("required_experience") or "").strip()[:200] or None,
        save_to_history=False,
    )


class _InMemoryRepo:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    def count_recent_by_user(self, _user_id: UUID, _since: datetime) -> int:
        return 0

    def create_analysis(self, data: dict[str, Any], flags: list[dict[str, Any]]) -> dict[str, Any]:
        aid = str(uuid4())
        row = {
            **data,
            "id": aid,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "analysis_red_flags": flags,
            "analysis_feedback": None,
        }
        self.rows[aid] = row
        return row


def build_demo_25_cases() -> list[dict[str, Any]]:
    long_desc = (
        "We are seeking a Junior Backend Python Engineer to design, build, and test RESTful APIs "
        "using FastAPI, PostgreSQL, and automated CI pipelines. Responsibilities include writing clean "
        "unit and integration tests, collaborating in code reviews, maintaining technical documentation, "
        "participating in sprint planning, and monitoring service reliability alongside senior mentors. "
    ) * 18  # ~5,800 chars, safely <= 10,000 limit

    return [
        # A. Genuine-looking (1-5)
        {
            "test_id": "TC-01",
            "category": "A. Genuine",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "internship",
                "job_title": "Software Engineering Internship",
                "company_name": "Northstar Cloud Systems Pvt Ltd",
                "company_profile": "Northstar Cloud Systems builds developer observability tools for enterprise engineering teams across Bengaluru and Pune.",
                "location": "Bengaluru, India",
                "salary_text": "INR 25,000/month",
                "contact_email": "university-hiring@northstarcloud.example",
                "posting_url": "https://careers.northstarcloud.example/internships/swe-2026",
                "description": (
                    "Join our platform engineering team for a 6-month Software Engineering Internship. "
                    "You will build Python and TypeScript API endpoints, write unit tests, participate in peer code reviews, "
                    "and shadow production incident postmortems with an assigned staff mentor. "
                    "Our selection process consists of a resume screen, a 60-minute coding exercise, and two technical interviews."
                ),
                "requirements": "Pursuing B.Tech/B.E. in Computer Science; familiarity with Python, Git, SQL, and REST APIs.",
                "benefits": "Mentorship, monthly stipend, hybrid workspace, and completion certificate.",
                "department": "Engineering",
                "industry": "Computer Software",
                "function": "Engineering",
                "employment_type": "Full-time",
                "required_education": "Bachelor's Degree",
                "required_experience": "Internship",
            },
        },
        {
            "test_id": "TC-02",
            "category": "A. Genuine",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "job",
                "job_title": "Junior Data Analyst",
                "company_name": "ClearLedger Analytics",
                "company_profile": "ClearLedger Analytics provides retail inventory forecasting software for mid-market distributors.",
                "location": "Hyderabad, India",
                "salary_text": "INR 6,50,000 - 8,00,000/year",
                "contact_email": "talent@clearledger-analytics.example",
                "posting_url": "https://clearledger-analytics.example/jobs/junior-data-analyst",
                "description": (
                    "We are hiring a Junior Data Analyst to clean transactional datasets, build SQL queries in PostgreSQL, "
                    "maintain weekly KPI dashboards, and investigate inventory variance with operations stakeholders. "
                    "Candidates complete a take-home SQL case study followed by two structured panel interviews with our analytics lead."
                ),
                "requirements": "0-2 years experience; strong SQL, Excel, Python pandas, and data visualization skills.",
                "benefits": "Health insurance, annual learning budget, paid time off.",
                "department": "Analytics",
                "industry": "Information Technology and Services",
                "function": "Analyst",
                "employment_type": "Full-time",
                "required_education": "Bachelor's Degree",
                "required_experience": "Entry level",
            },
        },
        {
            "test_id": "TC-03",
            "category": "A. Genuine",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "job",
                "job_title": "Frontend Developer",
                "company_name": "Harborline Digital Labs",
                "company_profile": "Harborline Digital Labs designs accessible web portals for healthcare and education providers.",
                "location": "Chennai, India (Hybrid)",
                "salary_text": "INR 8,00,000 - 11,00,000/year",
                "contact_email": "careers@harborlinelabs.example",
                "posting_url": "https://harborlinelabs.example/careers/frontend-dev",
                "description": (
                    "As a Frontend Developer, you will implement responsive React 19 components, collaborate with product designers "
                    "on WCAG AA accessibility compliance, write Vitest component tests, and optimize client bundle performance. "
                    "Interview stages include a portfolio walkthrough, a live React pairing session, and a team culture conversation."
                ),
                "requirements": "1-3 years with React, modern JavaScript/TypeScript, Tailwind CSS, and browser testing tools.",
                "benefits": "Medical coverage, flexible hours, ergonomic equipment stipend provided directly via corporate IT.",
                "department": "Product Engineering",
                "industry": "Computer Software",
                "function": "Information Technology",
                "employment_type": "Full-time",
                "required_education": "Bachelor's Degree",
                "required_experience": "Associate",
            },
        },
        {
            "test_id": "TC-04",
            "category": "A. Genuine",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "internship",
                "job_title": "Cybersecurity Internship",
                "company_name": "AegisGrid Security Services",
                "company_profile": "AegisGrid Security Services delivers managed vulnerability assessment and SOC monitoring for SaaS firms.",
                "location": "Pune, India",
                "salary_text": "INR 22,000/month",
                "contact_email": "sec-interns@aegisgrid.example",
                "posting_url": "https://aegisgrid.example/careers/security-intern",
                "description": (
                    "Our Security Operations team is offering a structured Cybersecurity Internship focused on log triage, "
                    "OWASP Top 10 web application testing in staging sandboxes, dependency auditing, and documenting remediation tickets. "
                    "Applicants undergo an online security fundamentals quiz and a technical interview with our SOC manager."
                ),
                "requirements": "Knowledge of TCP/IP, Linux CLI, HTTP security headers, and basic Python scripting.",
                "benefits": "Hands-on SIEM training, certification exam voucher, monthly stipend.",
                "department": "Security Operations",
                "industry": "Computer & Network Security",
                "function": "Information Technology",
                "employment_type": "Full-time",
                "required_education": "Bachelor's Degree",
                "required_experience": "Internship",
            },
        },
        {
            "test_id": "TC-05",
            "category": "A. Genuine",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "job",
                "job_title": "Human Resources Executive",
                "company_name": "Banyan Grove Logistics",
                "company_profile": "Banyan Grove Logistics operates regional cold-chain warehousing across 14 Indian cities.",
                "location": "Mumbai, India",
                "salary_text": "INR 5,00,000 - 6,50,000/year",
                "contact_email": "hr-recruiting@banyangrove.example",
                "posting_url": "https://banyangrove.example/jobs/hr-executive",
                "description": (
                    "We are seeking a Human Resources Executive to coordinate campus and lateral interview scheduling, "
                    "maintain employee onboarding documentation, administer leave and attendance records, and support employee engagement initiatives. "
                    "Selection includes an HR screening call, an in-person operational assessment, and a final director interview."
                ),
                "requirements": "MBA or Bachelor's in HR with 1-2 years of generalist experience and strong communication skills.",
                "benefits": "PF, gratuity, medical insurance, annual performance bonus.",
                "department": "Human Resources",
                "industry": "Logistics and Supply Chain",
                "function": "Human Resources",
                "employment_type": "Full-time",
                "required_education": "Bachelor's Degree",
                "required_experience": "Associate",
            },
        },
        # B. Fraudulent (6-11)
        {
            "test_id": "TC-06",
            "category": "B. Fraudulent",
            "expected_label": "fake",
            "payload": {
                "posting_type": "job",
                "job_title": "Work From Home Data Entry Operator",
                "company_name": "FastTrack Digital Solutions",
                "location": "Remote",
                "salary_text": "Rs. 45,000/month guaranteed",
                "contact_email": "fasttrack.hrdesk@gmail.com",
                "description": (
                    "Urgent hiring for work from home copy-paste and form filling tasks! Earn Rs 5,000 per day typing simple documents "
                    "from your mobile or laptop. No interview required and immediate joining today. "
                    "Applicants must pay Rs 1,500 refundable registration fee via UPI or Google Pay before receiving login portal access."
                ),
                "requirements": "Basic typing only, freshers welcome, limited slots filling fast.",
                "employment_type": "Part-time",
            },
        },
        {
            "test_id": "TC-07",
            "category": "B. Fraudulent",
            "expected_label": "fake",
            "payload": {
                "posting_type": "job",
                "job_title": "Remote Administrative Assistant - Equipment Reimbursement",
                "company_name": "Global Apex Staffing",
                "location": "Remote, Work From Home",
                "salary_text": "$4,200/month",
                "contact_email": "onboarding.globalapex@yahoo.com",
                "description": (
                    "Immediate remote hire with instant job offer and zero interview required. "
                    "Once selected, we will send a corporate check for home-office MacBook purchase; you must deposit the check "
                    "and transfer $650 onboarding fee to our approved equipment vendor to activate payroll and kit setup."
                ),
                "requirements": "Must have active checking account for direct equipment reimbursement transfers.",
                "employment_type": "Full-time",
            },
        },
        {
            "test_id": "TC-08",
            "category": "B. Fraudulent",
            "expected_label": "fake",
            "payload": {
                "posting_type": "job",
                "job_title": "KYC Verification & Back Office Executive",
                "company_name": "Confidential",
                "location": "Remote",
                "salary_text": "INR 35,000/month",
                "contact_email": "verify.kyc.jobs@outlook.com",
                "description": (
                    "Direct selection without any interview for remote back-office verification work. "
                    "To generate your employee code immediately, upload your Aadhaar card, PAN card number, bank account details, "
                    "IFSC code, and share the verification OTP sent to your registered mobile number today."
                ),
                "requirements": "Aadhaar, PAN card, and personal bank account credentials required prior to offer letter.",
                "employment_type": "Full-time",
            },
        },
        {
            "test_id": "TC-09",
            "category": "B. Fraudulent",
            "expected_label": "fake",
            "payload": {
                "posting_type": "job",
                "job_title": "Online Task Reviewer & Rating Specialist",
                "company_name": "EcomBoost Media",
                "location": "Remote",
                "salary_text": "INR 3,000 - 6,000/day",
                "posting_url": "https://bit.ly/ecomboost-task-join",
                "description": (
                    "Work 1 hour daily liking and rating online merchant links to earn guaranteed income with daily payouts! "
                    "No resume or interview needed. Apply only via Telegram or message our HR recruiter on WhatsApp +91-90000-11223 "
                    "within 2 hours as limited seats are filling fast."
                ),
                "requirements": "Smartphone and Telegram app required. Pay Rs 999 security deposit for VIP task tier.",
                "employment_type": "Part-time",
            },
        },
        {
            "test_id": "TC-10",
            "category": "B. Fraudulent",
            "expected_label": "fake",
            "payload": {
                "posting_type": "internship",
                "job_title": "Guaranteed Software Internship & Job Placement Program",
                "company_name": "BrightFuture Tech Academy",
                "location": "Remote",
                "salary_text": "INR 30,000/month post training",
                "contact_email": "admissions.brightfuture@gmail.com",
                "description": (
                    "100% job guarantee and direct selection for all final-year engineering students without interview! "
                    "Guaranteed internship offer letter issued today upon paying a Rs 2,500 training fee and refundable caution deposit "
                    "via PhonePe or Paytm. Limited seats, act now before portal closes."
                ),
                "requirements": "Any branch student; payment required to unlock guaranteed placement batch.",
                "employment_type": "Full-time",
            },
        },
        {
            "test_id": "TC-11",
            "category": "B. Fraudulent",
            "expected_label": "fake",
            "payload": {
                "posting_type": "job",
                "job_title": "Associate Systems Engineer (Urgent Campus Hiring)",
                "company_name": "Infosys Recruitment Desk",
                "location": "Bengaluru / Remote",
                "salary_text": "INR 9,50,000/year",
                "contact_email": "infosys.careers.officialhr@gmail.com",
                "posting_url": "https://tinyurl.com/infy-spot-offer-2026",
                "description": (
                    "Congratulations! Our corporate hiring desk is issuing spot offers without interview for urgent project allocation. "
                    "Reply to our Gmail recruiter or message via WhatsApp only to confirm your slot, and submit your PAN card copy, "
                    "bank account details, and a Rs 1,999 document verification fee for background processing."
                ),
                "requirements": "2025/2026 graduates; immediate joining after verification fee payment.",
                "employment_type": "Full-time",
            },
        },
        # C. Borderline (12-15)
        {
            "test_id": "TC-12",
            "category": "C. Borderline",
            "expected_label": "borderline",
            "payload": {
                "posting_type": "job",
                "job_title": "Founding Full-Stack Engineer",
                "company_name": None,
                "location": "Remote (India)",
                "salary_text": "INR 12,00,000 - 18,00,000 + equity",
                "description": (
                    "Stealth seed-stage fintech startup building automated GST reconciliation workflows for small exporters. "
                    "We are looking for our first engineering hire to build React dashboards, FastAPI services, and Postgres schemas "
                    "directly alongside the two founders. Interview process includes a technical architecture chat and paid trial task."
                ),
                "requirements": "2+ years shipping production Python and React web apps independently.",
                "employment_type": "Full-time",
            },
        },
        {
            "test_id": "TC-13",
            "category": "C. Borderline",
            "expected_label": "borderline",
            "payload": {
                "posting_type": "job",
                "job_title": "Principal Distributed Systems Architect",
                "company_name": "VertexScale Computing",
                "company_profile": "VertexScale Computing builds low-latency consensus storage engines for institutional workloads.",
                "location": "San Francisco, CA / Remote",
                "salary_text": "$280,000 - $360,000/year + bonus",
                "contact_email": "talent@vertexscale.example",
                "posting_url": "https://vertexscale.example/careers/principal-architect",
                "description": (
                    "Lead architecture of our Raft-based distributed transaction engine in Rust and C++, mentor staff engineers, "
                    "and drive multi-region fault-tolerance benchmarks. Candidates will complete four deep-dive systems design "
                    "and concurrency interviews with engineering leadership; no upfront payments or personal banking data requested."
                ),
                "requirements": "10+ years systems programming in C++/Rust, distributed storage internals, and formal verification.",
                "benefits": "Comprehensive health plan, 401k match, relocation assistance.",
                "employment_type": "Full-time",
                "required_education": "Master's Degree",
                "required_experience": "Executive",
            },
        },
        {
            "test_id": "TC-14",
            "category": "C. Borderline",
            "expected_label": "borderline",
            "payload": {
                "posting_type": "internship",
                "job_title": "Undergraduate NLP Research Intern (Unpaid Academic)",
                "company_name": "Center for Computational Linguistics Lab",
                "company_profile": "University-affiliated research group studying low-resource Indian language corpora and annotation quality.",
                "location": "Bengaluru, India (On-site / Hybrid)",
                "salary_text": "Unpaid (Academic Credit)",
                "contact_email": "nlp-lab-coordinator@university-research.example",
                "description": (
                    "Seeking undergraduate research interns to assist faculty researchers with corpus curation, inter-annotator agreement "
                    "analysis, and baseline transformer fine-tuning experiments for academic publication. "
                    "This is an unpaid credit-bearing academic internship requiring a faculty interview and writing sample review."
                ),
                "requirements": "Enrollment in CS/Linguistics degree, Python, PyTorch basics, and academic transcript.",
                "employment_type": "Part-time",
                "required_education": "Bachelor's Degree",
                "required_experience": "Internship",
            },
        },
        {
            "test_id": "TC-15",
            "category": "C. Borderline",
            "expected_label": "borderline",
            "payload": {
                "posting_type": "job",
                "job_title": "Operations Coordinator",
                "company_name": "Meridian Supply Co.",
                "location": "Pune, India",
                "salary_text": "INR 4,20,000/year",
                "description": (
                    "Coordinate vendor dispatch schedules, update warehouse spreadsheets, verify delivery invoices with logistics partners, "
                    "and escalate delayed shipments to the regional operations manager. Applicants will attend two structured interviews "
                    "at our Pune office prior to formal offer issuance."
                ),
                "employment_type": "Full-time",
            },
        },
        # D. Edge cases (16-25)
        {
            "test_id": "TC-16",
            "category": "D. Edge - Validation",
            "expected_label": "validation_error",
            "payload": {
                "posting_type": "job",
                "job_title": "Backend Engineer",
                "company_name": "Acme Corp",
                "description": "",
            },
        },
        {
            "test_id": "TC-17",
            "category": "D. Edge - Validation",
            "expected_label": "validation_error",
            "payload": {
                "posting_type": "job",
                "job_title": "Cloud Solutions Engineer",
            },
        },
        {
            "test_id": "TC-18",
            "category": "D. Edge - Long Text",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "job",
                "job_title": "Backend Python Engineer (Long Description)",
                "company_name": "Cascade Platform Technologies",
                "company_profile": "Cascade Platform Technologies develops developer APIs and managed Postgres workflows.",
                "location": "Bengaluru, India",
                "salary_text": "INR 14,00,000/year",
                "contact_email": "jobs@cascadeplatform.example",
                "description": long_desc,
                "requirements": "2+ years Python, FastAPI, SQLAlchemy/PostgreSQL, pytest, Docker.",
                "employment_type": "Full-time",
            },
        },
        {
            "test_id": "TC-19",
            "category": "D. Edge - Gibberish",
            "expected_label": "unclassifiable_noise",
            "payload": {
                "posting_type": "job",
                "job_title": "Test Role ### 999",
                "company_name": "Test Org",
                "description": "@@@ ### $$$ %%% ^^^ &&& *** ((( ))) ~~~ !!! ??? zxqvkjhgfd mnbvcxz qwrtyp 1234567890 ### @@@",
            },
        },
        {
            "test_id": "TC-20",
            "category": "D. Edge - Repeated Scam",
            "expected_label": "fake",
            "payload": {
                "posting_type": "job",
                "job_title": "Work From Home Urgent Typing Job",
                "company_name": "Confidential",
                "location": "Remote",
                "salary_text": "Guaranteed daily payout",
                "contact_email": "quickearn99@gmail.com",
                "description": (
                    "Pay registration fee via UPI today! No interview required, guaranteed income, WhatsApp only. "
                    "Pay registration fee via UPI today! No interview required, guaranteed income, WhatsApp only. "
                    "Pay registration fee via UPI today! No interview required, guaranteed income, WhatsApp only."
                ),
            },
        },
        {
            "test_id": "TC-21",
            "category": "D. Edge - Duplicate",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "internship",
                "job_title": "Software Engineering Internship",
                "company_name": "Northstar Cloud Systems Pvt Ltd",
                "company_profile": "Northstar Cloud Systems builds developer observability tools for enterprise engineering teams across Bengaluru and Pune.",
                "location": "Bengaluru, India",
                "salary_text": "INR 25,000/month",
                "contact_email": "university-hiring@northstarcloud.example",
                "posting_url": "https://careers.northstarcloud.example/internships/swe-2026",
                "description": (
                    "Join our platform engineering team for a 6-month Software Engineering Internship. "
                    "You will build Python and TypeScript API endpoints, write unit tests, participate in peer code reviews, "
                    "and shadow production incident postmortems with an assigned staff mentor. "
                    "Our selection process consists of a resume screen, a 60-minute coding exercise, and two technical interviews."
                ),
                "requirements": "Pursuing B.Tech/B.E. in Computer Science; familiarity with Python, Git, SQL, and REST APIs.",
                "benefits": "Mentorship, monthly stipend, hybrid workspace, and completion certificate.",
                "department": "Engineering",
                "industry": "Computer Software",
                "function": "Engineering",
                "employment_type": "Full-time",
                "required_education": "Bachelor's Degree",
                "required_experience": "Internship",
            },
        },
        {
            "test_id": "TC-22",
            "category": "D. Edge - Payment Words",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "job",
                "job_title": "Payroll & Travel Reimbursement Specialist",
                "company_name": "SilverOak Manufacturing Ltd",
                "company_profile": "SilverOak Manufacturing Ltd operates ISO-certified automotive component plants in Chennai and Hosur.",
                "location": "Chennai, India",
                "salary_text": "INR 5,50,000/year",
                "contact_email": "finance-hiring@silveroakmfg.example",
                "posting_url": "https://silveroakmfg.example/careers/payroll-specialist",
                "description": (
                    "Manage monthly employee payroll runs, verify approved travel expense reimbursement claims, process vendor bank "
                    "transfers in SAP ERP, and audit statutory TDS filings. Candidates never pay any application or registration fee; "
                    "never share personal OTPs externally. Selection comprises an accounting test and two structured interviews."
                ),
                "requirements": "B.Com/M.Com with 2 years experience in corporate payroll, GST, and SAP reconciliation.",
                "employment_type": "Full-time",
            },
        },
        {
            "test_id": "TC-23",
            "category": "D. Edge - Polished Scam",
            "expected_label": "fake",
            "payload": {
                "posting_type": "job",
                "job_title": "Junior Cloud Operations Analyst (Remote Onboarding)",
                "company_name": "Apex Meridian Consulting Group",
                "company_profile": "Apex Meridian Consulting Group partners with enterprise technology organizations to coordinate remote talent deployment.",
                "location": "Remote",
                "salary_text": "INR 9,00,000/year",
                "contact_email": "talent.meridian.onboarding@gmail.com",
                "description": (
                    "We are pleased to invite qualified graduates to join our distributed cloud operations cohort. "
                    "Following expedited administrative review, shortlisted applicants proceed directly to virtual onboarding via WhatsApp "
                    "and submit a refundable INR 2,000 background-verification processing charge alongside PAN card and bank account details "
                    "to release corporate workstation provisioning credentials."
                ),
                "requirements": "Bachelor's degree in Computer Science or related quantitative discipline; strong written communication.",
                "employment_type": "Full-time",
            },
        },
        {
            "test_id": "TC-24",
            "category": "D. Edge - HTML Entities",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "job",
                "job_title": "QA Automation Engineer",
                "company_name": "BluePeak Software Inc.",
                "company_profile": "<p>BluePeak Software builds <strong>enterprise testing &amp; observability</strong> platforms.</p>",
                "location": "Bengaluru, India",
                "salary_text": "INR 10,00,000/year",
                "contact_email": "qa-hiring@bluepeak.example",
                "description": (
                    "<p>We&nbsp;are hiring a QA Automation Engineer to build Playwright &amp; pytest suites, "
                    "review CI regressions, and partner with backend engineers.<br>Candidates complete a coding assessment "
                    "and two technical panel interviews before receiving a formal written offer.</p>"
                ),
                "requirements": "<ul><li>2+ years Python &amp; Playwright</li><li>CI/CD debugging experience</li></ul>",
                "employment_type": "Full-time",
            },
        },
        {
            "test_id": "TC-25",
            "category": "D. Edge - Minimal Required Only",
            "expected_label": "legitimate",
            "payload": {
                "posting_type": "job",
                "job_title": "Support Engineer",
                "description": (
                    "Troubleshoot customer API integration tickets, reproduce reported software defects in staging environments, "
                    "write clear root-cause notes for engineering teams, and participate in two structured technical interviews "
                    "during our standard recruitment process."
                ),
            },
        },
    ]


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    model_path = ROOT / "ml_models" / "final_svm_model.pkl"
    threshold_path = ROOT / "ml_models" / "decision_threshold.pkl"
    metadata_path = ROOT / "ml_models" / "model_metadata.json"

    pre_hashes = {
        "final_svm_model.pkl": sha256_file(model_path),
        "decision_threshold.pkl": sha256_file(threshold_path),
    }

    # ── PHASE 1: Baseline Verification ──
    rows, X_all, y_all = load_dataset()
    ml_service = MLService(model_path=model_path, threshold_path=threshold_path, metadata_path=metadata_path)
    assert ml_service.load() is True
    model = joblib.load(model_path)
    threshold = float(joblib.load(threshold_path))

    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    train_idx, test_idx = next(sgkf.split(X_all, y_all, X_all))
    X_train, X_test = X_all[train_idx], X_all[test_idx]
    y_train, y_test = y_all[train_idx], y_all[test_idx]
    test_rows = [rows[i] for i in test_idx]

    overlap = set(X_train).intersection(set(X_test))
    assert len(X_train) == 14299 and len(X_test) == 3581 and len(overlap) == 0

    test_scores = model.decision_function(X_test)
    test_preds = (test_scores >= threshold).astype(int)
    baseline_eval = compute_binary_metrics(y_test, test_preds, test_scores)

    vec = model.named_steps["tfidf"]
    clf = model.named_steps["classifier"]
    baseline_payload = {
        "audit_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "runtime": {
            "python_version": sys.version.split()[0],
            "scikit_learn_version": sklearn.__version__,
            "joblib_version": joblib.__version__,
            "numpy_version": np.__version__,
        },
        "artifact_sha256": pre_hashes,
        "model_configuration": {
            "pipeline_steps": [type(s).__name__ for _, s in model.steps],
            "vectorizer_params": {
                "max_features": vec.max_features,
                "min_df": vec.min_df,
                "ngram_range": list(vec.ngram_range),
                "stop_words": vec.stop_words,
                "sublinear_tf": vec.sublinear_tf,
                "vocabulary_size": int(len(vec.vocabulary_)),
            },
            "classifier_params": {
                "C": clf.C,
                "class_weight": clf.class_weight,
                "random_state": clf.random_state,
            },
            "classes_": [int(c) for c in model.classes_],
            "decision_threshold": threshold,
            "feature_order": TEXT_COLUMNS,
        },
        "dataset": {
            "name": "fake_job_postings.csv",
            "total_records": int(len(rows)),
            "genuine_records": int(np.sum(y_all == 0)),
            "fraudulent_records": int(np.sum(y_all == 1)),
            "unique_combined_text": int(len(set(X_all))),
            "train_records": int(len(X_train)),
            "train_genuine": int(np.sum(y_train == 0)),
            "train_fraudulent": int(np.sum(y_train == 1)),
            "test_records": int(len(X_test)),
            "test_genuine": int(np.sum(y_test == 0)),
            "test_fraudulent": int(np.sum(y_test == 1)),
            "cross_split_overlap": int(len(overlap)),
        },
        "held_out_test_metrics": baseline_eval,
    }
    (REPORTS_DIR / "baseline_metrics.json").write_text(
        json.dumps(baseline_payload, indent=2), encoding="utf-8"
    )
    print("[Phase 1] Baseline verified:", baseline_eval["confusion_matrix"], "acc=", baseline_eval["accuracy"])

    # ── PHASE 2 & 3: False Negatives, False Positives & Rule Engine Evaluation ──
    rules_service = RulesService()
    fn_rows_out: list[dict[str, Any]] = []
    fp_rows_out: list[dict[str, Any]] = []

    ml_only_preds = test_preds.tolist()
    rule_any_raw_preds: list[int] = []
    rule_any_no_missing_co_preds: list[int] = []
    rule_strong_no_missing_co_preds: list[int] = []
    combined_med_plus_raw_preds: list[int] = []
    combined_high_raw_preds: list[int] = []
    combined_med_plus_noco_preds: list[int] = []
    combined_high_noco_preds: list[int] = []

    optional_check_cols = [
        "company_profile",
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

    for idx_in_test, (row, raw_text, y_true_val, raw_score, y_pred_ml) in enumerate(
        zip(test_rows, X_test, y_test.tolist(), test_scores.tolist(), ml_only_preds)
    ):
        unit_score = MLService._scale_margin_to_unit_interval(raw_score, threshold)
        ml_label = ml_service._metadata and None  # unused
        from app.schemas.common import MlLabel  # local clarity

        ml_lbl = MlLabel.FAKE if y_pred_ml == 1 else MlLabel.LEGITIMATE

        req_raw = row_to_request(row, use_profile_placeholder=False)
        flags_raw = rules_service.evaluate(req_raw)
        risk_raw = compute_risk_level(unit_score, flags_raw, 0.40, 0.70, ml_label=ml_lbl)

        # Because fake_job_postings.csv lacks a company_name column, evaluate also without artificial MISSING_COMPANY_INFO
        flags_noco = [f for f in flags_raw if f.code.value != "MISSING_COMPANY_INFO"]
        risk_noco = compute_risk_level(unit_score, flags_noco, 0.40, 0.70, ml_label=ml_lbl)

        rule_any_raw_preds.append(1 if flags_raw else 0)
        rule_any_no_missing_co_preds.append(1 if flags_noco else 0)
        has_high_or_2med = any(f.severity == Severity.HIGH for f in flags_noco) or (
            sum(1 for f in flags_noco if f.severity == Severity.MEDIUM) >= 2
        )
        rule_strong_no_missing_co_preds.append(1 if has_high_or_2med else 0)
        combined_med_plus_raw_preds.append(1 if risk_raw in (RiskLevel.MEDIUM, RiskLevel.HIGH) else 0)
        combined_high_raw_preds.append(1 if risk_raw == RiskLevel.HIGH else 0)
        combined_med_plus_noco_preds.append(1 if risk_noco in (RiskLevel.MEDIUM, RiskLevel.HIGH) else 0)
        combined_high_noco_preds.append(1 if risk_noco == RiskLevel.HIGH else 0)

        is_fn = (y_true_val == 1 and y_pred_ml == 0)
        is_fp = (y_true_val == 0 and y_pred_ml == 1)
        if is_fn or is_fp:
            missing_cols = [c for c in optional_check_cols if not (row.get(c) or "").strip()]
            pos_terms, neg_terms = top_ngram_contributions(model, raw_text, top_k=6)
            record = {
                "job_id": row.get("job_id", ""),
                "title": row.get("title", ""),
                "actual_label": "fake" if y_true_val == 1 else "legitimate",
                "ml_predicted_label": "fake" if y_pred_ml == 1 else "legitimate",
                "raw_decision_score": round(raw_score, 6),
                "ml_risk_score": unit_score,
                "description_word_count": len((row.get("description") or "").split()),
                "has_company_profile": bool((row.get("company_profile") or "").strip()),
                "has_requirements": bool((row.get("requirements") or "").strip()),
                "has_salary_range": bool((row.get("salary_range") or "").strip()),
                "missing_optional_count": len(missing_cols),
                "missing_optional_fields": ", ".join(missing_cols),
                "rules_triggered_raw": ", ".join(f"{f.code.value}({f.severity.value})" for f in flags_raw) or "none",
                "rules_excluding_missing_company": ", ".join(f"{f.code.value}({f.severity.value})" for f in flags_noco) or "none",
                "combined_risk_raw": risk_raw.value,
                "combined_risk_excl_missing_company": risk_noco.value,
                "top_fraud_ngram_signals": pos_terms,
                "top_genuine_ngram_signals": neg_terms,
                "description_snippet": (row.get("description") or "").replace("\r", " ").replace("\n", " ")[:400],
                "combined_text": raw_text.replace("\r", " ").replace("\n", " "),
            }
            if is_fn:
                fn_rows_out.append(record)
            else:
                fp_rows_out.append(record)

    for fname, items in (("false_negatives.csv", fn_rows_out), ("false_positives.csv", fp_rows_out)):
        out_csv = REPORTS_DIR / fname
        if items:
            with out_csv.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(items[0].keys()))
                writer.writeheader()
                writer.writerows(items)
    print(f"[Phase 2] Saved {len(fn_rows_out)} false negatives and {len(fp_rows_out)} false positives")

    rule_configs = [
        ("ML-only (LinearSVC @ -0.07896)", np.array(ml_only_preds), test_scores),
        ("Rule-only (any flag incl. MISSING_COMPANY_INFO)", np.array(rule_any_raw_preds), None),
        ("Rule-only (any flag excl. MISSING_COMPANY_INFO)", np.array(rule_any_no_missing_co_preds), None),
        ("Rule-only (>=1 HIGH or >=2 MEDIUM, excl. MISSING_COMPANY_INFO)", np.array(rule_strong_no_missing_co_preds), None),
        ("Combined Risk >= MEDIUM (raw RulesService)", np.array(combined_med_plus_raw_preds), None),
        ("Combined Risk == HIGH (raw RulesService)", np.array(combined_high_raw_preds), None),
        ("Combined Risk >= MEDIUM (excl. MISSING_COMPANY_INFO)", np.array(combined_med_plus_noco_preds), None),
        ("Combined Risk == HIGH (excl. MISSING_COMPANY_INFO)", np.array(combined_high_noco_preds), None),
    ]
    rule_cmp_rows = []
    for label_name, pred_arr, sc_arr in rule_configs:
        m = compute_binary_metrics(y_test, pred_arr, sc_arr)
        rule_cmp_rows.append(
            {
                "mode": label_name,
                "tn": m["tn"],
                "fp": m["fp"],
                "fn": m["fn"],
                "tp": m["tp"],
                "accuracy": round(m["accuracy"], 6),
                "fraud_precision": round(m["fraud_precision"], 6),
                "fraud_recall": round(m["fraud_recall"], 6),
                "fraud_f1": round(m["fraud_f1"], 6),
                "pr_auc_ap": round(m["pr_auc_ap"], 6) if m["pr_auc_ap"] is not None else "N/A",
            }
        )
    with (REPORTS_DIR / "rule_engine_comparison.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rule_cmp_rows[0].keys()))
        writer.writeheader()
        writer.writerows(rule_cmp_rows)
    print("[Phase 3] Saved rule_engine_comparison.csv")

    # ── PHASE 4: Threshold Experiments (OOF on X_train ONLY) ──
    oof_cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    oof_scores = np.zeros(len(X_train), dtype=float)
    for fit_idx, val_idx in oof_cv.split(X_train, y_train, X_train):
        fold_pipe = Pipeline(
            [
                (
                    "tfidf",
                    TfidfVectorizer(
                        max_features=50000,
                        min_df=1,
                        ngram_range=(1, 2),
                        stop_words="english",
                        sublinear_tf=True,
                    ),
                ),
                ("classifier", LinearSVC(C=5, class_weight="balanced", random_state=42)),
            ]
        )
        fold_pipe.fit(X_train[fit_idx], y_train[fit_idx])
        oof_scores[val_idx] = fold_pipe.decision_function(X_train[val_idx])

    precs, recs, ths = precision_recall_curve(y_train, oof_scores)
    f1s = 2 * precs[:-1] * recs[:-1] / (precs[:-1] + recs[:-1] + 1e-12)
    best_oof_idx = int(np.argmax(f1s))
    oof_optimal_th = float(ths[best_oof_idx])

    candidate_thresholds = [
        ("OOF Sweep (-0.50)", -0.50),
        ("OOF Sweep (-0.30)", -0.30),
        ("OOF Sweep (-0.20)", -0.20),
        ("OOF Sweep (-0.15)", -0.15),
        ("OOF Sweep (-0.10)", -0.10),
        ("Current Deployed Threshold", threshold),
        ("OOF F1-Optimal (C=5 Pipeline)", oof_optimal_th),
        ("OOF Sweep (-0.05)", -0.05),
        ("Default LinearSVC Margin (0.0)", 0.0),
        ("OOF Sweep (+0.05)", 0.05),
        ("OOF Sweep (+0.15)", 0.15),
    ]
    th_rows = []
    for label_th, th_val in candidate_thresholds:
        oof_pred = (oof_scores >= th_val).astype(int)
        m = compute_binary_metrics(y_train, oof_pred, oof_scores)
        th_rows.append(
            {
                "label": label_th,
                "threshold": round(th_val, 8),
                "split": "5-fold OOF validation (X_train n=14299)",
                "tn": m["tn"],
                "fp": m["fp"],
                "fn": m["fn"],
                "tp": m["tp"],
                "fraud_precision": round(m["fraud_precision"], 6),
                "fraud_recall": round(m["fraud_recall"], 6),
                "fraud_f1": round(m["fraud_f1"], 6),
                "fpr": round(m["fpr"], 6),
                "fnr": round(m["fnr"], 6),
            }
        )
    with (REPORTS_DIR / "threshold_comparison.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(th_rows[0].keys()))
        writer.writeheader()
        writer.writerows(th_rows)
    print(f"[Phase 4] OOF F1-optimal threshold for C=5 pipeline: {oof_optimal_th:.8f}")

    # ── PHASE 5: Alternative Model Experiments (Identical split & preprocessing) ──
    shared_tfidf_kwargs = dict(
        max_features=50000,
        min_df=1,
        ngram_range=(1, 2),
        stop_words="english",
        sublinear_tf=True,
    )
    model_specs: list[tuple[str, Any, str]] = [
        (
            "Exported LinearSVC (C=5, threshold=-0.07896)",
            model,
            "decision_exported",
        ),
        (
            "LinearSVC (C=5, default threshold=0.0)",
            Pipeline(
                [
                    ("tfidf", TfidfVectorizer(**shared_tfidf_kwargs)),
                    ("classifier", LinearSVC(C=5, class_weight="balanced", random_state=42)),
                ]
            ),
            "decision_0",
        ),
        (
            "LogisticRegression (C=5, balanced, threshold=0.5)",
            Pipeline(
                [
                    ("tfidf", TfidfVectorizer(**shared_tfidf_kwargs)),
                    (
                        "classifier",
                        LogisticRegression(C=5.0, class_weight="balanced", max_iter=2000, random_state=42),
                    ),
                ]
            ),
            "proba_0.5",
        ),
        (
            "LogisticRegression (C=1, balanced, threshold=0.5)",
            Pipeline(
                [
                    ("tfidf", TfidfVectorizer(**shared_tfidf_kwargs)),
                    (
                        "classifier",
                        LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000, random_state=42),
                    ),
                ]
            ),
            "proba_0.5",
        ),
        (
            "SGDClassifier (log_loss, balanced, alpha=1e-5)",
            Pipeline(
                [
                    ("tfidf", TfidfVectorizer(**shared_tfidf_kwargs)),
                    (
                        "classifier",
                        SGDClassifier(loss="log_loss", alpha=1e-5, class_weight="balanced", max_iter=2000, random_state=42),
                    ),
                ]
            ),
            "proba_0.5",
        ),
        (
            "ComplementNB (alpha=0.5)",
            Pipeline(
                [
                    ("tfidf", TfidfVectorizer(**shared_tfidf_kwargs)),
                    ("classifier", ComplementNB(alpha=0.5)),
                ]
            ),
            "proba_0.5",
        ),
    ]

    model_cmp_rows = []
    for model_name, pipe, mode in model_specs:
        t0 = time.perf_counter()
        if mode != "decision_exported":
            pipe.fit(X_train, y_train)
        fit_s = time.perf_counter() - t0 if mode != "decision_exported" else 0.0

        t1 = time.perf_counter()
        if mode == "decision_exported":
            sc = pipe.decision_function(X_test)
            pr = (sc >= threshold).astype(int)
        elif mode == "decision_0":
            sc = pipe.decision_function(X_test)
            pr = (sc >= 0.0).astype(int)
        else:
            sc = pipe.predict_proba(X_test)[:, 1]
            pr = (sc >= 0.5).astype(int)
        inf_ms = (time.perf_counter() - t1) * 1000.0

        m = compute_binary_metrics(y_test, pr, sc)
        model_cmp_rows.append(
            {
                "model": model_name,
                "tn": m["tn"],
                "fp": m["fp"],
                "fn": m["fn"],
                "tp": m["tp"],
                "accuracy": round(m["accuracy"], 6),
                "fraud_precision": round(m["fraud_precision"], 6),
                "fraud_recall": round(m["fraud_recall"], 6),
                "fraud_f1": round(m["fraud_f1"], 6),
                "macro_f1": round(m["macro_f1"], 6),
                "weighted_f1": round(m["weighted_f1"], 6),
                "pr_auc_ap": round(m["pr_auc_ap"], 6) if m["pr_auc_ap"] is not None else "N/A",
                "train_seconds": round(fit_s, 3),
                "test_inference_ms": round(inf_ms, 2),
            }
        )
    with (REPORTS_DIR / "model_comparison.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(model_cmp_rows[0].keys()))
        writer.writeheader()
        writer.writerows(model_cmp_rows)
    print("[Phase 5] Saved model_comparison.csv")

    # ── PHASE 6: Real-World 25 Demonstration Cases via Real FastAPI Endpoint ──
    demo_cases = build_demo_25_cases()
    repo = _InMemoryRepo()
    cfg = Settings(
        _env_file=None,
        model_path=str(model_path),
        model_threshold_path=str(threshold_path),
        model_metadata_path=str(metadata_path),
        daily_analysis_limit=100,
    )
    app = create_app(cfg)
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=uuid4(),
        email="audit-demo@careerguard.local",
        role=UserRole.USER,
        full_name="Audit Harness",
        college=None,
        created_at=datetime.now(timezone.utc),
    )
    app.dependency_overrides[get_analysis_service] = lambda: AnalysisService(
        repo=repo,
        ml_service=ml_service,
        rules_service=RulesService(),
        settings=cfg,
        explanation_service=ExplanationService(),
    )

    demo_results = []
    with TestClient(app) as client:
        for tc in demo_cases:
            t_start = time.perf_counter()
            resp = client.post("/api/v1/analyses", json=tc["payload"])
            elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            body = resp.json()
            if resp.status_code == 201:
                ml_res = body["ml_result"]
                flags = body["red_flags"]
                expl = body["explanation"]
                demo_results.append(
                    {
                        "test_id": tc["test_id"],
                        "category": tc["category"],
                        "job_title": tc["payload"].get("job_title", ""),
                        "expected_label": tc["expected_label"],
                        "http_status": resp.status_code,
                        "ml_prediction": ml_res["label"],
                        "ml_risk_score": ml_res["ml_risk_score"],
                        "rule_flags": "; ".join(f"{f['code']}({f['severity']})" for f in flags) or "none",
                        "final_risk_level": body["risk_level"],
                        "explanation_status": expl["status"],
                        "explanation_summary": expl["summary"],
                        "execution_time_ms": elapsed_ms,
                    }
                )
            else:
                demo_results.append(
                    {
                        "test_id": tc["test_id"],
                        "category": tc["category"],
                        "job_title": tc["payload"].get("job_title", ""),
                        "expected_label": tc["expected_label"],
                        "http_status": resp.status_code,
                        "ml_prediction": "validation_error" if resp.status_code == 422 else "error",
                        "ml_risk_score": None,
                        "rule_flags": "N/A",
                        "final_risk_level": "N/A",
                        "explanation_status": "N/A",
                        "explanation_summary": json.dumps(body.get("error", {})),
                        "execution_time_ms": elapsed_ms,
                    }
                )

    (SCRATCH_DIR / "demo_25_results.json").write_text(
        json.dumps(demo_results, indent=2), encoding="utf-8"
    )
    print(f"[Phase 6] Executed {len(demo_results)} demonstration cases via POST /api/v1/analyses")

    post_hashes = {
        "final_svm_model.pkl": sha256_file(model_path),
        "decision_threshold.pkl": sha256_file(threshold_path),
    }
    assert pre_hashes == post_hashes
    print("[Integrity] SHA256 hashes unchanged:", post_hashes)


if __name__ == "__main__":
    main()
