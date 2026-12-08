-- CareerGuard AI - Resume Storage & Metadata Migration
-- Creates public.resumes table, RLS policies, and private 'user-resumes' Storage bucket policies.

-- 1. Resumes metadata table (one active resume per authenticated user)
CREATE TABLE IF NOT EXISTS public.resumes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL UNIQUE REFERENCES public.profiles(id) ON DELETE CASCADE,
    file_name varchar(255) NOT NULL,
    storage_path text NOT NULL UNIQUE,
    file_type varchar(120) NOT NULL CHECK (file_type IN ('pdf', 'docx')),
    file_size bigint NOT NULL CHECK (file_size > 0 AND file_size <= 5242880),
    extracted_text text NULL,
    extraction_status varchar(32) NOT NULL DEFAULT 'pending'
        CHECK (extraction_status IN ('pending', 'completed', 'scanned_or_empty', 'failed')),
    extraction_note text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_resumes_created_at
    ON public.resumes (created_at DESC);

DROP TRIGGER IF EXISTS trg_resumes_set_updated_at ON public.resumes;
CREATE TRIGGER trg_resumes_set_updated_at
    BEFORE UPDATE ON public.resumes
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- 2. Row Level Security for public.resumes
ALTER TABLE public.resumes ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS resumes_select_own ON public.resumes;
CREATE POLICY resumes_select_own
    ON public.resumes
    FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS resumes_insert_own ON public.resumes;
CREATE POLICY resumes_insert_own
    ON public.resumes
    FOR INSERT
    TO authenticated
    WITH CHECK (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS resumes_update_own ON public.resumes;
CREATE POLICY resumes_update_own
    ON public.resumes
    FOR UPDATE
    TO authenticated
    USING (user_id = (SELECT auth.uid()))
    WITH CHECK (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS resumes_delete_own ON public.resumes;
CREATE POLICY resumes_delete_own
    ON public.resumes
    FOR DELETE
    TO authenticated
    USING (user_id = (SELECT auth.uid()));

-- 3. Private Supabase Storage bucket 'user-resumes' and folder-scoped RLS policies
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'user-resumes',
    'user-resumes',
    false,
    5242880,
    ARRAY[
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    ]
)
ON CONFLICT (id) DO UPDATE
SET
    public = false,
    file_size_limit = 5242880,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

DROP POLICY IF EXISTS user_resumes_select_own ON storage.objects;
CREATE POLICY user_resumes_select_own
    ON storage.objects
    FOR SELECT
    TO authenticated
    USING (
        bucket_id = 'user-resumes'
        AND (storage.foldername(name))[1] = (SELECT auth.uid()::text)
    );

DROP POLICY IF EXISTS user_resumes_insert_own ON storage.objects;
CREATE POLICY user_resumes_insert_own
    ON storage.objects
    FOR INSERT
    TO authenticated
    WITH CHECK (
        bucket_id = 'user-resumes'
        AND (storage.foldername(name))[1] = (SELECT auth.uid()::text)
    );

DROP POLICY IF EXISTS user_resumes_update_own ON storage.objects;
CREATE POLICY user_resumes_update_own
    ON storage.objects
    FOR UPDATE
    TO authenticated
    USING (
        bucket_id = 'user-resumes'
        AND (storage.foldername(name))[1] = (SELECT auth.uid()::text)
    )
    WITH CHECK (
        bucket_id = 'user-resumes'
        AND (storage.foldername(name))[1] = (SELECT auth.uid()::text)
    );

DROP POLICY IF EXISTS user_resumes_delete_own ON storage.objects;
CREATE POLICY user_resumes_delete_own
    ON storage.objects
    FOR DELETE
    TO authenticated
    USING (
        bucket_id = 'user-resumes'
        AND (storage.foldername(name))[1] = (SELECT auth.uid()::text)
    );

-- Refresh PostgREST schema cache
NOTIFY pgrst, 'reload schema';
