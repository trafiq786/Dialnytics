"""Team Messages: a simple internal team channel (DialSyx-style).
Self-contained module. A problem here only affects /team-messages.
"""
import logging

from fastapi import Form, Request
from fastapi.responses import RedirectResponse

log = logging.getLogger("dialnytics.team_messages")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS public.dn_team_messages (
    id bigserial PRIMARY KEY,
    author_name text NOT NULL DEFAULT '',
    body text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_team_messages_time ON public.dn_team_messages(created_at);
ALTER TABLE public.dn_team_messages ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.dn_team_messages FROM anon, authenticated;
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
        log.exception("team_messages: could not ensure table (run migration 35)")

    @app.get("/team-messages")
    def team_messages(request: Request):
        admin = require_admin(request)
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM public.dn_team_messages ORDER BY created_at DESC LIMIT 300")
                msgs = [dict(r) for r in cur.fetchall()]
        msgs.reverse()
        return templates.TemplateResponse(request=request, name="team_messages.html", context={
            "user": admin, "msgs": msgs})

    @app.post("/team-messages/send")
    def team_send(request: Request, body: str = Form(...)):
        admin = require_admin(request)
        if body.strip():
            with db_connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO public.dn_team_messages(author_name,body) VALUES (%s,%s)",
                                (admin.get("name") or "Admin", body.strip()[:5000]))
        return RedirectResponse("/team-messages", status_code=303)

    return {"ok": True}
