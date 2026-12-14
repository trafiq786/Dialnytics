"""Demo Accounts: timed-trial tracking board (DialSyx-style).
Self-contained module. Tracks demo/trial prospects, their trial end and status.
Creating the actual login is done from the existing Create User flow; this board
manages the trial lifecycle. A problem here only affects /demo-accounts.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Form, HTTPException, Request
from fastapi.responses import RedirectResponse

log = logging.getLogger("dialnytics.demo_accounts")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS public.dn_demo_accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business text NOT NULL DEFAULT '',
    email text NOT NULL DEFAULT '',
    plan text NOT NULL DEFAULT 'Free trial',
    agents int NOT NULL DEFAULT 0,
    trial_ends timestamptz,
    status text NOT NULL DEFAULT 'active',   -- active | expired | disabled
    notes text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_demo_accounts_status ON public.dn_demo_accounts(status, trial_ends);
ALTER TABLE public.dn_demo_accounts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.dn_demo_accounts FROM anon, authenticated;
"""


def register(app, d):
    db_connect = d["db_connect"]
    templates = d["templates"]
    require_admin = d["require_admin"]
    try:
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
    except Exception:
        log.exception("demo_accounts: could not ensure table (run migration 35)")

    def _unit_hours(unit):
        return {"minutes": 1 / 60, "hours": 1, "days": 24}.get(unit, 1)

    @app.get("/demo-accounts")
    def demo_accounts(request: Request):
        admin = require_admin(request)
        now = datetime.now(timezone.utc)
        with db_connect() as conn:
            with conn.cursor() as cur:
                # auto-expire past-due active trials
                cur.execute("""UPDATE public.dn_demo_accounts SET status='expired'
                               WHERE status='active' AND trial_ends IS NOT NULL AND trial_ends < now()""")
                cur.execute("SELECT * FROM public.dn_demo_accounts ORDER BY created_at DESC LIMIT 1000")
                rows = [dict(r) for r in cur.fetchall()]
        active = [r for r in rows if r["status"] == "active"]
        soon = [r for r in active if r["trial_ends"] and r["trial_ends"] <= now + timedelta(minutes=30)]
        expired = [r for r in rows if r["status"] in ("expired", "disabled")]
        return templates.TemplateResponse(request=request, name="demo_accounts.html", context={
            "user": admin, "rows": rows, "now": now,
            "stats": {"total": len(rows), "active": len(active), "soon": len(soon), "expired": len(expired)}})

    @app.post("/demo-accounts/new")
    def demo_new(request: Request, business: str = Form(...), email: str = Form(""),
                 plan: str = Form("Free trial"), duration: int = Form(2), unit: str = Form("hours"),
                 notes: str = Form("")):
        require_admin(request)
        hours = max(0.0, float(duration)) * _unit_hours(unit)
        ends = datetime.now(timezone.utc) + timedelta(hours=hours)
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO public.dn_demo_accounts(business,email,plan,trial_ends,notes)
                               VALUES (%s,%s,%s,%s,%s)""",
                            (business.strip()[:200], email.strip()[:200], plan.strip()[:120], ends, notes.strip()[:2000]))
        return RedirectResponse("/demo-accounts", status_code=303)

    @app.post("/demo-accounts/{did}/extend")
    def demo_extend(request: Request, did: str, days: int = Form(7)):
        require_admin(request)
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""UPDATE public.dn_demo_accounts
                               SET trial_ends = GREATEST(COALESCE(trial_ends, now()), now()) + (%s || ' days')::interval,
                                   status='active'
                               WHERE id=%s""", (int(days), did))
        return RedirectResponse("/demo-accounts", status_code=303)

    @app.post("/demo-accounts/{did}/status")
    def demo_status(request: Request, did: str, status: str = Form(...)):
        require_admin(request)
        if status not in ("active", "expired", "disabled"):
            raise HTTPException(422, "Unknown status")
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_demo_accounts SET status=%s WHERE id=%s", (status, did))
        return RedirectResponse("/demo-accounts", status_code=303)

    return {"ok": True}
