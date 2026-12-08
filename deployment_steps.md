# CareerGuard AI — Production Deployment Steps

Follow these steps in order when deploying CareerGuard AI. **Do not retrain or overwrite `final_svm_model.pkl` or `decision_threshold.pkl`.**

---

## 1. Supabase Database & Auth Preparation
1. Create a fresh PostgreSQL backup / snapshot in Supabase.
2. Apply all SQL migrations in `CareerGuard-AI/supabase/migrations/` in chronological order (`20261202000001` through `20261208000002`).
3. Confirm `storage.buckets` contains `'user-resumes'` with `public = false` and `5242880` byte cap.
4. In Supabase Dashboard → Authentication → URL Configuration, set Site URL and Redirect URLs to your production frontend origin (`https://app.yourdomain.com`, `/login`, `/reset-password`).

---

## 2. Backend Deployment (`CareerGuard-AI/backend`, Python 3.13)
1. Provision ML artifacts in `CareerGuard-AI/ml_models/`:
   - `final_svm_model.pkl` (`SHA256: D80E9E807A0665E1FA87866F1041F4EE0F6510F6DCCAA4BBB4579EA57C89537F`)
   - `decision_threshold.pkl` (`SHA256: 64181D162C406EBA62853D72288DCD39218B1C5C9E78829529C2B6A8B926ADBA`)
   - `model_metadata.json`
2. Create a Python `3.13` virtual environment and install pinned production dependencies:
   ```bash
   python3.13 -m venv .venv
   .venv/bin/pip install --no-cache-dir -r requirements-prod.txt
   ```
   *(On Windows PowerShell: `.venv\Scripts\pip.exe install -r requirements-prod.txt`)*
3. Set production environment variables per [`production_environment_checklist.md`](production_environment_checklist.md), ensuring:
   - `ENVIRONMENT=production`
   - `CORS_ALLOWED_ORIGINS=https://app.yourdomain.com`
4. Start the backend server behind a TLS-terminating reverse proxy (Nginx/Caddy/Cloud LB with `>= 6 MB` max upload body for 5 MB resumes):
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
   ```
   *(Or deploy via Docker using `backend/Dockerfile` with build context `.` and `render.yaml`.)*

---

## 2B. Voice Service Deployment (`CareerGuard-AI/voice-service`, Optional)
1. Deploy `voice-service/Dockerfile` as a separate Render Docker Web Service with `healthCheckPath: /health`.
2. Set `ENVIRONMENT=production`, `GOOGLE_API_KEY`, `VOICE_SERVICE_AUTH_TOKEN` (matching `PIPECAT_AUTH_TOKEN` on the backend), and `PIPECAT_ICE_SERVERS` (JSON STUN/TURN relay config — required because Render Web Services do not expose arbitrary UDP ports and private networking only covers HTTP signaling, not browser-to-Pipecat WebRTC media).

---

## 3. Frontend Build & Static Hosting (`CareerGuard-AI/frontend`)
1. Provide production build environment variables (`VITE_API_BASE_URL=https://api.yourdomain.com/api/v1`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`).
2. Build static assets:
   ```bash
   npm ci
   npm run build
   ```
3. Deploy `CareerGuard-AI/frontend/dist/` to your HTTPS static host / CDN with SPA fallback routing to `index.html`.

---

## 4. Post-Deploy Smoke Verification
1. Verify `GET https://api.yourdomain.com/api/v1/health` returns `200 OK` with `{"status": "ok", "model_loaded": true}`.
2. Verify `GET https://api.yourdomain.com/api/v1/model/info` returns `200 OK` with `model_version: "final-svm-tfidf-v1"`.
3. Verify `GET https://api.yourdomain.com/docs` and `/openapi.json` return `404 Not Found` (`ENVIRONMENT=production` active).
4. Verify security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`) and strict CORS behavior from `https://app.yourdomain.com`.
5. Sign in through the production frontend and test one posting analysis, history retrieval, and resume upload/download cycle.
