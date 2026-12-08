-- CareerGuard AI - Initial Supabase Schema Migration
-- Matches DATABASE_SCHEMA.md v1.0 and backend repository expectations.

-- 1. Enum types
DO $$ BEGIN
    CREATE TYPE public.user_role AS ENUM ('user', 'admin');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE public.posting_type AS ENUM ('job', 'internship');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE public.ml_label AS ENUM ('legitimate', 'fake');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE public.risk_level AS ENUM ('low', 'medium', 'high');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE public.explanation_status AS ENUM ('pending', 'completed', 'failed', 'skipped');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE public.flag_severity AS ENUM ('low', 'medium', 'high');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE public.red_flag_code AS ENUM (
        'UPFRONT_FEE_REQUESTED',
        'SENSITIVE_DOCUMENTS_REQUESTED',
        'INSTANT_OFFER_NO_INTERVIEW',
        'GUARANTEED_INCOME_CLAIM',
        'FREE_EMAIL_DOMAIN',
        'MESSAGING_APP_CONTACT_ONLY',
        'MISSING_COMPANY_INFO',
        'SUSPICIOUS_URL',
        'URGENCY_PRESSURE',
        'VAGUE_DESCRIPTION'
    );
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE public.report_reason AS ENUM (
        'upfront_fee',
        'impersonating_company',
        'fake_offer_letter',
        'personal_data_theft',
        'suspicious_contact',
        'other'
    );
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE public.report_status AS ENUM ('pending', 'under_review', 'verified', 'rejected');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

-- 2. Tables
CREATE TABLE IF NOT EXISTS public.profiles (
    id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    full_name varchar(100) NULL,
    college varchar(150) NULL,
    role public.user_role NOT NULL DEFAULT 'user',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.analyses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    posting_type public.posting_type NOT NULL,
    job_title varchar(200) NOT NULL,
    company_name varchar(200) NULL,
    location varchar(200) NULL,
    salary_text varchar(100) NULL,
    contact_email varchar(254) NULL,
    contact_phone varchar(30) NULL,
    posting_url text NULL CHECK (posting_url IS NULL OR char_length(posting_url) <= 2048),
    description text NOT NULL CHECK (char_length(description) BETWEEN 30 AND 10000),
    ml_label public.ml_label NOT NULL,
    ml_fake_probability numeric(5, 4) NOT NULL CHECK (ml_fake_probability >= 0 AND ml_fake_probability <= 1),
    risk_level public.risk_level NOT NULL,
    model_version varchar(100) NOT NULL,
    explanation_status public.explanation_status NOT NULL DEFAULT 'pending',
    explanation_summary text NULL,
    explanation_recommendations jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.analysis_red_flags (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id uuid NOT NULL REFERENCES public.analyses(id) ON DELETE CASCADE,
    code public.red_flag_code NOT NULL,
    severity public.flag_severity NOT NULL,
    message text NOT NULL,
    evidence text NULL CHECK (evidence IS NULL OR char_length(evidence) <= 300),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT analysis_red_flags_analysis_code_unique UNIQUE (analysis_id, code)
);

CREATE TABLE IF NOT EXISTS public.analysis_feedback (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id uuid NOT NULL REFERENCES public.analyses(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    is_correct boolean NOT NULL,
    comment varchar(1000) NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT analysis_feedback_analysis_user_unique UNIQUE (analysis_id, user_id)
);

CREATE TABLE IF NOT EXISTS public.reports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL CONSTRAINT reports_user_id_fkey REFERENCES public.profiles(id) ON DELETE CASCADE,
    analysis_id uuid NULL REFERENCES public.analyses(id) ON DELETE SET NULL,
    company_name varchar(200) NULL,
    posting_url text NULL CHECK (posting_url IS NULL OR char_length(posting_url) <= 2048),
    reason public.report_reason NOT NULL,
    description text NOT NULL CHECK (char_length(description) BETWEEN 10 AND 2000),
    status public.report_status NOT NULL DEFAULT 'pending',
    admin_notes text NULL CHECK (admin_notes IS NULL OR char_length(admin_notes) <= 2000),
    reviewed_by uuid NULL REFERENCES public.profiles(id) ON DELETE SET NULL,
    reviewed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT reports_target_not_all_null_check CHECK (
        analysis_id IS NOT NULL OR company_name IS NOT NULL OR posting_url IS NOT NULL
    )
);

-- 3. Indexes
CREATE INDEX IF NOT EXISTS idx_analyses_user_created_at
    ON public.analyses (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_analyses_user_risk_level
    ON public.analyses (user_id, risk_level);

CREATE INDEX IF NOT EXISTS idx_analyses_user_posting_type
    ON public.analyses (user_id, posting_type);

CREATE INDEX IF NOT EXISTS idx_analysis_red_flags_analysis_id
    ON public.analysis_red_flags (analysis_id);

CREATE INDEX IF NOT EXISTS idx_analysis_feedback_is_correct
    ON public.analysis_feedback (is_correct);

CREATE INDEX IF NOT EXISTS idx_reports_user_created_at
    ON public.reports (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_reports_status_created_at
    ON public.reports (status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_reports_analysis_id
    ON public.reports (analysis_id);

-- 4. Functions and triggers
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_profiles_set_updated_at ON public.profiles;
CREATE TRIGGER trg_profiles_set_updated_at
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_analysis_feedback_set_updated_at ON public.analysis_feedback;
CREATE TRIGGER trg_analysis_feedback_set_updated_at
    BEFORE UPDATE ON public.analysis_feedback
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_reports_set_updated_at ON public.reports;
CREATE TRIGGER trg_reports_set_updated_at
    BEFORE UPDATE ON public.reports
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    INSERT INTO public.profiles (id, full_name, college, role)
    VALUES (
        NEW.id,
        NULLIF(left(trim(COALESCE(NEW.raw_user_meta_data ->> 'full_name', '')), 100), ''),
        NULLIF(left(trim(COALESCE(NEW.raw_user_meta_data ->> 'college', '')), 150), ''),
        'user'
    )
    ON CONFLICT (id) DO NOTHING;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW
    EXECUTE FUNCTION public.handle_new_user();

-- Backfill profiles for any auth.users created before the trigger was installed
INSERT INTO public.profiles (id, full_name, college, role)
SELECT
    u.id,
    NULLIF(left(trim(COALESCE(u.raw_user_meta_data ->> 'full_name', '')), 100), ''),
    NULLIF(left(trim(COALESCE(u.raw_user_meta_data ->> 'college', '')), 150), ''),
    'user'::public.user_role
FROM auth.users u
ON CONFLICT (id) DO NOTHING;

-- 5. Row Level Security (read-only SELECT for authenticated users; all writes go through backend service role)
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.analysis_red_flags ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.analysis_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reports ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS profiles_select_own ON public.profiles;
CREATE POLICY profiles_select_own
    ON public.profiles
    FOR SELECT
    TO authenticated
    USING (id = (SELECT auth.uid()));

DROP POLICY IF EXISTS analyses_select_own ON public.analyses;
CREATE POLICY analyses_select_own
    ON public.analyses
    FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS analysis_red_flags_select_own ON public.analysis_red_flags;
CREATE POLICY analysis_red_flags_select_own
    ON public.analysis_red_flags
    FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.analyses a
            WHERE a.id = analysis_red_flags.analysis_id
              AND a.user_id = (SELECT auth.uid())
        )
    );

DROP POLICY IF EXISTS analysis_feedback_select_own ON public.analysis_feedback;
CREATE POLICY analysis_feedback_select_own
    ON public.analysis_feedback
    FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS reports_select_own ON public.reports;
CREATE POLICY reports_select_own
    ON public.reports
    FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid()));

-- Refresh PostgREST schema cache
NOTIFY pgrst, 'reload schema';
