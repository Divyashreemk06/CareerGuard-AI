# CareerGuard AI – Project Specification

**AI-Based Fake Job and Internship Detection System**
College mini-project · Document version 1.0

> Companion documents: [`API_CONTRACT.md`](API_CONTRACT.md) (endpoints) and [`DATABASE_SCHEMA.md`](DATABASE_SCHEMA.md) (tables).
> These three documents must stay consistent. Names of fields, enum values and error codes are defined once in the contract/schema and reused here.

---

## 1. Overview

### 1.1 Problem statement
Students and fresh graduates are frequent targets of fake job and internship postings (upfront "registration fees", requests for sensitive documents, impersonation of real companies, and so on). It is hard for a first-time applicant to judge whether a posting is genuine.

### 1.2 Solution
CareerGuard AI lets a signed-in user paste the details of a job or internship posting. The system:

1. Runs a **separately trained scikit-learn model** to estimate how likely the posting is to be fake.
2. Runs **rule-based red-flag checks** (deterministic heuristics) on the same text.
3. Combines both into a **risk level** (`low`, `medium`, `high`).
4. Asks the **Gemini API** to explain the findings in plain language and suggest safe next steps.
5. Saves the result to the user's history (Supabase) and lets the user give feedback or report the posting.

### 1.3 Objectives
- Give users a quick, understandable second opinion on a posting.
- Explain *why* a posting looks risky instead of showing only a score.
- Keep a per-user history of analyses and community-style reports.
- Collect user feedback that can be used to improve the model in future iterations.

### 1.4 Important principle: who decides what
| Component | Role | Does NOT do |
|-----------|------|-------------|
| scikit-learn model | Produces `ml_label`, `ml_risk_score`, and backward-compatible `fake_probability` (uncalibrated SVM score) | Does not write explanations |
| Rule engine | Produces `red_flags` | Does not change the ML output |
| Gemini API | Writes `explanation.summary` and `explanation.recommendations` | **Never decides or changes the verdict** |
| Backend | Combines ML + rules into `risk_level` | — |

CareerGuard AI is a decision-support tool. It does not guarantee that a posting is genuine or fake, and the UI must say so.

---

## 2. Scope

### 2.1 In scope
- Email/password authentication through Supabase Auth.
- Analysis of a single pasted posting (text fields), job or internship.
- ML prediction, rule-based red flags, Gemini explanation.
- Analysis history, detail view, deletion.
- User feedback on whether an analysis was correct.
- User reports of suspicious postings and admin review of those reports.
- Personal dashboard and a basic admin overview.
- Public model-information endpoint.

### 2.2 Out of scope (for this mini-project)
- Scraping job portals or fetching the content of a posting URL automatically.
- Image/PDF/screenshot analysis (offer letters etc.).
- Automatic retraining from feedback inside the app (retraining is done manually in Colab).
- Social login, multi-language UI, mobile app, email notifications.
- Any claim of legal verification of companies.

---

## 3. Technology Stack

| Layer | Technology | Notes |
|-------|------------|-------|
| Frontend | React + Vite | Calls FastAPI for analysis features; uses Supabase JS **only for authentication** |
| Backend | Python FastAPI | REST API under `/api/v1`, validates Supabase JWTs |
| Database / Auth | Supabase (PostgreSQL + Supabase Auth) | Backend accesses DB with the server-side service key |
| ML model | scikit-learn, trained separately in Google Colab | Exported as a single pipeline file loaded by the backend |
| LLM | Gemini API | Explanations only; called from the backend, never from the browser |

---

## 4. System Architecture

```
┌────────────────────┐   1. sign up / sign in      ┌──────────────────────┐
│  React + Vite SPA  │ ─────────────────────────▶ │  Supabase Auth        │
│  (frontend/)       │ ◀───────────────────────── │  (issues JWT)         │
└─────────┬──────────┘   2. session + access JWT   └──────────┬───────────┘
          │                                                    │ verifies JWT
          │ 3. REST calls, Authorization: Bearer <JWT>         │ (keys/JWKS)
          ▼                                                    │
┌────────────────────┐        4. read/write          ┌─────────┴────────────┐
│  FastAPI backend   │ ────────────────────────────▶ │  Supabase PostgreSQL │
│  (backend/)        │ ◀──────────────────────────── │  (tables, RLS)       │
└───┬────────────┬───┘                                └──────────────────────┘
    │            │ 6. explanation request
    │ 5. predict │ ───────────────────────────────▶  Gemini API
    ▼            ▼
┌──────────────┐ ┌──────────────┐
│ ml_models/   │ │ Rule engine  │
│ model file   │ │ (in backend) │
└──────────────┘ └──────────────┘
```

### 4.1 Authentication flow
1. The frontend uses the Supabase JS client to register, log in, log out, and reset passwords. **FastAPI has no register/login endpoints.**
2. After login, the frontend attaches the Supabase **access token** to every FastAPI request: `Authorization: Bearer <access_token>`.
3. FastAPI verifies the token signature and expiry, reads the user id from the `sub` claim, and loads the user's row in `profiles` (including `role`).
4. A database trigger creates the `profiles` row automatically when a new `auth.users` record is created.

### 4.2 Authorization model
| Role | Source | Permissions |
|------|--------|-------------|
| Public (no token) | — | `GET /api/v1/health`, `GET /api/v1/model/info` |
| `user` | `profiles.role` | Own profile, own analyses, own feedback, own reports, own dashboard |
| `admin` | `profiles.role` | Everything a user can do **plus** `/admin/*` endpoints |

- Admins are created by editing `profiles.role` directly in Supabase. No API can grant or change a role.
- A user requesting another user's resource receives `404 NOT_FOUND` (not `403`) to avoid revealing that the resource exists.
- The service key is used only by the backend. The browser only ever receives the Supabase **anon** key.
- Row Level Security (RLS) is enabled on every table as defence in depth (see `DATABASE_SCHEMA.md`).

---

## 5. Modules

### M1 – Authentication & Profile
- **Frontend:** register, login, logout, forgot/reset password (Supabase JS); profile page.
- **Backend:** JWT verification dependency, `GET /me`, `PATCH /me`.
- **Data:** `profiles`.
- **Rules:** `role` is read-only for users. Email comes from Supabase Auth.

### M2 – Posting Analysis (core)
- **Input form:** `posting_type`, `job_title`, `company_name`, `location`, `salary_text`, `contact_email`, `contact_phone`, `posting_url`, `description` (see limits in `API_CONTRACT.md`).
- **Pipeline (single request to `POST /analyses`):**
  1. Validate and normalise input.
  2. Check daily limit.
  3. Build model input text (see §6) and run the ML pipeline.
  4. Run rule engine → `red_flags`.
  5. Compute `risk_level` (see §7).
  6. Call Gemini for explanation (non-blocking for the verdict: on failure the analysis is still saved with `explanation.status = "failed"`).
  7. Save to `analyses` and `analysis_red_flags`; return the full analysis.
- **Data:** `analyses`, `analysis_red_flags`.

### M3 – ML Inference Service (backend internal module)
- Loads `ml_models/final_svm_model.pkl`, `ml_models/decision_threshold.pkl`, and `ml_models/model_metadata.json` once at application start.
- Compares raw `decision_function()` scores against the saved threshold (`-0.07895962919957555`) and exposes `predict(text) -> (label, unit_risk_score)` to M2 (returned as both `ml_risk_score` and backward-compatible `fake_probability`, with `is_calibrated_probability = false`).
- Reads `ml_models/model_metadata.json` for `model_version` and the public `/api/v1/model/info` response.
- If the model or threshold file is missing or fails to load, the app still starts, `GET /api/v1/health` reports the model as unavailable (`degraded`), and `POST /analyses` returns `503 MODEL_UNAVAILABLE`.

### M4 – Rule Engine (backend internal module)
Deterministic checks on the posting text. Each match creates one red flag. Exact patterns are defined during implementation; the codes below are fixed so that frontend, API and database agree.

| Code | Severity | Meaning |
|------|----------|---------|
| `UPFRONT_FEE_REQUESTED` | high | Asks for registration, training, kit or security deposit payment |
| `SENSITIVE_DOCUMENTS_REQUESTED` | high | Asks for Aadhaar, PAN, bank/card details or OTP before any selection process |
| `INSTANT_OFFER_NO_INTERVIEW` | high | Promises selection/offer without interview or assessment |
| `GUARANTEED_INCOME_CLAIM` | medium | Guaranteed or unrealistically high earnings for little work |
| `FREE_EMAIL_DOMAIN` | medium | Contact email uses a free provider (e.g. gmail, yahoo) while claiming to be a company |
| `MESSAGING_APP_CONTACT_ONLY` | medium | Only contact route is WhatsApp/Telegram or similar |
| `MISSING_COMPANY_INFO` | medium | Company name missing, generic, or no verifiable details |
| `SUSPICIOUS_URL` | medium | Shortened or look-alike link in `posting_url` or description |
| `URGENCY_PRESSURE` | low | "Apply within hours", "limited seats", pressure language |
| `VAGUE_DESCRIPTION` | low | Description lacks role responsibilities or requirements |

Severity values: `low`, `medium`, `high`. These are heuristics and can produce false positives; the UI must present them as "things to check", not proof.

### M5 – AI Explanation (Gemini)
- Backend sends: posting fields, ML label and probability, risk level, and red flags. **No user identity data** (name, email, user id) is sent.
- Prompt instructs Gemini to explain in simple English, not to change the verdict, and to return JSON: `{ "summary": string, "recommendations": string[] }`.
- Model name, timeout and retry count come from environment variables.
- `explanation.status` values: `pending`, `completed`, `failed`, `skipped`.
- A user can retry a failed/skipped explanation via `POST /analyses/{id}/explanation`.
- The posting text is sent to a third-party API; the UI shows a short notice about this before the first analysis.

### M6 – History
- List with pagination and filters (`risk_level`, `posting_type`, date range), detail view, delete.
- Deleting an analysis also removes its red flags and feedback.

### M7 – User Feedback
- On an analysis, the user states whether the result seemed correct (`is_correct`) with an optional comment.
- One feedback record per user per analysis (create-or-update).
- Used by admins as a signal for future manual retraining.

### M8 – Reports
- A user reports a suspicious posting (optionally linked to one of their analyses) with a `reason` and description.
- Report `status`: `pending` → `under_review` → `verified` or `rejected`.
- Users see only their own reports. Admins see and update all reports.

### M9 – Dashboard
- **User:** totals, counts by `risk_level` and `posting_type`, number of reports, five most recent analyses.
- **Admin:** user count, analysis count, analyses by `risk_level`, reports by `status`, number of feedback records marked incorrect.

### M10 – Model Information
- Public endpoint (`GET /api/v1/model/info`) returning verified metadata about the active model (version, algorithm, dataset summary, duplicate-aware evaluation split, training configuration, verified metrics, limitations, and notes). Unrecorded fields such as `trained_at`, `pr_auc`, and Colab `scikit_learn_version` are returned as `null`.

---

## 6. Machine Learning Model

### 6.1 Ground rules
- The model is trained and evaluated **outside this repository** in Google Colab (`ml/Copy_of_CareerGuard_AI_ML_Training_ipyn.ipynb`, dataset `fake_job_postings.csv` / `victor/real-or-fake-fake-jobposting-prediction`).
- Performance numbers in Section 6.4 reflect evaluating the **actual exported artifact** (`ml_models/final_svm_model.pkl`, `C=5, max_features=50000, min_df=1`) with `decision_threshold.pkl` (`-0.07895962919957555`) on the exact reconstructed duplicate-aware held-out test split (`n=3,581`, verified against notebook Cell 28 and Cell 46 outputs). Unrecorded fields (`trained_at`, explicit `sklearn.__version__` print) remain `null` and are not fabricated, earlier random-split/CV runs are excluded, and the earlier Cell 46 experiment (`C=2, max_features=30000, min_df=2`) is kept distinct for comparison.
- The model must not be re-trained or modified by the backend.

### 6.2 Artifact contract
Placed in `ml_models/`:

| File | Purpose |
|------|---------|
| `final_svm_model.pkl` | Serialized scikit-learn `Pipeline` (`TfidfVectorizer` + `LinearSVC`) exposing `decision_function()` |
| `decision_threshold.pkl` | Serialized raw decision threshold (`-0.07895962919957555`) selected via 5-fold out-of-fold F1 maximization |
| `model_metadata.json` | Verified dataset, split, configuration, evaluation metrics, and limitations (schema below) |

Reason for a single pipeline: the backend passes assembled raw text directly to `decision_function()` without duplicating vectoriser logic manually.

`model_metadata.json` core and exposed fields:

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `model_version` | string | yes | Identifier stored in `analyses.model_version` (`final-svm-tfidf-v1`) |
| `algorithm` | string | yes | Pipeline summary (`TfidfVectorizer + LinearSVC`) |
| `trained_at` | string \| null | no | ISO training date when known; `null` because it was not recorded in Colab |
| `dataset_name` | string \| null | no | `fake_job_postings.csv` |
| `dataset_source` | string \| null | no | `victor/real-or-fake-fake-jobposting-prediction` |
| `classes` | string[] | yes | `["legitimate", "fake"]` (`0` = legitimate, `1` = fake) |
| `input_fields` | string[] \| null | no | Exact 13-column input order |
| `input_format` | string | yes | Concatenation order matching §6.3 |
| `decision_threshold` | number \| null | no | Raw threshold (`-0.07895962919957555`) |
| `is_calibrated_probability` | boolean | no | `false` (`LinearSVC` margin score is uncalibrated) |
| `dataset_summary` | object \| null | no | Total, class, and duplicate-text record counts |
| `evaluation_split` | object \| null | no | Duplicate-aware `StratifiedGroupKFold` split evidence & verification |
| `training_config` | object \| null | no | Verified hyperparameters (`scikit_learn_version`: `null`) |
| `metrics` | object \| null | no | Final exported model metrics (`earlier_experiment_cell46` kept separate) |
| `limitations` | string[] \| null | no | Explicit evidence limitations |
| `notes` | string \| null | no | Evaluation and calibration notes |

### 6.3 Model input
The backend builds one text string in the exact 13-column training order (omitting missing/blank values cleanly without substituting `company_name` for `company_profile` and preserving raw HTML tokens as in training):

```
combined_text = title + company_profile + description + requirements + benefits + department + industry + function + employment_type + required_education + required_experience + salary_range + location
```

> `company_name`, `contact_email`, `contact_phone`, and `posting_url` are excluded from ML inference and used by rules/UI/persistence only.

### 6.4 Evaluation results (Final Exported Model on Reconstructed Held-Out Test Split)
| Item | Value |
|------|-------|
| Dataset | `fake_job_postings.csv` (`victor/real-or-fake-fake-jobposting-prediction`) |
| Total dataset records | `17,880` (`17,014` genuine, `866` fraudulent; `0` exact duplicate rows; `292` duplicate combined texts; `17,588` unique combined texts) |
| Duplicate-aware split | `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)` (scikit-learn `1.6.1` split reconstructed & verified via exact Cell 28/46 match): `14,299` train (`13,607` genuine / `692` fraudulent), `3,581` test (`3,407` genuine / `174` fraudulent), `0` cross-split duplicate combined texts |
| Final exported configuration | `TfidfVectorizer(max_features=50000, min_df=1, ngram_range=(1, 2), stop_words="english", sublinear_tf=True)` + `LinearSVC(C=5, class_weight="balanced", random_state=42)` |
| Decision threshold | `-0.07895962919957555` (5-fold OOF F1 maximization on training data) |
| Final model confusion matrix (`[[TN, FP], [FN, TP]]`) | `[[3397, 10], [23, 151]]` |
| Final model Accuracy | `0.9907846970120078` |
| Final model Fraud (class 1) Precision / Recall / F1 | `0.9378881988` / `0.8678160920` / `0.9014925373` |
| Final model Genuine (class 0) Precision / Recall / F1 | `0.9932748538` / `0.9970648665` / `0.9951662516` |
| Final model Macro F1 / Weighted F1 | `0.9483293945` / `0.9906146665` |
| Final model PR-AUC | `0.9490133598` via `average_precision_score(y_test, decision_function(X_test))` (`0.9489478782` trapezoidal `auc(recall, precision)`) |
| Earlier Cell 46 experiment (`C=2, max_features=30000, min_df=2`) | Confusion matrix `[[3393, 14], [21, 153]]`, Accuracy `0.9902261938`, Fraud P/R/F1 `0.9162 / 0.8793 / 0.8974`, Macro F1 `0.9461`, Weighted F1 `0.9901`, PR-AUC `null` |
| Limitations | Training date (`trained_at`) and explicit `sklearn.__version__` print are not recorded (`null`; Cell 0 `pip` lists `scikit-learn 1.6.1`); local evaluation ran under `scikit-learn 1.9.1` on reconstructed `1.6.1` split because `1.9.1` `StratifiedGroupKFold` (`PR #32540`) yields `14,304 / 3,576`; `LinearSVC` score is uncalibrated (`is_calibrated_probability: false`); earlier random-split/CV runs excluded. |

---

## 7. Risk Level Logic

Inputs: `fake_probability` (0–1) and `red_flags`.

1. **Base level from probability**, using two configurable thresholds:
   - `fake_probability < RISK_THRESHOLD_MEDIUM` → `low`
   - `RISK_THRESHOLD_MEDIUM ≤ fake_probability < RISK_THRESHOLD_HIGH` → `medium`
   - `fake_probability ≥ RISK_THRESHOLD_HIGH` → `high`
2. **Escalation by rules:**
   - If any flag has severity `high` and the base level is `low` → raise to `medium`.
   - If two or more `high` severity flags exist → raise to `high`.
3. `ml_label` is `fake` when the raw `LinearSVC.decision_function()` score is `>= -0.07895962919957555` (equivalently, when the threshold-centered logistic `ml_risk_score` / `fake_probability` is `>= 0.5`), otherwise `legitimate`.

The threshold values are **not decided here**. They are set in `.env` after the model has been evaluated on real data.

---

## 8. Functional Requirements

| ID | Requirement | Module |
|----|-------------|--------|
| FR-1 | A visitor can register, log in, log out and reset password | M1 |
| FR-2 | A logged-in user can view and update their profile | M1 |
| FR-3 | A user can submit a posting and receive ML result, risk level, red flags and explanation | M2–M5 |
| FR-4 | The system saves each analysis for the user | M2, M6 |
| FR-5 | A user can list, filter, open and delete their analyses | M6 |
| FR-6 | A user can mark an analysis as correct/incorrect with a comment | M7 |
| FR-7 | A user can retry a failed AI explanation | M5 |
| FR-8 | A user can report a suspicious posting and track its status | M8 |
| FR-9 | A user can see a personal dashboard | M9 |
| FR-10 | An admin can review reports and change their status | M8 |
| FR-11 | An admin can see system-wide statistics | M9 |
| FR-12 | Anyone can see public model information | M10 |

## 9. Non-Functional Requirements

| Area | Requirement |
|------|-------------|
| Security | JWT required on all non-public endpoints; service key and Gemini key only on the server; RLS enabled; strict CORS allow-list; no secrets in git |
| Privacy | Posting text is sent to Gemini; no user identity is sent; the user can delete their analyses |
| Performance | Model loaded once at startup; Gemini call has a timeout and must not block saving the analysis |
| Reliability | Gemini failure ⇒ analysis still saved; model missing ⇒ clear `503` and `GET /api/v1/health` reflects it |
| Limits | `DAILY_ANALYSIS_LIMIT` per user (default 20), `DAILY_REPORT_LIMIT` per user (default 10) → `429 RATE_LIMITED` |
| Validation | All input validated server-side (see contract); text sanitised before rendering in the UI |
| Usability | Responsive layout; clear loading and error states; plain-language explanations |
| Maintainability | Env-based configuration; consistent error format; versioned API (`/api/v1`) |

---

## 10. Frontend Pages (React Router)

| Route | Access | Purpose |
|-------|--------|---------|
| `/` | Public | Landing page and disclaimer |
| `/login`, `/register`, `/reset-password` | Public | Auth (Supabase JS) |
| `/dashboard` | User | Personal summary |
| `/analyze` | User | Posting submission form |
| `/analyses` | User | History list with filters |
| `/analyses/:id` | User | Analysis detail, feedback, report shortcut |
| `/reports` | User | My reports |
| `/reports/new` | User | Submit report |
| `/profile` | User | View/update profile |
| `/admin/overview` | Admin | System statistics |
| `/admin/reports` | Admin | Review and update reports |

## 11. Planned Code Layout (not created yet)

```
frontend/src/   pages/  components/  services/(api, supabase)  hooks/  context/(auth)  utils/
backend/app/    main.py  core/(config, security)  api/v1/(routers)  schemas/  services/(ml, rules, gemini, analysis)  db/  tests/
ml_models/      final_svm_model.pkl   decision_threshold.pkl   model_metadata.json
```

## 12. Configuration (names only – values never committed)

| Variable | Used by | Purpose |
|----------|---------|---------|
| `VITE_API_BASE_URL` | frontend | FastAPI base URL |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | frontend | Supabase Auth client |
| `SUPABASE_URL` | backend | Project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | backend | Server-side DB access (never exposed) |
| `SUPABASE_JWT_SECRET` / JWKS URL | backend | JWT verification (depends on project's signing-key setup) |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | backend | Explanation generation |
| `GEMINI_TIMEOUT_SECONDS` | backend | Gemini call timeout |
| `MODEL_PATH`, `MODEL_METADATA_PATH` | backend | Locations under `ml_models/` |
| `RISK_THRESHOLD_MEDIUM`, `RISK_THRESHOLD_HIGH` | backend | See §7 |
| `DAILY_ANALYSIS_LIMIT`, `DAILY_REPORT_LIMIT` | backend | Per-user rate limits |
| `CORS_ALLOWED_ORIGINS` | backend | Allowed frontend origins |

## 13. Testing Plan
- Backend: unit tests for rule engine, risk-level logic, schema validation; API tests with a mocked model and mocked Gemini.
- Frontend: component tests for the analysis form and result view; manual end-to-end walkthrough.
- Security checks: access without token, access to another user's analysis, non-admin calling `/admin/*`.

## 14. Milestones
1. Documents finalised (this step).
2. Supabase project, tables, trigger and RLS created.
3. Model trained and evaluated in Colab; artifacts (`final_svm_model.pkl`, `decision_threshold.pkl`, `model_metadata.json`) added to `ml_models/`; §6.3–6.4 updated.
4. Backend: auth, ML service, rules, Gemini, analysis endpoints.
5. Backend: history, feedback, reports, dashboard, admin.
6. Frontend: auth, analyze flow, history, reports, dashboards.
7. Testing, polish, demo and report.

## 15. Open Items
- ~~Confirm training text columns and preprocessing (§6.3).~~ Resolved: 13-column input order confirmed and aligned in backend inference and `ml_models/model_metadata.json`.
- ~~Choose `RISK_THRESHOLD_MEDIUM` / `RISK_THRESHOLD_HIGH` after evaluation.~~ Configured in backend settings (`0.40` / `0.70`).
- Decide whether email verification is mandatory in Supabase Auth settings.
- Confirm Supabase JWT verification method (JWT secret vs. JWKS) for the project.
