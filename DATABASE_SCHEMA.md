# CareerGuard AI – Database Schema

**Database:** Supabase (PostgreSQL) · Authentication: Supabase Auth
Document version 1.0

> Companion documents: [`PROJECT_SPEC.md`](PROJECT_SPEC.md) and [`API_CONTRACT.md`](API_CONTRACT.md).
> JSON field names in the API use the same `snake_case` names as the columns below wherever a field maps to a column.
> This file describes the schema only. Migration SQL will be written in the implementation phase.

---

## 1. Conventions
- Primary keys are `uuid` with default `gen_random_uuid()`, except `profiles.id` which equals `auth.users.id`.
- Timestamps are `timestamptz`, stored in UTC; `created_at` defaults to `now()`.
- `updated_at` is maintained by a trigger.
- Enumerated values are PostgreSQL enum types (section 3). Their values are identical to the strings used in the API.
- The backend accesses the database with the **service role key** and enforces ownership in queries. RLS is still enabled (section 7).

## 2. Entity Relationship Diagram

```mermaid
erDiagram
    AUTH_USERS ||--|| PROFILES : "1 to 1 (same id)"
    PROFILES ||--o{ ANALYSES : "creates"
    ANALYSES ||--o{ ANALYSIS_RED_FLAGS : "has"
    ANALYSES ||--o{ ANALYSIS_FEEDBACK : "receives"
    PROFILES ||--o{ ANALYSIS_FEEDBACK : "gives"
    PROFILES ||--o{ REPORTS : "submits"
    ANALYSES |o--o{ REPORTS : "may be linked to"
    PROFILES |o--o{ REPORTS : "reviews (admin)"
```

| Relationship | Cardinality | On delete |
|--------------|-------------|-----------|
| `auth.users` → `profiles` | 1 : 1 | CASCADE (deleting the auth user deletes the profile) |
| `profiles` → `analyses` | 1 : many | CASCADE |
| `analyses` → `analysis_red_flags` | 1 : many | CASCADE |
| `analyses` → `analysis_feedback` | 1 : many (max 1 per user) | CASCADE |
| `profiles` → `analysis_feedback` | 1 : many | CASCADE |
| `profiles` → `reports` (`user_id`) | 1 : many | CASCADE |
| `analyses` → `reports` (`analysis_id`) | 1 : many, optional | SET NULL |
| `profiles` → `reports` (`reviewed_by`) | 1 : many, optional | SET NULL |

---

## 3. Enum Types

| Enum | Values | Used by |
|------|--------|---------|
| `user_role` | `user`, `admin` | `profiles.role` |
| `posting_type` | `job`, `internship` | `analyses.posting_type` |
| `ml_label` | `legitimate`, `fake` | `analyses.ml_label` |
| `risk_level` | `low`, `medium`, `high` | `analyses.risk_level` |
| `explanation_status` | `pending`, `completed`, `failed`, `skipped` | `analyses.explanation_status` |
| `flag_severity` | `low`, `medium`, `high` | `analysis_red_flags.severity` |
| `red_flag_code` | `UPFRONT_FEE_REQUESTED`, `SENSITIVE_DOCUMENTS_REQUESTED`, `INSTANT_OFFER_NO_INTERVIEW`, `GUARANTEED_INCOME_CLAIM`, `FREE_EMAIL_DOMAIN`, `MESSAGING_APP_CONTACT_ONLY`, `MISSING_COMPANY_INFO`, `SUSPICIOUS_URL`, `URGENCY_PRESSURE`, `VAGUE_DESCRIPTION` | `analysis_red_flags.code` |
| `report_reason` | `upfront_fee`, `impersonating_company`, `fake_offer_letter`, `personal_data_theft`, `suspicious_contact`, `other` | `reports.reason` |
| `report_status` | `pending`, `under_review`, `verified`, `rejected` | `reports.status` |

---

## 4. Tables

### 4.1 `auth.users` (managed by Supabase)
Not modified by this project. Provides `id`, `email`, password hash, confirmation state. The user's email is **not** copied into `profiles`; the backend reads it from the verified JWT (`email` claim).

### 4.2 `profiles`
One row per registered user. Created automatically by a trigger on `auth.users` insert.

| Column | Type | Null | Default | Constraints / Notes |
|--------|------|------|---------|---------------------|
| `id` | uuid | NO | — | **PK**, **FK → `auth.users(id)` ON DELETE CASCADE** |
| `full_name` | varchar(100) | YES | NULL | Filled by the user in the profile page |
| `college` | varchar(150) | YES | NULL | Optional |
| `role` | user_role | NO | `'user'` | Changed only manually in Supabase; never writable via the API |
| `created_at` | timestamptz | NO | `now()` | |
| `updated_at` | timestamptz | NO | `now()` | Trigger-maintained |

### 4.3 `analyses`
One row per submitted posting analysis.

| Column | Type | Null | Default | Constraints / Notes |
|--------|------|------|---------|---------------------|
| `id` | uuid | NO | `gen_random_uuid()` | **PK** |
| `user_id` | uuid | NO | — | **FK → `profiles(id)` ON DELETE CASCADE** |
| `posting_type` | posting_type | NO | — | `job` or `internship` |
| `job_title` | varchar(200) | NO | — | |
| `company_name` | varchar(200) | YES | NULL | |
| `location` | varchar(200) | YES | NULL | |
| `salary_text` | varchar(100) | YES | NULL | Free text, e.g. "₹15,000/month" |
| `contact_email` | varchar(254) | YES | NULL | |
| `contact_phone` | varchar(30) | YES | NULL | |
| `posting_url` | text | YES | NULL | Max 2048 characters (enforced by CHECK) |
| `description` | text | NO | — | 30–10,000 characters (enforced by CHECK) |
| `ml_label` | ml_label | NO | — | Model output |
| `ml_fake_probability` | numeric(5,4) | NO | — | CHECK between 0 and 1; probability of class `fake` |
| `risk_level` | risk_level | NO | — | Computed by backend (spec §7) |
| `model_version` | varchar(100) | NO | — | Copied from `model_metadata.json` at analysis time |
| `explanation_status` | explanation_status | NO | `'pending'` | |
| `explanation_summary` | text | YES | NULL | Gemini output; NULL unless status is `completed` |
| `explanation_recommendations` | jsonb | NO | `'[]'` | JSON array of strings |
| `created_at` | timestamptz | NO | `now()` | |

### 4.4 `analysis_red_flags`
Rule-engine findings for an analysis.

| Column | Type | Null | Default | Constraints / Notes |
|--------|------|------|---------|---------------------|
| `id` | uuid | NO | `gen_random_uuid()` | **PK** |
| `analysis_id` | uuid | NO | — | **FK → `analyses(id)` ON DELETE CASCADE** |
| `code` | red_flag_code | NO | — | |
| `severity` | flag_severity | NO | — | |
| `message` | text | NO | — | Human-readable explanation of the flag |
| `evidence` | text | YES | NULL | Matched text snippet, if any (max 300 chars, CHECK) |
| `created_at` | timestamptz | NO | `now()` | |

Constraint: `UNIQUE (analysis_id, code)` – a code appears at most once per analysis.

### 4.5 `analysis_feedback`
User's opinion on whether an analysis result was correct.

| Column | Type | Null | Default | Constraints / Notes |
|--------|------|------|---------|---------------------|
| `id` | uuid | NO | `gen_random_uuid()` | **PK** |
| `analysis_id` | uuid | NO | — | **FK → `analyses(id)` ON DELETE CASCADE** |
| `user_id` | uuid | NO | — | **FK → `profiles(id)` ON DELETE CASCADE** |
| `is_correct` | boolean | NO | — | `true` = the result matched what the user found |
| `comment` | varchar(1000) | YES | NULL | |
| `created_at` | timestamptz | NO | `now()` | |
| `updated_at` | timestamptz | NO | `now()` | Trigger-maintained |

Constraint: `UNIQUE (analysis_id, user_id)` – one feedback per user per analysis (create-or-update). The backend only allows feedback by the owner of the analysis.

### 4.6 `reports`
User reports of suspicious postings.

| Column | Type | Null | Default | Constraints / Notes |
|--------|------|------|---------|---------------------|
| `id` | uuid | NO | `gen_random_uuid()` | **PK** |
| `user_id` | uuid | NO | — | **FK → `profiles(id)` ON DELETE CASCADE** (reporter) |
| `analysis_id` | uuid | YES | NULL | **FK → `analyses(id)` ON DELETE SET NULL** |
| `company_name` | varchar(200) | YES | NULL | |
| `posting_url` | text | YES | NULL | Max 2048 characters (CHECK) |
| `reason` | report_reason | NO | — | |
| `description` | text | NO | — | 10–2,000 characters (CHECK) |
| `status` | report_status | NO | `'pending'` | |
| `admin_notes` | text | YES | NULL | Max 2,000 characters (CHECK); visible to the reporter |
| `reviewed_by` | uuid | YES | NULL | **FK → `profiles(id)` ON DELETE SET NULL** (admin) |
| `reviewed_at` | timestamptz | YES | NULL | Set when status first leaves `pending` |
| `created_at` | timestamptz | NO | `now()` | |
| `updated_at` | timestamptz | NO | `now()` | Trigger-maintained |

Constraint: CHECK that at least one of `analysis_id`, `company_name`, `posting_url` is not NULL.

---

## 5. Indexes

| Table | Index | Purpose |
|-------|-------|---------|
| `analyses` | `(user_id, created_at DESC)` | History list, daily-limit count |
| `analyses` | `(user_id, risk_level)` | Filter and dashboard counts |
| `analyses` | `(user_id, posting_type)` | Filter and dashboard counts |
| `analysis_red_flags` | `(analysis_id)` | Load flags for an analysis |
| `analysis_feedback` | unique `(analysis_id, user_id)` | Enforce one feedback per user |
| `analysis_feedback` | `(is_correct)` | Admin statistics |
| `reports` | `(user_id, created_at DESC)` | "My reports" list, daily-limit count |
| `reports` | `(status, created_at DESC)` | Admin review queue |
| `reports` | `(analysis_id)` | Link lookup |

## 6. Triggers and Functions

| Name | On | Behaviour |
|------|----|-----------|
| `handle_new_user` | `auth.users` AFTER INSERT | Inserts a `profiles` row with `id = new.id` and role `user` |
| `set_updated_at` | `profiles`, `analysis_feedback`, `reports` BEFORE UPDATE | Sets `updated_at = now()` |

## 7. Row Level Security

RLS is **enabled on every table in the `public` schema**. The backend uses the service role key, which bypasses RLS, and enforces ownership in code. Policies exist so that the data stays protected even if the anon key is used directly against the database.

| Table | Policy for authenticated users | Writes from the client |
|-------|--------------------------------|------------------------|
| `profiles` | SELECT where `id = auth.uid()` | None |
| `analyses` | SELECT where `user_id = auth.uid()` | None |
| `analysis_red_flags` | SELECT where the parent analysis belongs to `auth.uid()` | None |
| `analysis_feedback` | SELECT where `user_id = auth.uid()` | None |
| `reports` | SELECT where `user_id = auth.uid()` | None |

All INSERT/UPDATE/DELETE operations go through FastAPI. No policy grants write access to the anon or authenticated roles, which also prevents a user from changing their own `role`.

## 8. Data Rules and Known Limitations
- Deleting an analysis cascades to its red flags and feedback; any report linked to it keeps existing with `analysis_id = NULL`.
- Daily limits (`DAILY_ANALYSIS_LIMIT`, `DAILY_REPORT_LIMIT`) are counted over a rolling 24 hours from `created_at`. Because analyses can be deleted, a user could delete rows to regain quota. This is accepted for a mini-project; a soft-delete column could be added later.
- `ml_fake_probability` and `model_version` are stored exactly as produced at the time, so old analyses stay interpretable after the model is replaced.
- No ML evaluation results are stored in the database; they live only in `ml_models/model_metadata.json`.

## 9. Mapping to API Resources

| Table | API resource (see `API_CONTRACT.md`) |
|-------|--------------------------------------|
| `profiles` | `GET/PATCH /me` |
| `analyses` + `analysis_red_flags` | `/analyses`, `/analyses/{id}` |
| `analysis_feedback` | `PUT /analyses/{id}/feedback` |
| `reports` | `/reports`, `/admin/reports` |
| Aggregates over the above | `/dashboard/summary`, `/admin/stats` |
