-- CareerGuard AI - Grant table privileges on public.resumes
-- Fixes PostgreSQL 42501 "permission denied for table resumes" for backend service_role
-- while preserving strict RLS isolation for authenticated users and blocking anon access.

GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;

REVOKE ALL ON TABLE public.resumes FROM anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.resumes TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.resumes TO authenticated;

NOTIFY pgrst, 'reload schema';
