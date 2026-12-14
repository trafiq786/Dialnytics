-- ============================================================================
-- Migration 34 — Support Desk (customer support tickets, DialSyx-style)
-- Safe + idempotent. Run once in Supabase SQL Editor. The app also auto-creates
-- these on startup, but running it here is the reliable path.
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.dn_support_tickets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_email text NOT NULL DEFAULT '',
    customer_name  text NOT NULL DEFAULT '',
    subject        text NOT NULL DEFAULT '',
    priority       text NOT NULL DEFAULT 'normal',
    status         text NOT NULL DEFAULT 'open',
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.dn_support_replies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id uuid NOT NULL REFERENCES public.dn_support_tickets(id) ON DELETE CASCADE,
    author    text NOT NULL DEFAULT '',
    body      text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.dn_support_tickets ADD COLUMN IF NOT EXISTS admin_seen_at timestamptz;
CREATE INDEX IF NOT EXISTS dn_support_tickets_status ON public.dn_support_tickets(status, created_at DESC);
CREATE INDEX IF NOT EXISTS dn_support_replies_ticket ON public.dn_support_replies(ticket_id, created_at);
ALTER TABLE public.dn_support_tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dn_support_replies ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.dn_support_tickets FROM anon, authenticated;
REVOKE ALL ON public.dn_support_replies FROM anon, authenticated;
