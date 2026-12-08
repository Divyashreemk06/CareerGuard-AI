-- CareerGuard AI - Profile & Settings Extension Migration
-- Extends existing public.profiles table safely while preserving all existing records.

-- 1. Widen existing college column safely without duplicating it
ALTER TABLE public.profiles
    ALTER COLUMN college TYPE varchar(200);

-- 2. Extend public.profiles with Personal, Educational, Professional, and Settings columns
ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS phone_number varchar(20) NULL,
    ADD COLUMN IF NOT EXISTS date_of_birth date NULL,
    ADD COLUMN IF NOT EXISTS degree varchar(120) NULL,
    ADD COLUMN IF NOT EXISTS department varchar(120) NULL,
    ADD COLUMN IF NOT EXISTS academic_year varchar(40) NULL,
    ADD COLUMN IF NOT EXISTS semester varchar(40) NULL,
    ADD COLUMN IF NOT EXISTS usn varchar(60) NULL,
    ADD COLUMN IF NOT EXISTS graduation_year smallint NULL,
    ADD COLUMN IF NOT EXISTS career_objective text NULL,
    ADD COLUMN IF NOT EXISTS career_interests text[] NOT NULL DEFAULT '{}'::text[],
    ADD COLUMN IF NOT EXISTS technical_skills text[] NOT NULL DEFAULT '{}'::text[],
    ADD COLUMN IF NOT EXISTS programming_languages text[] NOT NULL DEFAULT '{}'::text[],
    ADD COLUMN IF NOT EXISTS specialization varchar(150) NULL,
    ADD COLUMN IF NOT EXISTS linkedin_url text NULL,
    ADD COLUMN IF NOT EXISTS github_url text NULL,
    ADD COLUMN IF NOT EXISTS portfolio_url text NULL,
    ADD COLUMN IF NOT EXISTS profile_completion smallint NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS theme_preference varchar(16) NOT NULL DEFAULT 'system',
    ADD COLUMN IF NOT EXISTS notification_preferences jsonb NOT NULL DEFAULT '{"email_notifications":false,"security_alerts":false,"resume_activity_notifications":false,"job_analysis_notifications":false,"product_updates":false}'::jsonb,
    ADD COLUMN IF NOT EXISTS resume_preferences jsonb NOT NULL DEFAULT '{"default_format":"pdf","default_visibility":"private","include_redaction_reminders":true,"highlight_missing_sections":true}'::jsonb,
    ADD COLUMN IF NOT EXISTS job_detection_preferences jsonb NOT NULL DEFAULT '{"default_risk_display":"detailed","auto_save_history":true,"job_analysis_notifications":false}'::jsonb;

-- 3. Add safe idempotent check constraints
DO $$ BEGIN
    ALTER TABLE public.profiles
        ADD CONSTRAINT profiles_graduation_year_check
        CHECK (graduation_year IS NULL OR graduation_year BETWEEN 1980 AND 2035);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.profiles
        ADD CONSTRAINT profiles_career_objective_length_check
        CHECK (career_objective IS NULL OR char_length(career_objective) <= 1000);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.profiles
        ADD CONSTRAINT profiles_linkedin_url_length_check
        CHECK (linkedin_url IS NULL OR char_length(linkedin_url) <= 2048);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.profiles
        ADD CONSTRAINT profiles_github_url_length_check
        CHECK (github_url IS NULL OR char_length(github_url) <= 2048);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.profiles
        ADD CONSTRAINT profiles_portfolio_url_length_check
        CHECK (portfolio_url IS NULL OR char_length(portfolio_url) <= 2048);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.profiles
        ADD CONSTRAINT profiles_completion_range_check
        CHECK (profile_completion BETWEEN 0 AND 100);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.profiles
        ADD CONSTRAINT profiles_theme_preference_check
        CHECK (theme_preference IN ('light', 'dark', 'system'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

-- 4. Backfill initial completion percentage for existing profiles without overwriting user data
UPDATE public.profiles
SET profile_completion = round((
    (
        (CASE WHEN NULLIF(trim(COALESCE(full_name, '')), '') IS NOT NULL THEN 1 ELSE 0 END) +
        (CASE WHEN NULLIF(trim(COALESCE(college, '')), '') IS NOT NULL THEN 1 ELSE 0 END)
    )::numeric / 17.0
) * 100.0)::smallint
WHERE profile_completion = 0;

-- 5. Keep profile_completion synchronized automatically on every insert/update
CREATE OR REPLACE FUNCTION public.compute_profile_completion_percent(p public.profiles)
RETURNS smallint
LANGUAGE plpgsql
IMMUTABLE
AS $$
DECLARE
    filled_count integer := 0;
BEGIN
    IF NULLIF(trim(COALESCE(p.full_name, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.phone_number, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF p.date_of_birth IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.college, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.degree, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.department, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.academic_year, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.semester, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.usn, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF p.graduation_year IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.career_objective, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF COALESCE(cardinality(p.career_interests), 0) > 0 THEN filled_count := filled_count + 1; END IF;
    IF COALESCE(cardinality(p.technical_skills), 0) > 0 THEN filled_count := filled_count + 1; END IF;
    IF COALESCE(cardinality(p.programming_languages), 0) > 0 THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.specialization, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.linkedin_url, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    IF NULLIF(trim(COALESCE(p.github_url, '')), '') IS NOT NULL THEN filled_count := filled_count + 1; END IF;
    RETURN round((filled_count::numeric / 17.0) * 100.0)::smallint;
END;
$$;

CREATE OR REPLACE FUNCTION public.trg_sync_profile_completion()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    NEW.profile_completion := public.compute_profile_completion_percent(NEW);
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_profiles_sync_completion ON public.profiles;
CREATE TRIGGER trg_profiles_sync_completion
    BEFORE INSERT OR UPDATE ON public.profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.trg_sync_profile_completion();

-- 6. Protect role column from non-service-role updates & allow users to update only their own profile row
CREATE OR REPLACE FUNCTION public.prevent_profile_role_escalation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    IF NEW.role IS DISTINCT FROM OLD.role AND auth.role() IN ('authenticated', 'anon') THEN
        RAISE EXCEPTION 'Only administrative service-role operations may change user roles.';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_profiles_prevent_role_escalation ON public.profiles;
CREATE TRIGGER trg_profiles_prevent_role_escalation
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.prevent_profile_role_escalation();

DROP POLICY IF EXISTS profiles_update_own ON public.profiles;
CREATE POLICY profiles_update_own
    ON public.profiles
    FOR UPDATE
    TO authenticated
    USING (id = (SELECT auth.uid()))
    WITH CHECK (id = (SELECT auth.uid()));

-- Refresh PostgREST schema cache
NOTIFY pgrst, 'reload schema';
