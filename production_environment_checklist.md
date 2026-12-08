# CareerGuard AI — Production Environment Checklist

Never commit `.env`, `.env.local`, or secret values to version control. Configure these values in your deployment platform's secret manager / CI environment.

---

## 1. Backend Environment Variables (`CareerGuard-AI/backend`)
Reference template: [`backend/.env.example`](backend/.env.example)

| Variable | Required in Prod | Recommended Production Value / Guidance |
|---|---|---|
| `APP_NAME` | Optional | `CareerGuard AI API` |
| `APP_VERSION` | Optional | `1.0.0` |
| `ENVIRONMENT` | **Yes** | **`production`** (disables `/docs`, `/redoc`, `/openapi.json`) |
| `API_V1_PREFIX` | Optional | `/api/v1` |
| `CORS_ALLOWED_ORIGINS` | **Yes** | Exact HTTPS frontend origin(s), e.g. `https://app.yourdomain.com` (never `*`) |
| `SUPABASE_URL` | **Yes** | `https://<project-ref>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | **Yes** | Server-side Supabase service-role secret (backend only; never expose to frontend) |
| `SUPABASE_JWT_SECRET` | Recommended (`HS256`) | Supabase JWT secret if legacy `HS256` tokens are issued |
| `SUPABASE_JWKS_URL` | Recommended (`ES256`) | Defaults to `${SUPABASE_URL}/auth/v1/.well-known/jwks.json` if omitted |
| `MODEL_PATH` | **Yes** | `../ml_models/final_svm_model.pkl` (or absolute path inside container) |
| `MODEL_THRESHOLD_PATH` | **Yes** | `../ml_models/decision_threshold.pkl` |
| `MODEL_METADATA_PATH` | **Yes** | `../ml_models/model_metadata.json` |
| `RISK_THRESHOLD_MEDIUM` | Optional | `0.40` |
| `RISK_THRESHOLD_HIGH` | Optional | `0.70` |
| `DAILY_ANALYSIS_LIMIT` | Optional | `20` |
| `DAILY_REPORT_LIMIT` | Optional | `10` |
| `EXPLANATION_RETRY_LIMIT` | Optional | `5` |
| `CHATBOT_RATE_LIMIT_PER_MINUTE` | Optional | `30` |
| `RESUME_BUCKET_NAME` | Optional | `user-resumes` (must remain private `public = false`) |
| `RESUME_MAX_SIZE_BYTES` | Optional | `5242880` (`5 MB`) |
| `PIPECAT_BASE_URL` | Optional (Voice) | Internal HTTPS/HTTP URL of `careerguard-voice` service |
| `PIPECAT_AUTH_TOKEN` | **Yes** (if Voice enabled) | Shared secret matching `VOICE_SERVICE_AUTH_TOKEN` on `careerguard-voice` (fail-closed in prod) |
| `GEMINI_API_KEY` | Optional | Gemini API key for resume skill enhancement (omit if disabled) |
| `GEMINI_MODEL` | Optional | `gemini-2.5-flash` |
| `NOTIFICATION_FROM_EMAIL` | Optional | Verified sender address if email notifications are enabled |
| `RESEND_API_KEY` / `SMTP_*` | Optional | Configure either Resend OR SMTP + `NOTIFICATION_FROM_EMAIL` |

---

## 2. Frontend Build Environment Variables (`CareerGuard-AI/frontend`)
Reference template: [`frontend/.env.example`](frontend/.env.example)

| Variable | Required at Build Time | Production Guidance |
|---|---|---|
| `VITE_API_BASE_URL` | **Yes** | Production HTTPS backend URL + `/api/v1` (e.g. `https://api.yourdomain.com/api/v1`) |
| `VITE_SUPABASE_URL` | **Yes** | `https://<project-ref>.supabase.co` |
| `VITE_SUPABASE_ANON_KEY` | **Yes** | Public Supabase **anon / publishable** key only (**never** `service_role`) |

---

## 3. Supabase Database Migrations & Backup Checklist
Apply in exact chronological order from `CareerGuard-AI/supabase/migrations/`:
1. `20261202000001_initial_schema.sql`
2. `20261204000001_profile_and_settings.sql`
3. `20261204000002_resumes_and_storage.sql`
4. `20261204000003_grant_resumes_privileges.sql`
5. `20261204000004_signup_profile_metadata.sql`
6. `20261208000001_resume_skills.sql`
7. `20261208000002_notifications.sql`

### Pre-Migration & Backup Checks
- [ ] Take a Supabase PostgreSQL snapshot / `pg_dump` backup before applying migrations in production.
- [ ] Verify `storage.buckets` entry `'user-resumes'` has `public = false` and `file_size_limit = 5242880`.
- [ ] Verify RLS is enabled on `profiles`, `analyses`, `analysis_red_flags`, `analysis_feedback`, `reports`, `resumes`, `notifications`, and `storage.objects`.
- [ ] Verify `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and Supabase Auth redirect URLs (`https://app.yourdomain.com/login`, `/reset-password`) match production domains.
