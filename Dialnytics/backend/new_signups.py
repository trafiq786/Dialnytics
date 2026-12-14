"""New Signups: public self-signup form (/get-started) + admin review board
(/new-signups), DialSyx-style. Self-contained module. A problem here only
affects these routes; it does not touch the app's existing auth or /signup.
"""
import logging
import uuid

from fastapi import Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

log = logging.getLogger("dialnytics.new_signups")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS public.dn_signups (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business text NOT NULL DEFAULT '',
    email text NOT NULL DEFAULT '',
    phone text NOT NULL DEFAULT '',
    plan text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'pending',   -- pending | approved | rejected
    notes text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_signups_status ON public.dn_signups(status, created_at DESC);
ALTER TABLE public.dn_signups ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.dn_signups FROM anon, authenticated;
"""

PUBLIC_FORM = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Get started — Dialnytics</title>
<style>
*{box-sizing:border-box}body{margin:0;font-family:Inter,system-ui,sans-serif;background:#050a18;color:#e9eff7;
display:grid;place-items:center;min-height:100vh;padding:24px}
.card{width:100%;max-width:440px;background:#0d1526;border:1px solid rgba(130,160,200,.14);border-radius:18px;padding:30px}
h1{margin:0 0 6px;font-size:22px}p.sub{margin:0 0 22px;color:#8aa0b8;font-size:14px}
label{display:block;font-size:13px;color:#8aa0b8;margin:14px 0 6px}
input{width:100%;padding:12px 14px;border:1px solid rgba(130,160,200,.18);border-radius:10px;background:#111c30;color:#e9eff7;font:inherit}
button{width:100%;margin-top:22px;padding:13px;border:0;border-radius:11px;background:linear-gradient(90deg,#38bdf8,#2f74ff);color:#fff;font:inherit;font-weight:700;cursor:pointer;font-size:15px}
.ok{text-align:center;padding:14px;background:rgba(34,197,94,.12);border:1px solid rgba(34,197,94,.3);border-radius:11px;color:#22c55e;margin-bottom:18px}
a{color:#38bdf8}
</style></head><body><div class="card">
__BODY__
</div></body></html>"""

FORM_BODY = """<h1>Start your free trial</h1><p class="sub">Tell us a bit about your business — we'll set you up.</p>
<form method="post" action="/get-started">
<label>Business name *</label><input name="business" required maxlength="200">
<label>Work email *</label><input name="email" type="email" required maxlength="200">
<label>Phone</label><input name="phone" maxlength="60">
<label>Plan you're interested in</label><input name="plan" maxlength="120" placeholder="e.g. US 1 User">
<button type="submit">Request access</button>
</form>"""

DONE_BODY = """<div class="ok">✓ Thanks! Your request is in.</div>
<h1>We'll be in touch soon</h1><p class="sub">Our team will review your signup and activate your account shortly.
You'll get an email at the address you provided.</p>"""


def register(app, d):
    db_connect = d["db_connect"]
    templates = d["templates"]
    require_admin = d["require_admin"]
    try:
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
    except Exception:
        log.exception("new_signups: could not ensure table (run migration 35)")

    # ---------------------------------------------------------- public signup
    @app.get("/get-started", response_class=HTMLResponse)
    def get_started():
        return HTMLResponse(PUBLIC_FORM.replace("__BODY__", FORM_BODY))

    @app.post("/get-started", response_class=HTMLResponse)
    def get_started_post(business: str = Form(...), email: str = Form(...),
                         phone: str = Form(""), plan: str = Form("")):
        try:
            with db_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("""INSERT INTO public.dn_signups(business,email,phone,plan)
                                   VALUES (%s,%s,%s,%s)""",
                                (business.strip()[:200], email.strip().lower()[:200],
                                 phone.strip()[:60], plan.strip()[:120]))
        except Exception:
            log.exception("new_signups: insert failed")
        return HTMLResponse(PUBLIC_FORM.replace("__BODY__", DONE_BODY))

    # ---------------------------------------------------------- admin review
    @app.get("/new-signups")
    def new_signups(request: Request, status: str = "pending"):
        admin = require_admin(request)
        status = status if status in ("pending", "approved", "rejected", "all") else "pending"
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT status, COUNT(*) n FROM public.dn_signups GROUP BY status")
                counts = {r["status"]: r["n"] for r in cur.fetchall()}
                if status == "all":
                    cur.execute("SELECT * FROM public.dn_signups ORDER BY created_at DESC LIMIT 1000")
                else:
                    cur.execute("SELECT * FROM public.dn_signups WHERE status=%s ORDER BY created_at DESC LIMIT 1000", (status,))
                rows = [dict(r) for r in cur.fetchall()]
        return templates.TemplateResponse(request=request, name="new_signups.html", context={
            "user": admin, "rows": rows, "counts": counts, "status": status})

    @app.post("/new-signups/{sid}/status")
    def signup_status(request: Request, sid: str, status: str = Form(...)):
        require_admin(request)
        if status not in ("pending", "approved", "rejected"):
            raise HTTPException(422, "Unknown status")
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_signups SET status=%s WHERE id=%s", (status, sid))
        return RedirectResponse("/new-signups", status_code=303)

    return {"ok": True}
