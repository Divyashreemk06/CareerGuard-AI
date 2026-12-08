# CareerGuard AI — Production Security Audit Report

**Audit Date**: 2026-12-08  
**Scope**: FastAPI backend, Supabase Auth/JWT/RLS/Storage, React/Vite frontend, and Git/build hygiene.  
*(No credential values were logged or exposed during this audit.)*

---

## 1. Audited Controls & Verified Status

| Control | Inspected Implementation | Status |
|---|---|---|
| **JWT Verification & Signing** | `backend/app/core/security.py` | **Verified Passed**: Rejects `alg=none` and unsupported algorithms; allows only `HS256` (`SUPABASE_JWT_SECRET`) and `ES256` (`JWKS` with `kid` + signing algorithm match); enforces `sub`, `exp`, `iss`, `aud="authenticated"`. |
| **Endpoint Auth & RBAC** | `backend/app/api/v1/*.py`, `security.py` | **Verified Passed**: Only `/api/v1/health` and `/api/v1/model/info` are public; all user routes require `get_current_user`; `/admin/*` requires `require_admin`; resource lookups scope by `user_id` (`404` on foreign resources). |
| **Supabase RLS & Privileges** | `supabase/migrations/*.sql` | **Verified Passed**: RLS enabled on `profiles`, `analyses`, `analysis_red_flags`, `analysis_feedback`, `reports`, `resumes`, and `notifications` (`auth.uid()` isolation; writes mediated by backend service-role client). |
| **Private Storage Access** | `20261204000002_resumes_and_storage.sql`, `resume_service.py`, `resume.py` | **Verified Passed**: `user-resumes` bucket configured with `public = false`, `5 MB` cap, PDF/DOCX MIME restriction, per-user path prefix (`{user_id}/`), filename sanitization, magic-byte & ZIP-bomb (`50 MB` uncompressed) validation, and `X-Content-Type-Options: nosniff` + `Cache-Control: no-store` on downloads. |
| **CORS Configuration** | `main.py`, `config.py`, `.env` | **Passed with Prod Action**: Explicit origin allow-list (`cors_origins_list`) with `allow_credentials=True` and restricted headers `["Authorization", "Content-Type"]`. Local `.env` uses `http://localhost:5173`; must switch to production HTTPS domain. |
| **Debug & Error Handling** | `main.py`, `exceptions.py` | **Hardened & Verified**: `FastAPI` `debug` defaults to `False`; `/docs`, `/redoc`, `/openapi.json` disabled when `ENVIRONMENT=production`; `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` added to all responses; unhandled exceptions return sanitized `INTERNAL_ERROR` without stack traces. |
| **Secrets & Bundle Hygiene** | `.gitignore`, `frontend/src`, `frontend/dist`, `backend/.env` | **Verified Passed**: `.env`, `.env.*`, `.env.local` excluded by `.gitignore`; `frontend/.env.local` holds only `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`; `frontend/dist/` contains `0` `.map` files and `0` `service_role` or `eyJhbGci` token matches. |
| **Frontend XSS & Links** | `frontend/src/` | **Verified Passed**: `0` instances of `dangerouslySetInnerHTML`, `innerHTML`, `eval`, or `document.write`; chatbot route links filtered via `ALLOWED_CHATBOT_ROUTES`; external URLs restricted to `http://`/`https://` by backend Pydantic schemas and rendered with `rel="noopener noreferrer"`. |

---

## 2. Findings Grouped by Severity

- **Critical**: None found.
- **High**: None found in source code. *(Ensure `backend/.env` is never committed and production secrets are rotated/managed in host secret storage.)*
- **Medium**:
  1. **Unrate-limited endpoints**: `POST /resume/upload`, `POST /resume/skills/extract` (triggers optional Gemini API call), `POST /analyses/extract-document`, `POST /notifications/test`, and `POST /voice/start` lack per-user rate limits (unlike `/analyses`, `/reports`, `/chatbot/query`, and explanation retries).
  2. **Per-process in-memory stores**: `ChatbotService` minute rate limits, `ExplanationService` daily retry tracker, and `app.state.pipecat_sessions` (unbounded dict) live in process memory and do not share across multi-worker processes.
  3. **CORS wildcard guard**: While `allow_credentials=True` is set, `Settings` does not explicitly raise an error if an operator sets `CORS_ALLOWED_ORIGINS=*`.
  4. **Browser `localStorage` session token**: `@supabase/supabase-js` stores the session JWT in `localStorage` (standard SPA model), making strict XSS hygiene mandatory on any future UI additions.
- **Low**:
  1. **Duplicate OpenAPI operation ID warning in dev**: `voice_signaling` (`POST`, `PATCH`) emits a FastAPI `UserWarning` when `/openapi.json` is built in development mode (suppressed in production because `/openapi.json` is disabled).
  2. **Runtime infra unverified in local test pass**: Live reverse-proxy TLS termination, HSTS headers, ingress request size limits, and live Supabase dashboard Auth redirect allow-lists must be verified during deployment cutover.
