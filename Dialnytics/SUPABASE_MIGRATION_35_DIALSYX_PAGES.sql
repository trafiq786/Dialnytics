-- ============================================================================
-- Migration 35 — DialSyx pages: Inquiries, Team Messages, Demo Accounts, New Signups
-- Safe + idempotent. Run once in Supabase SQL Editor. The app also auto-creates
-- these on startup, but running it here is the reliable path.
-- ============================================================================

-- Inquiries / Lead Workspace
CREATE TABLE IF NOT EXISTS public.dn_inquiries (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL DEFAULT '', company text NOT NULL DEFAULT '',
    email text NOT NULL DEFAULT '', phone text NOT NULL DEFAULT '',
    source text NOT NULL DEFAULT 'manual', stage text NOT NULL DEFAULT 'new',
    assignee text NOT NULL DEFAULT '', message text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.dn_inquiry_notes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    inquiry_id uuid NOT NULL REFERENCES public.dn_inquiries(id) ON DELETE CASCADE,
    author text NOT NULL DEFAULT '', body text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_inquiries_stage ON public.dn_inquiries(stage, created_at DESC);

-- Team Messages
CREATE TABLE IF NOT EXISTS public.dn_team_messages (
    id bigserial PRIMARY KEY, author_name text NOT NULL DEFAULT '',
    body text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_team_messages_time ON public.dn_team_messages(created_at);

-- Demo Accounts
CREATE TABLE IF NOT EXISTS public.dn_demo_accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business text NOT NULL DEFAULT '', email text NOT NULL DEFAULT '',
    plan text NOT NULL DEFAULT 'Free trial', agents int NOT NULL DEFAULT 0,
    trial_ends timestamptz, status text NOT NULL DEFAULT 'active',
    notes text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_demo_accounts_status ON public.dn_demo_accounts(status, trial_ends);

-- New Signups
CREATE TABLE IF NOT EXISTS public.dn_signups (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business text NOT NULL DEFAULT '', email text NOT NULL DEFAULT '',
    phone text NOT NULL DEFAULT '', plan text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'pending', notes text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_signups_status ON public.dn_signups(status, created_at DESC);

-- Lock down (service-role / app only)
ALTER TABLE public.dn_inquiries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dn_inquiry_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dn_team_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dn_demo_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dn_signups ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.dn_inquiries, public.dn_inquiry_notes, public.dn_team_messages,
    public.dn_demo_accounts, public.dn_signups FROM anon, authenticated;
