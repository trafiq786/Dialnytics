"""ConnexCS predictive dialer — Render-side coordinator.

Mirror of campaign_dialer.py but for the ConnexCS provider. The division of work:

  * Render (this module) owns the campaign, the leads, the agents and the PACING.
    It over-dials up to `lines` by asking ConnexCS to originate each lead.
  * ConnexCS ScriptForge (originate_api.js + lead_screen.js) does the DIALING,
    the AMD (voicemail skip) and the BRIDGE to a free agent. It reports every
    outcome to /connexcs/lead-event and claims a free agent via /connexcs/claim-agent.
  * Agents sit on the ConnexCS Webphone (their SIP extension = the bridge `dest`).

Its own tables (dn_cx_*) keep it completely separate from the Twilio dialer, so
neither can ever pick up the other's campaigns.
"""
import logging

log = logging.getLogger("connexcs_dialer")

# Injected by setup(): db() -> connection ctx, http(method,url,json)->dict,
# base url, and cfg {script_url, api_key, cli_default, secret}.
D = {}

HUMAN = {"human"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS public.dn_cx_campaign (
    id          bigserial PRIMARY KEY,
    account_id  text NOT NULL,
    owner_id    text NOT NULL,
    cli         text NOT NULL DEFAULT '',
    status      text NOT NULL DEFAULT 'active',   -- active | stopped
    lines       int  NOT NULL DEFAULT 1,
    created_at  timestamptz NOT NULL DEFAULT now(),
    ended_at    timestamptz
);
CREATE TABLE IF NOT EXISTS public.dn_cx_lead (
    id          bigserial PRIMARY KEY,
    campaign_id bigint NOT NULL REFERENCES public.dn_cx_campaign(id) ON DELETE CASCADE,
    phone       text NOT NULL,
    name        text NOT NULL DEFAULT '',
    status      text NOT NULL DEFAULT 'pending',  -- pending|dialing|connected|done|machine|noanswer|failed|dropped
    answered_by text,
    agent_id    text,
    call_uid    text,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dn_cx_lead_camp_status ON public.dn_cx_lead(campaign_id, status);
CREATE TABLE IF NOT EXISTS public.dn_cx_agent (
    campaign_id     bigint NOT NULL REFERENCES public.dn_cx_campaign(id) ON DELETE CASCADE,
    user_id         text NOT NULL,
    state           text NOT NULL DEFAULT 'offline',  -- ready | on_call | offline
    dest            text NOT NULL DEFAULT '',          -- ConnexCS SIP alias / extension to bridge to
    current_lead_id bigint,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (campaign_id, user_id)
);
"""


def setup(db, http, base, cfg):
    D["db"] = db
    D["http"] = http          # http(method, url, json_dict) -> dict
    D["base"] = base
    D["cfg"] = cfg or {}


def _digits(s):
    return "".join(ch for ch in str(s or "") if ch.isdigit())


def _lines(camp):
    try:
        n = int(camp.get("lines") or 1)
    except (TypeError, ValueError):
        n = 1
    return max(1, min(n, 50))


# ---------------------------------------------------------------- campaign
def active_campaign(account_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT * FROM public.dn_cx_campaign
                WHERE account_id=%s AND status='active' ORDER BY id DESC LIMIT 1""", (str(account_id),))
            return cur.fetchone()


def start(account_id, owner_id, cli, leads, lines=1):
    """Create a ConnexCS campaign, bulk-load leads, and start pacing."""
    created = False
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("dncx:" + str(account_id),))
            cur.execute("""SELECT * FROM public.dn_cx_campaign
                WHERE account_id=%s AND status='active' ORDER BY id DESC LIMIT 1""", (str(account_id),))
            camp = cur.fetchone()
            if not camp:
                cur.execute("""INSERT INTO public.dn_cx_campaign(account_id, owner_id, cli, lines)
                    VALUES (%s,%s,%s,%s) RETURNING *""",
                    (str(account_id), str(owner_id), cli or "", max(1, min(int(lines or 1), 50))))
                camp = cur.fetchone()
                created = True
    if created:
        with D["db"]() as conn:
            with conn.cursor() as cur:
                with cur.copy("COPY public.dn_cx_lead (campaign_id, phone, name, status) FROM STDIN") as cp:
                    for phone, name in leads:
                        p = _digits(phone)
                        if not p:
                            continue
                        ph = phone if str(phone).startswith("+") else ("+" + p)
                        cp.write_row((camp["id"], ph, name or "", "pending"))
    _pump(camp)
    return camp


def stop(campaign_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.dn_cx_campaign SET status='stopped', ended_at=now() WHERE id=%s", (campaign_id,))
            cur.execute("UPDATE public.dn_cx_agent SET state='offline', current_lead_id=NULL, updated_at=now() WHERE campaign_id=%s", (campaign_id,))


# ---------------------------------------------------------------- agents
def _mark_ready(camp, agent_id, dest):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO public.dn_cx_agent(campaign_id, user_id, state, dest)
                VALUES (%s,%s,'ready',%s)
                ON CONFLICT (campaign_id, user_id) DO UPDATE SET
                    state = CASE WHEN public.dn_cx_agent.state IN ('offline','ready') THEN 'ready'
                                 ELSE public.dn_cx_agent.state END,
                    dest = EXCLUDED.dest, updated_at = now()""",
                (camp["id"], str(agent_id), dest or ""))
    _pump(camp)


def agent_ready_now(account_id, agent_id, dest):
    camp = active_campaign(account_id)
    if not camp:
        return {"ready": True, "campaign": False}
    if not dest:
        return {"ready": False, "campaign": True, "error": "no_dest"}
    _mark_ready(camp, agent_id, dest)
    return {"ready": True, "campaign": True, "campaign_id": camp["id"]}


def agent_offline(agent_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.dn_cx_agent SET state='offline', current_lead_id=NULL, updated_at=now() WHERE user_id=%s AND state<>'offline'", (str(agent_id),))


def agent_state(agent_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.state, a.current_lead_id, l.phone AS number, l.name
                FROM public.dn_cx_agent a
                LEFT JOIN public.dn_cx_lead l ON l.id=a.current_lead_id
                WHERE a.user_id=%s ORDER BY a.updated_at DESC LIMIT 1""", (str(agent_id),))
            row = cur.fetchone()
    if not row:
        return {"state": "offline"}
    return {"state": row["state"], "on_call": row["state"] == "on_call",
            "number": row.get("number") or "", "name": row.get("name") or ""}


# ---------------------------------------------------------------- pacing
def _pump(camp):
    """Keep up to `lines` originates in flight while an agent is free and leads remain."""
    if (camp.get("status") or "active") != "active":
        return
    cid = camp["id"]
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM public.dn_cx_agent WHERE campaign_id=%s AND state='ready'", (cid,))
            free = cur.fetchone()["n"]
            cur.execute("SELECT count(*) AS n FROM public.dn_cx_lead WHERE campaign_id=%s AND status='dialing'", (cid,))
            inflight = cur.fetchone()["n"]
    if free <= 0:
        return
    want = _lines(camp) - inflight
    while want > 0:
        if not _dial_one(camp):
            break
        want -= 1


def _dial_one(camp):
    """Claim one pending lead and ask ConnexCS to originate it. Returns False when
    there are no pending leads left."""
    cid = camp["id"]
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE public.dn_cx_lead SET status='dialing', agent_id=NULL, updated_at=now()
                WHERE id = (SELECT id FROM public.dn_cx_lead
                            WHERE campaign_id=%s AND status='pending'
                            ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)
                RETURNING *""", (cid,))
            lead = cur.fetchone()
    if not lead:
        return False
    cfg = D["cfg"]
    body = {
        "apiKey": cfg.get("api_key"),
        "destination": lead["phone"],
        "cli": camp.get("cli") or cfg.get("cli_default") or "",
        "leadId": str(lead["id"]),
        "campaignId": str(cid),
    }
    try:
        resp = D["http"]("POST", cfg.get("script_url"), body) or {}
        uid = resp.get("uniqueID") or resp.get("uid") or ""
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_cx_lead SET call_uid=%s WHERE id=%s", (uid, lead["id"]))
    except Exception as exc:
        log.warning("connexcs originate failed lead %s: %s", lead["id"], getattr(exc, "detail", exc))
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_cx_lead SET status='failed', updated_at=now() WHERE id=%s", (lead["id"],))
    return True


# ---------------------------------------------------------------- ScriptForge callbacks
def _lead(lead_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT l.*, c.status AS camp_status, c.account_id, c.cli, c.lines
                FROM public.dn_cx_lead l JOIN public.dn_cx_campaign c ON c.id=l.campaign_id
                WHERE l.id=%s""", (lead_id,))
            return cur.fetchone()


def _camp_from_lead(lead):
    return {"id": lead["campaign_id"], "status": lead.get("camp_status"),
            "cli": lead.get("cli"), "lines": lead.get("lines")}


def claim_agent(account_id, campaign_id, lead_id):
    """lead_screen.js asks for a free agent when a human answers. Claim one
    atomically (longest-idle first) and return its bridge dest; mark the lead
    connected. No free agent -> mark the lead dropped (abandoned) and re-pump."""
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE public.dn_cx_agent SET state='on_call', current_lead_id=%s, updated_at=now()
                WHERE campaign_id=%s AND user_id = (
                    SELECT user_id FROM public.dn_cx_agent
                    WHERE campaign_id=%s AND state='ready'
                    ORDER BY updated_at LIMIT 1 FOR UPDATE SKIP LOCKED)
                RETURNING user_id, dest""", (lead_id, campaign_id, campaign_id))
            agent = cur.fetchone()
            if agent:
                cur.execute("UPDATE public.dn_cx_lead SET status='connected', agent_id=%s, updated_at=now() WHERE id=%s",
                            (str(agent["user_id"]), lead_id))
    if agent:
        return {"id": str(agent["user_id"]), "dest": agent["dest"]}
    # no free agent
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.dn_cx_lead SET status='dropped', updated_at=now() WHERE id=%s", (lead_id,))
    lead = _lead(lead_id)
    if lead:
        _pump(_camp_from_lead(lead))
    return None


def lead_event(lead_id, event, extra=None):
    """Outcome reported by lead_screen.js. Update the lead, free the agent when a
    bridged call ends, and keep the pipeline full."""
    lead = _lead(lead_id)
    if not lead:
        return
    ev = (event or "").lower()
    st = lead["status"]
    if ev == "machine":
        if st == "dialing":
            with D["db"]() as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE public.dn_cx_lead SET status='machine', updated_at=now() WHERE id=%s AND status='dialing'", (lead_id,))
    elif ev == "dropped":
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_cx_lead SET status='dropped', updated_at=now() WHERE id=%s", (lead_id,))
    elif ev in ("completed", "bridge_failed"):
        final = "done" if ev == "completed" else "failed"
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_cx_lead SET status=%s, updated_at=now() WHERE id=%s", (final, lead_id))
                if lead.get("agent_id"):
                    cur.execute("""UPDATE public.dn_cx_agent SET state='ready', current_lead_id=NULL, updated_at=now()
                        WHERE campaign_id=%s AND user_id=%s AND current_lead_id=%s AND state<>'offline'""",
                        (lead["campaign_id"], str(lead["agent_id"]), lead_id))
    elif ev == "answered":
        pass  # still dialing until AMD resolves
    # 'connected' is handled by claim_agent.
    if (lead.get("camp_status") or "") == "active":
        _pump(_camp_from_lead(lead))


# ---------------------------------------------------------------- stats
def stats(campaign_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, count(*) AS n FROM public.dn_cx_lead WHERE campaign_id=%s GROUP BY status", (campaign_id,))
            by = {r["status"]: r["n"] for r in cur.fetchall()}
            cur.execute("SELECT state, count(*) AS n FROM public.dn_cx_agent WHERE campaign_id=%s GROUP BY state", (campaign_id,))
            ag = {r["state"]: r["n"] for r in cur.fetchall()}
    total = sum(by.values())
    return {"total": total, "pending": by.get("pending", 0), "dialing": by.get("dialing", 0),
            "connected": by.get("connected", 0),
            "answered_human": by.get("connected", 0) + by.get("done", 0) + by.get("dropped", 0),
            "machine": by.get("machine", 0),
            "noanswer": by.get("noanswer", 0) + by.get("failed", 0),
            "dropped": by.get("dropped", 0),
            "agents": ag, "by_status": by}
