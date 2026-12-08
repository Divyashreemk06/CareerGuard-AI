# CareerGuard AI — Pre-Deployment Readiness Report

**Date**: 2026-12-08  
**Assessment Status**: **Ready for Controlled Deployment** (pending production environment variables, artifact provisioning, and listed non-critical hardening items)

---

## 1. Executive Summary
CareerGuard AI has passed ML runtime compatibility alignment, ML audit & optimization verification, pre-deployment rule-engine negation remediation (`TC-22`), security auditing, and regression test verification without altering trained ML model weights or decision thresholds.

- **Runtime**: `CareerGuard-AI/backend/.venv` running **Python `3.13.7`** and **`scikit-learn 1.6.1`** (aligned with artifact serialization; zero `InconsistentVersionWarning`).
- **ML Model & Threshold Integrity**:
  - `ml_models/final_svm_model.pkl` (`SHA256: D80E9E807A0665E1FA87866F1041F4EE0F6510F6DCCAA4BBB4579EA57C89537F`)
  - `ml_models/decision_threshold.pkl` (`SHA256: 64181D162C406EBA62853D72288DCD39218B1C5C9E78829529C2B6A8B926ADBA`, `-0.07895962919957555`)
- **Verified Held-Out Evaluation (`fake_job_postings.csv`, `n = 3,581`)**: Accuracy **`99.08%`** (`0.990785`), Fraud Precision **`93.79%`**, Fraud Recall **`86.78%`**, Fraud F1 **`0.9015`**, Macro F1 **`0.9483`**, PR-AUC **`0.9490`**.
- **Defect Remediated (`TC-22`)**: Fixed clause-scoped negation lookbehind in `RulesService._NEGATION_PREFIX_RE` / `_search_unnegated` (`rules_service.py`), eliminating false `UPFRONT_FEE_REQUESTED` alerts on negated fee phrasing (`"Candidates never pay any application or registration fee"`) while preserving detection of direct, multi-sentence, and comma-separated positive fee requests.

---

## 2. Verification Matrix

| Check | Scope | Latest Result |
|---|---|---|
| Backend regression (`pytest` in `.venv`) | Auth/JWT, ML inference, metadata, `TC-22` rules, analyses, resumes, notifications, chatbot, voice proxy, prod headers/docs | **154 passed, 0 failed** (`3` non-ML warnings) |
| Frontend regression (`vitest run --run`) | 15 test files (auth, profile, dashboard, analyze form, preferences, chatbot, resume upload/skills, voice UI) | **59 passed, 0 failed** |
| Production bundle (`vite build`) | React 19 + Vite 7 client build (`dist/`) | **Exited `0`**, `0` `.map` files, `0` leaked secret patterns |
| Health & Model Metadata API | `GET /api/v1/health`, `GET /api/v1/model/info` | `200 OK`, `model_loaded: true`, `final-svm-tfidf-v1` |
| Security & Hygiene Audit | CORS, JWT (`HS256`/`ES256`), RLS policies, `user-resumes` bucket, `.env` exclusion, headers | **No Critical/High blockers** (see [`security_audit_report.md`](security_audit_report.md)) |

---

## 3. Production Configuration Summary
- **Pinned runtime dependencies**: [`backend/requirements-prod.txt`](backend/requirements-prod.txt) (16 pinned packages aligned with Python `3.13.7` + `scikit-learn==1.6.1`).
- **Backend production start command** (from `CareerGuard-AI/backend/`):
  `venv/bin/uvicorn` or `.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --workers 1`
  *(Use `--workers 1` unless in-memory `pipecat_sessions`, `ChatbotService` minute limits, and `ExplanationService` daily retry state are moved to Redis.)*
- **Frontend production build**: `npm ci && npm run build` inside `CareerGuard-AI/frontend/`, serving static assets from `dist/`.
- **Environment templates updated**: [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example).

---

## 4. Remaining Risks & Required Manual Actions
1. **Replace local env settings in deployment**: Set `ENVIRONMENT=production`, strict HTTPS `CORS_ALLOWED_ORIGINS` (matching your live frontend origin), and production `VITE_API_BASE_URL` at frontend build time.
2. **Provision `.pkl` files during deploy**: `.gitignore` excludes `ml_models/*.pkl` as large binaries; ensure `final_svm_model.pkl` and `decision_threshold.pkl` are copied into the runtime container/server.
3. **Single-worker / external state**: Keep `--workers 1` or back `ChatbotService`, `ExplanationService` retries, and `pipecat_sessions` with Redis before horizontal scaling.
4. **Rate-limit coverage (medium backlog)**: Add per-user limits on `POST /resume/upload`, `POST /resume/skills/extract`, `POST /analyses/extract-document`, `POST /notifications/test`, and `POST /voice/start` after launch.
5. **Optional services**: Supply `GEMINI_API_KEY`, Resend/SMTP credentials, and a running Pipecat voice backend if those optional features are enabled in production.
