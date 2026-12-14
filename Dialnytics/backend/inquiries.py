"""Inquiries / Lead Workspace: sales leads with pipeline stages (DialSyx-style).
Self-contained module (own tables + routes). A problem here only affects /inquiries.
"""
import logging
import uuid

from fastapi import Form, HTTPException, Request
from fastapi.responses import RedirectResponse

log = logging.getLogger("dialnytics.inquiries")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS public.dn_inquiries (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL DEFAULT '',
    company text NOT NULL DEFAULT '',
    email text NOT NULL DEFAULT '',
    phone text NOT NULL DEFAULT '',
    source text NOT NULL DEFAULT 'manual',
    stage text NOT NULL DEFAULT 'new',
    assignee text NOT NULL DEFAULT '',
    message text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.dn_inquiry_notes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    inquiry_id uuid NOT NULL REFERENCES public.dn_inquiries(id) ON DELETE CASCADE,
    author text NOT NULL DEFAULT '',
    body text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_inquiries_stage ON public.dn_inquiries(stage, created_at DESC);
ALTER TABLE public.dn_inquiries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dn_inquiry_notes ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.dn_inquiries FROM anon, authenticated;
REVOKE ALL ON public.dn_inquiry_notes FROM anon, authenticated;
"""

STAGES = ("new", "contacted", "qualified", "demo", "proposal", "won", "lost")
STAGE_LABEL = {"new": "New", "contacted": "Contacted", "qualified": "Qualified",
               "demo": "Demo Scheduled", "proposal": "Proposal Sent", "won": "Won", "lost": "Lost"}


def register(app, d):
    db_connect = d["db_connect"]
    templates = d["templates"]
    require_admin = d["require_admin"]
    try:
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
    except Exception:
        log.exception("inquiries: could not ensure tables (run migration 35)")

    @app.get("/inquiries")
    def inquiries(request: Request, stage: str = "all"):
        admin = require_admin(request)
        stage = stage if stage in STAGES else "all"
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT stage, COUNT(*) n FROM public.dn_inquiries GROUP BY stage")
                counts = {r["stage"]: r["n"] for r in cur.fetchall()}
                if stage == "all":
                    cur.execute("SELECT * FROM public.dn_inquiries ORDER BY created_at DESC LIMIT 1000")
                else:
                    cur.execute("SELECT * FROM public.dn_inquiries WHERE stage=%s ORDER BY created_at DESC LIMIT 1000", (stage,))
                rows = [dict(r) for r in cur.fetchall()]
        active = sum(v for k, v in counts.items() if k not in ("won", "lost"))
        return templates.TemplateResponse(request=request, name="inquiries.html", context={
            "user": admin, "rows": rows, "counts": counts, "stage": stage,
            "active": active, "total": sum(counts.values()),
            "stages": STAGES, "stage_label": STAGE_LABEL})

    @app.post("/inquiries/new")
    def inquiry_new(request: Request, name: str = Form(...), company: str = Form(""),
                    email: str = Form(""), phone: str = Form(""), source: str = Form("manual"),
                    message: str = Form("")):
        admin = require_admin(request)
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO public.dn_inquiries(name,company,email,phone,source,message,assignee)
                               VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                            (name.strip()[:200], company.strip()[:200], email.strip()[:200],
                             phone.strip()[:60], source.strip()[:60], message.strip()[:3000],
                             admin.get("name") or "Admin"))
                iid = cur.fetchone()["id"]
        return RedirectResponse("/inquiries/" + str(iid), status_code=303)

    @app.get("/inquiries/{iid}")
    def inquiry_detail(request: Request, iid: str):
        admin = require_admin(request)
        try:
            uuid.UUID(iid)
        except ValueError:
            raise HTTPException(404, "Lead not found")
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM public.dn_inquiries WHERE id=%s", (iid,))
                lead = cur.fetchone()
                if not lead:
                    raise HTTPException(404, "Lead not found")
                lead = dict(lead)
                cur.execute("SELECT * FROM public.dn_inquiry_notes WHERE inquiry_id=%s ORDER BY created_at DESC", (iid,))
                notes = [dict(r) for r in cur.fetchall()]
        return templates.TemplateResponse(request=request, name="inquiry_detail.html", context={
            "user": admin, "lead": lead, "notes": notes, "stages": STAGES, "stage_label": STAGE_LABEL})

    @app.post("/inquiries/{iid}/stage")
    def inquiry_stage(request: Request, iid: str, stage: str = Form(...)):
        require_admin(request)
        if stage not in STAGES:
            raise HTTPException(422, "Unknown stage")
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_inquiries SET stage=%s, updated_at=now() WHERE id=%s", (stage, iid))
        return RedirectResponse("/inquiries/" + str(iid), status_code=303)

    @app.post("/inquiries/{iid}/note")
    def inquiry_note(request: Request, iid: str, body: str = Form(...)):
        admin = require_admin(request)
        if body.strip():
            with db_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("""INSERT INTO public.dn_inquiry_notes(inquiry_id,author,body)
                                   VALUES (%s,%s,%s)""", (iid, admin.get("name") or "Admin", body.strip()[:5000]))
                    cur.execute("UPDATE public.dn_inquiries SET updated_at=now() WHERE id=%s", (iid,))
        return RedirectResponse("/inquiries/" + str(iid), status_code=303)

    return {"ok": True}
