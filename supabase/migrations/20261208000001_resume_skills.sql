-- CareerGuard AI - Resume Skill Extraction Migration
-- Adds extracted_skills JSONB and skills_updated_at columns to public.resumes.

ALTER TABLE public.resumes
    ADD COLUMN IF NOT EXISTS extracted_skills jsonb NULL,
    ADD COLUMN IF NOT EXISTS skills_updated_at timestamptz NULL;
