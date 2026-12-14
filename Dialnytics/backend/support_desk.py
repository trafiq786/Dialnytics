"""Support Desk: admin manages customer support tickets (DialSyx-style).

Self-contained module following the same register(app, deps) pattern as
website_orders / announcements / partners. Adds its own tables and routes;
nothing else in the app depends on it, so a problem here only affects
/support-desk.
"""
import logging
import uuid

from fastapi import Form, HTTPException, Request
from fastapi.responses import RedirectResponse

log = logging.getLogger("dialnytics.support_desk")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS public.dn_support_tickets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_email text NOT NULL DEFAULT '',
    customer_name  text NOT NULL DEFAULT '',
    subject        text NOT NULL DEFAULT '',
    priority       text NOT NULL DEFAULT 'normal',   -- low | normal | high
    status         text NOT NULL DEFAULT 'open',     -- open | pending | resolved | closed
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
"""

STATUSES = ("open", "pending", "resolved", "closed")
PRIORITIES = ("low", "normal", "high")

# A ticket is "unread" for the admin when a customer (non-"Support" author) has
# posted a reply newer than the last time the admin opened it. No literal % so it
# stays safe whether or not the surrounding query also passes %s params.
UNREAD_EXPR = ("EXISTS(SELECT 1 FROM public.dn_support_replies r WHERE r.ticket_id=t.id "
               "AND left(coalesce(r.author,''),7) <> 'Support' "
               "AND r.created_at > COALESCE(t.admin_seen_at, timestamptz 'epoch'))")


def register(app, d):
    db_connect = d["db_connect"]
    templates = d["templates"]
    require_admin = d["require_admin"]
    get_current_user = d["get_current_user"]

    # Auto-create tables (idempotent). Never crash the app if the DB refuses.
    try:
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
    except Exception:
        log.exception("support_desk: could not ensure tables (run SUPABASE_MIGRATION_34_SUPPORT.sql)")

    def _customers():
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT name, email FROM public.dialnytics_users
                               WHERE role<>'admin' AND is_active ORDER BY lower(name) LIMIT 2000""")
                return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------ list + stats
    @app.get("/support-desk")
    def support_desk(request: Request, status: str = "all"):
        admin = require_admin(request)
        status = status if status in STATUSES else "all"
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT status, COUNT(*) n FROM public.dn_support_tickets GROUP BY status""")
                counts = {r["status"]: r["n"] for r in cur.fetchall()}
                base = ("""SELECT t.*,
                            (SELECT COUNT(*) FROM public.dn_support_replies r WHERE r.ticket_id=t.id) AS replies,
                            """ + UNREAD_EXPR + """ AS unread
                          FROM public.dn_support_tickets t """)
                if status == "all":
                    cur.execute(base + " ORDER BY unread DESC, t.updated_at DESC LIMIT 500")
                else:
                    cur.execute(base + " WHERE t.status=%s ORDER BY unread DESC, t.updated_at DESC LIMIT 500", (status,))
                tickets = [dict(r) for r in cur.fetchall()]
                cur.execute("SELECT COUNT(*) n FROM public.dn_support_tickets t WHERE " + UNREAD_EXPR)
                unread_total = cur.fetchone()["n"]
        stats = {
            "open": counts.get("open", 0),
            "pending": counts.get("pending", 0),
            "resolved": counts.get("resolved", 0),
            "total": sum(counts.values()),
            "unread": unread_total,
        }
        return templates.TemplateResponse(request=request, name="support_desk.html", context={
            "user": admin, "tickets": tickets, "stats": stats, "status": status,
            "customers": _customers(), "priorities": PRIORITIES})

    @app.get("/support-desk/unread-count")
    def support_unread_count(request: Request):
        require_admin(request)
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) n FROM public.dn_support_tickets t WHERE " + UNREAD_EXPR)
                n = cur.fetchone()["n"]
        from fastapi.responses import JSONResponse
        return JSONResponse({"count": int(n)})

    # ------------------------------------------------------------------ create
    @app.post("/support-desk/new")
    def support_new(request: Request, customer_email: str = Form(""), subject: str = Form(...),
                    message: str = Form(""), priority: str = Form("normal")):
        admin = require_admin(request)
        if priority not in PRIORITIES:
            priority = "normal"
        name = ""
        email = (customer_email or "").strip().lower()
        if email:
            with db_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT name FROM public.dialnytics_users WHERE lower(email)=%s LIMIT 1", (email,))
                    row = cur.fetchone()
                    if row:
                        name = row["name"] or ""
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO public.dn_support_tickets(customer_email,customer_name,subject,priority,status)
                               VALUES (%s,%s,%s,%s,'open') RETURNING id""",
                            (email, name, subject.strip()[:300], priority))
                tid = cur.fetchone()["id"]
                if message.strip():
                    cur.execute("""INSERT INTO public.dn_support_replies(ticket_id,author,body)
                                   VALUES (%s,%s,%s)""", (tid, name or "Customer", message.strip()[:5000]))
        return RedirectResponse("/support-desk/" + str(tid), status_code=303)

    # ------------------------------------------------------------------ view
    @app.get("/support-desk/{tid}")
    def support_ticket(request: Request, tid: str):
        admin = require_admin(request)
        try:
            uuid.UUID(tid)
        except ValueError:
            raise HTTPException(404, "Ticket not found")
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM public.dn_support_tickets WHERE id=%s", (tid,))
                ticket = cur.fetchone()
                if not ticket:
                    raise HTTPException(404, "Ticket not found")
                ticket = dict(ticket)
                cur.execute("""SELECT * FROM public.dn_support_replies WHERE ticket_id=%s
                               ORDER BY created_at""", (tid,))
                replies = [dict(r) for r in cur.fetchall()]
                # opening the ticket marks it read for the admin
                cur.execute("UPDATE public.dn_support_tickets SET admin_seen_at=now() WHERE id=%s", (tid,))
        return templates.TemplateResponse(request=request, name="support_ticket.html", context={
            "user": admin, "ticket": ticket, "replies": replies, "statuses": STATUSES})

    # ------------------------------------------------------------------ reply
    @app.post("/support-desk/{tid}/reply")
    def support_reply(request: Request, tid: str, body: str = Form(...)):
        admin = require_admin(request)
        if body.strip():
            with db_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM public.dn_support_tickets WHERE id=%s", (tid,))
                    if not cur.fetchone():
                        raise HTTPException(404, "Ticket not found")
                    cur.execute("""INSERT INTO public.dn_support_replies(ticket_id,author,body)
                                   VALUES (%s,%s,%s)""", (tid, "Support · " + (admin.get("name") or "Admin"), body.strip()[:5000]))
                    cur.execute("UPDATE public.dn_support_tickets SET updated_at=now() WHERE id=%s", (tid,))
        return RedirectResponse("/support-desk/" + str(tid), status_code=303)

    # ------------------------------------------------------------------ status
    @app.post("/support-desk/{tid}/status")
    def support_status(request: Request, tid: str, status: str = Form(...)):
        require_admin(request)
        if status not in STATUSES:
            raise HTTPException(422, "Unknown status")
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_support_tickets SET status=%s, updated_at=now() WHERE id=%s",
                            (status, tid))
        return RedirectResponse("/support-desk/" + str(tid), status_code=303)

    # ================= CUSTOMER SIDE (any signed-in non-admin user) =================
    def _me(request):
        u = get_current_user(request)
        if not u:
            return None, None, None
        return u, (u.get("email") or "").strip().lower(), (u.get("name") or "Customer")

    @app.get("/support")
    def my_support(request: Request):
        u, email, name = _me(request)
        if not u:
            return RedirectResponse("/login", status_code=302)
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT t.*, (SELECT COUNT(*) FROM public.dn_support_replies r
                                 WHERE r.ticket_id=t.id) AS replies
                               FROM public.dn_support_tickets t
                               WHERE lower(t.customer_email)=%s ORDER BY t.updated_at DESC LIMIT 300""", (email,))
                tickets = [dict(r) for r in cur.fetchall()]
        return templates.TemplateResponse(request=request, name="my_support.html", context={
            "user": u, "tickets": tickets})

    @app.post("/support/new")
    def my_support_new(request: Request, subject: str = Form(...), message: str = Form(""),
                       priority: str = Form("normal")):
        u, email, name = _me(request)
        if not u:
            raise HTTPException(401, "Sign in required")
        if priority not in PRIORITIES:
            priority = "normal"
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO public.dn_support_tickets(customer_email,customer_name,subject,priority,status)
                               VALUES (%s,%s,%s,%s,'open') RETURNING id""",
                            (email, name, subject.strip()[:300], priority))
                tid = cur.fetchone()["id"]
                if message.strip():
                    cur.execute("""INSERT INTO public.dn_support_replies(ticket_id,author,body)
                                   VALUES (%s,%s,%s)""", (tid, name, message.strip()[:5000]))
        return RedirectResponse("/support/" + str(tid), status_code=303)

    @app.get("/support/{tid}")
    def my_support_ticket(request: Request, tid: str):
        u, email, name = _me(request)
        if not u:
            return RedirectResponse("/login", status_code=302)
        try:
            uuid.UUID(tid)
        except ValueError:
            raise HTTPException(404, "Ticket not found")
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM public.dn_support_tickets WHERE id=%s AND lower(customer_email)=%s", (tid, email))
                ticket = cur.fetchone()
                if not ticket:
                    raise HTTPException(404, "Ticket not found")
                ticket = dict(ticket)
                cur.execute("SELECT * FROM public.dn_support_replies WHERE ticket_id=%s ORDER BY created_at", (tid,))
                replies = [dict(r) for r in cur.fetchall()]
        return templates.TemplateResponse(request=request, name="my_support_ticket.html", context={
            "user": u, "ticket": ticket, "replies": replies})

    @app.post("/support/{tid}/reply")
    def my_support_reply(request: Request, tid: str, body: str = Form(...)):
        u, email, name = _me(request)
        if not u:
            raise HTTPException(401, "Sign in required")
        if body.strip():
            with db_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM public.dn_support_tickets WHERE id=%s AND lower(customer_email)=%s", (tid, email))
                    if not cur.fetchone():
                        raise HTTPException(404, "Ticket not found")
                    cur.execute("""INSERT INTO public.dn_support_replies(ticket_id,author,body)
                                   VALUES (%s,%s,%s)""", (tid, name, body.strip()[:5000]))
                    cur.execute("UPDATE public.dn_support_tickets SET status='open', updated_at=now() WHERE id=%s", (tid,))
        return RedirectResponse("/support/" + str(tid), status_code=303)

    return {"ok": True}
