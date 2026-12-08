-- CareerGuard AI - Notification History & Delivery Tracking Migration
-- Stores user notification logs, email provider delivery status, and idempotency keys.

CREATE TABLE IF NOT EXISTS public.notifications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    category varchar(64) NOT NULL CHECK (
        category IN (
            'email_notifications',
            'security_alerts',
            'resume_activity_notifications',
            'job_analysis_notifications'
        )
    ),
    channel varchar(32) NOT NULL DEFAULT 'email' CHECK (channel IN ('email', 'in_app')),
    dedupe_key varchar(180) NOT NULL,
    title varchar(200) NOT NULL,
    message text NOT NULL,
    delivery_status varchar(32) NOT NULL DEFAULT 'queued' CHECK (
        delivery_status IN ('queued', 'sent', 'failed', 'skipped')
    ),
    provider varchar(32) NULL,
    provider_message_id varchar(200) NULL,
    error_message text NULL,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    is_read boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz NULL,
    CONSTRAINT uq_notifications_user_dedupe UNIQUE (user_id, dedupe_key)
);

CREATE INDEX IF NOT EXISTS idx_notifications_user_created
    ON public.notifications (user_id, created_at DESC);

ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS notifications_select_own ON public.notifications;
CREATE POLICY notifications_select_own
    ON public.notifications
    FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid()));

DROP POLICY IF EXISTS notifications_update_own ON public.notifications;
CREATE POLICY notifications_update_own
    ON public.notifications
    FOR UPDATE
    TO authenticated
    USING (user_id = (SELECT auth.uid()))
    WITH CHECK (user_id = (SELECT auth.uid()));

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.notifications TO authenticated, service_role;
