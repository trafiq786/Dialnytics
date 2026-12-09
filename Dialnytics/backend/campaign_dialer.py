"""Campaign auto-dialer (VICIdial-style) on Twilio, per-agent progressive + AMD.

The owner uploads leads (CRM) and starts a campaign for the account. Each agent
that is "ready" sits in their own Twilio conference (camp-agent-<id>) and the
server dials ONE lead at a time for them, with Answering-Machine Detection on:

  * a real human answer  -> the lead is bridged into that agent's conference
  * voicemail / machine / fax / no-answer / busy -> dropped, next lead dialed

So each ready agent runs an independent cycle; a connected human always lands on
a free agent, and the agent never hears a voicemail. The whole thing is
event-driven off Twilio webhooks (no background loop), which suits Render.

States:  dn_campaign_agent.state = ready | dialing | on_call | offline
         dn_campaign_lead.status = pending | dialing | connected | done
                                   | machine | noanswer | failed
"""
import logging
import re

log = logging.getLogger("dialnytics.campaign")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS public.dn_campaign (
    id            bigserial PRIMARY KEY,
    account_id    uuid NOT NULL,
    owner_id      uuid,
    caller_id     text NOT NULL DEFAULT '',
    tw_account    text NOT NULL DEFAULT 'w1',
    status        text NOT NULL DEFAULT 'active',   -- active | stopped | done
    created_at    timestamptz NOT NULL DEFAULT now(),
    ended_at      timestamptz
);
CREATE INDEX IF NOT EXISTS idx_campaign_acct ON public.dn_campaign(account_id, status);

CREATE TABLE IF NOT EXISTS public.dn_campaign_lead (
    id            bigserial PRIMARY KEY,
    campaign_id   bigint NOT NULL REFERENCES public.dn_campaign(id) ON DELETE CASCADE,
    phone         text NOT NULL,
    name          text NOT NULL DEFAULT '',
    status        text NOT NULL DEFAULT 'pending',
    agent_id      uuid,
    call_sid      text NOT NULL DEFAULT '',
    answered_by   text NOT NULL DEFAULT '',
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_campaign_lead_pending ON public.dn_campaign_lead(campaign_id, status);
CREATE INDEX IF NOT EXISTS idx_campaign_lead_sid ON public.dn_campaign_lead(call_sid);

CREATE TABLE IF NOT EXISTS public.dn_campaign_agent (
    campaign_id     bigint NOT NULL REFERENCES public.dn_campaign(id) ON DELETE CASCADE,
    user_id         uuid NOT NULL,
    state           text NOT NULL DEFAULT 'offline',
    current_lead_id bigint,
    conf_name       text NOT NULL DEFAULT '',
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (campaign_id, user_id)
);
"""

D = {}


def setup(**deps):
    """deps: db(), tw(method, path, form, acct), base (PUBLIC_BASE_URL), xml_attr(s)"""
    D.update(deps)


def conf_name(agent_id):
    return "camp-agent-" + str(agent_id)


def _digits(v):
    return re.sub(r"\D", "", str(v or ""))


# ------------------------------------------------------------------ campaign
def active_campaign(account_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT * FROM public.dn_campaign
                WHERE account_id=%s AND status='active' ORDER BY id DESC LIMIT 1""", (str(account_id),))
            return cur.fetchone()


def start(account_id, owner_id, caller_id, tw_account, leads):
    """Create a campaign, snapshot the leads, and kick a dial for every ready agent.
    leads: list of (phone, name).

    The campaign row is committed FIRST, so the owner's panel flips to "running"
    within a second; the leads are then bulk-loaded with COPY in a single pass
    instead of one INSERT round-trip per lead. With a 5000-lead list that is the
    difference between ~1s and the request hanging long enough to time out. A
    per-account advisory lock makes a double-click (or a second owner) return the
    one existing campaign instead of racing to create a duplicate."""
    # tx1: get-or-create the campaign, serialized per account; commits on exit so
    # the row (and so the "active" status the UI polls) is visible immediately.
    created = False
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("dncamp:" + str(account_id),))
            cur.execute("""SELECT * FROM public.dn_campaign
                WHERE account_id=%s AND status='active' ORDER BY id DESC LIMIT 1""", (str(account_id),))
            camp = cur.fetchone()
            if not camp:
                cur.execute("""INSERT INTO public.dn_campaign(account_id, owner_id, caller_id, tw_account)
                    VALUES (%s,%s,%s,%s) RETURNING *""",
                    (str(account_id), str(owner_id), caller_id or "", tw_account or "w1"))
                camp = cur.fetchone()
                created = True
    # tx2: bulk-load the leads for a freshly created campaign (COPY = one pass).
    if created:
        with D["db"]() as conn:
            with conn.cursor() as cur:
                with cur.copy("COPY public.dn_campaign_lead (campaign_id, phone, name, status) FROM STDIN") as cp:
                    for phone, name in leads:
                        p = _digits(phone)
                        if not p:
                            continue
                        ph = phone if str(phone).startswith("+") else ("+" + p)
                        cp.write_row((camp["id"], ph, name or "", "pending"))
    # Kick any agents already marked ready for this campaign.
    for a in _agents(camp["id"], state="ready"):
        _dial_next(camp, a)
    return camp


def stop(campaign_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.dn_campaign SET status='stopped', ended_at=now() WHERE id=%s AND status='active'",
                        (campaign_id,))
            cur.execute("UPDATE public.dn_campaign_agent SET state='offline', current_lead_id=NULL WHERE campaign_id=%s",
                        (campaign_id,))
    return {"stopped": True}


# ------------------------------------------------------------------ agents
def _agents(campaign_id, state=None):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            if state:
                cur.execute("SELECT * FROM public.dn_campaign_agent WHERE campaign_id=%s AND state=%s",
                            (campaign_id, state))
            else:
                cur.execute("SELECT * FROM public.dn_campaign_agent WHERE campaign_id=%s", (campaign_id,))
            return cur.fetchall()


def _mark_ready(camp, agent_id):
    """Register an agent as ready for this campaign and kick a dial. The ON CONFLICT
    only moves offline/ready -> ready; an agent mid-cycle (dialing / on_call) keeps
    their state, so a repeated 'ready' ping (the panel self-heals by re-sending it)
    never yanks a live call or triggers a second concurrent dial."""
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO public.dn_campaign_agent(campaign_id, user_id, state, conf_name)
                VALUES (%s,%s,'ready',%s)
                ON CONFLICT (campaign_id, user_id) DO UPDATE SET
                    state = CASE WHEN public.dn_campaign_agent.state IN ('offline','ready')
                                 THEN 'ready' ELSE public.dn_campaign_agent.state END,
                    conf_name = EXCLUDED.conf_name, updated_at = now()""",
                (camp["id"], str(agent_id), conf_name(agent_id)))
    _dial_next(camp, {"user_id": str(agent_id), "campaign_id": camp["id"]})


def agent_ready(account_id, agent_id):
    """Agent's waiting-conference started (Twilio webhook). Register + dial."""
    camp = active_campaign(account_id)
    if not camp:
        return None
    _mark_ready(camp, agent_id)
    return camp


def agent_ready_now(account_id, agent_id):
    """Direct registration from the 'Go Ready' button, independent of the Twilio
    conference webhook (which can lag, or — if the agent went ready before the
    owner started the campaign — never fire for the right campaign). The agent
    panel calls this on Go Ready and, while no campaign is active yet, keeps
    re-calling it from its poll so it self-registers the moment one starts.
      * no active campaign -> {'ready': True, 'campaign': False}
      * active campaign    -> {'ready': True, 'campaign': True, 'campaign_id': ..}"""
    camp = active_campaign(account_id)
    if not camp:
        return {"ready": True, "campaign": False}
    _mark_ready(camp, agent_id)
    return {"ready": True, "campaign": True, "campaign_id": camp["id"]}


def agent_offline(agent_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE public.dn_campaign_agent SET state='offline', current_lead_id=NULL, updated_at=now()
                WHERE user_id=%s AND state<>'offline'""", (str(agent_id),))


def agent_hangup_current(agent_id):
    """Agent pressed 'Hang up & next': end the lead they are on (server-side).
    That lead's completion webhook then frees them and dials the next lead."""
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT l.call_sid, c.tw_account
                FROM public.dn_campaign_agent a
                JOIN public.dn_campaign c ON c.id=a.campaign_id
                LEFT JOIN public.dn_campaign_lead l ON l.id=a.current_lead_id
                WHERE a.user_id=%s AND a.state='on_call' ORDER BY a.updated_at DESC LIMIT 1""", (str(agent_id),))
            row = cur.fetchone()
    if row and row.get("call_sid"):
        try:
            D["tw"]("POST", "/Calls/%s.json" % row["call_sid"], {"Status": "completed"}, row.get("tw_account"))
        except Exception as exc:
            log.warning("campaign hangup failed: %s", getattr(exc, "detail", exc))
    return {"ok": True}


def agent_state(agent_id):
    """What the agent panel polls: their state + the number they are talking to."""
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.state, a.campaign_id, l.phone, l.name, l.status AS lead_status
                FROM public.dn_campaign_agent a
                LEFT JOIN public.dn_campaign_lead l ON l.id=a.current_lead_id
                WHERE a.user_id=%s ORDER BY a.updated_at DESC LIMIT 1""", (str(agent_id),))
            row = cur.fetchone()
    if not row:
        return {"state": "offline"}
    return {"state": row["state"], "campaign_id": row["campaign_id"],
            "number": row.get("phone") or "", "name": row.get("name") or "",
            "on_call": row["state"] == "on_call"}


# ------------------------------------------------------------------ dialing
def _dial_next(camp, agent):
    """Claim the next pending lead for this agent and place an AMD call."""
    if camp.get("status") not in (None, "active"):
        return
    aid = str(agent["user_id"])
    cid = camp["id"]
    with D["db"]() as conn:
        with conn.cursor() as cur:
            # Only dial if this agent is free (ready).
            cur.execute("SELECT state FROM public.dn_campaign_agent WHERE campaign_id=%s AND user_id=%s", (cid, aid))
            row = cur.fetchone()
            if not row or row["state"] != "ready":
                return
            # Claim one pending lead atomically.
            cur.execute("""UPDATE public.dn_campaign_lead SET status='dialing', agent_id=%s, updated_at=now()
                WHERE id = (SELECT id FROM public.dn_campaign_lead
                            WHERE campaign_id=%s AND status='pending'
                            ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)
                RETURNING *""", (aid, cid))
            lead = cur.fetchone()
            if not lead:
                return  # no leads left; agent stays ready
            cur.execute("""UPDATE public.dn_campaign_agent SET state='dialing', current_lead_id=%s, updated_at=now()
                WHERE campaign_id=%s AND user_id=%s""", (lead["id"], cid, aid))
    base = D["base"]
    form = {
        "From": camp["caller_id"],
        "To": lead["phone"],
        "Url": f"{base}/twilio/campaign-lead?lead={lead['id']}",
        "Method": "POST",
        "MachineDetection": "Enable",
        "MachineDetectionTimeout": "15",
        "Timeout": "30",
        "StatusCallback": f"{base}/twilio/campaign-status?lead={lead['id']}",
        "StatusCallbackEvent": "completed",
        "StatusCallbackMethod": "POST",
    }
    try:
        resp = D["tw"]("POST", "/Calls.json", form, camp.get("tw_account"))
        sid = (resp or {}).get("sid") or ""
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_campaign_lead SET call_sid=%s WHERE id=%s", (sid, lead["id"]))
    except Exception as exc:
        log.warning("campaign dial failed lead %s: %s", lead["id"], getattr(exc, "detail", exc))
        # Release the lead + agent so the cycle continues.
        _finish_lead(lead["id"], "failed")


def _lead(lead_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT l.*, c.status AS camp_status, c.account_id, c.caller_id, c.tw_account
                FROM public.dn_campaign_lead l JOIN public.dn_campaign c ON c.id=l.campaign_id
                WHERE l.id=%s""", (lead_id,))
            return cur.fetchone()


def _agent_of(campaign_id, user_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM public.dn_campaign_agent WHERE campaign_id=%s AND user_id=%s",
                        (campaign_id, str(user_id)))
            return cur.fetchone()


def _free_and_next(lead):
    """Mark the lead's agent free and dial the next lead for them (if still current)."""
    aid = lead.get("agent_id")
    if not aid:
        return
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE public.dn_campaign_agent SET state='ready', current_lead_id=NULL, updated_at=now()
                WHERE campaign_id=%s AND user_id=%s AND current_lead_id=%s AND state<>'offline'
                RETURNING user_id""", (lead["campaign_id"], str(aid), lead["id"]))
            freed = cur.fetchone()
    if freed:
        camp = {"id": lead["campaign_id"], "status": lead.get("camp_status"),
                "caller_id": lead.get("caller_id"), "tw_account": lead.get("tw_account")}
        _dial_next(camp, {"user_id": str(aid), "campaign_id": lead["campaign_id"]})


def _finish_lead(lead_id, status):
    lead = _lead(lead_id)
    if not lead:
        return
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.dn_campaign_lead SET status=%s, updated_at=now() WHERE id=%s", (status, lead_id))
    _free_and_next(lead)


# ------------------------------------------------------------------ webhooks
HUMAN = {"human"}   # only a real human answer connects; everything else is skipped


def on_lead_answer(lead_id, answered_by):
    """Twilio AMD result (the dialed call's Url). Returns a TwiML action tuple:
       ("bridge", conf_name) to connect to the agent, or ("hangup", reason)."""
    lead = _lead(lead_id)
    if not lead:
        return ("hangup", "unknown lead")
    ab = (answered_by or "").lower()
    agent = _agent_of(lead["campaign_id"], lead["agent_id"]) if lead.get("agent_id") else None
    # Must still be this agent's current lead and campaign still active.
    live = agent and agent.get("current_lead_id") == lead["id"] and lead.get("camp_status") == "active"
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.dn_campaign_lead SET answered_by=%s WHERE id=%s", (ab, lead_id))
    if ab in HUMAN and live:
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.dn_campaign_lead SET status='connected', updated_at=now() WHERE id=%s", (lead_id,))
                cur.execute("""UPDATE public.dn_campaign_agent SET state='on_call', updated_at=now()
                    WHERE campaign_id=%s AND user_id=%s""", (lead["campaign_id"], str(lead["agent_id"])))
        return ("bridge", agent["conf_name"] or conf_name(lead["agent_id"]))
    # Machine / fax / unknown / stale: drop and move this agent to the next lead.
    status = "machine" if ab.startswith("machine") or ab == "fax" else ("done" if not live else "machine")
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.dn_campaign_lead SET status=%s, updated_at=now() WHERE id=%s", (status, lead_id))
    if live:
        _free_and_next(lead)
    return ("hangup", ab or "no-amd")


def on_lead_status(lead_id, call_status):
    """Twilio Calls StatusCallback (terminal). Free the agent + dial next."""
    cs = (call_status or "").lower()
    lead = _lead(lead_id)
    if not lead:
        return
    # Only act while this lead is still the agent's current one (avoid stale double-dials).
    agent = _agent_of(lead["campaign_id"], lead["agent_id"]) if lead.get("agent_id") else None
    if not (agent and agent.get("current_lead_id") == lead["id"]):
        return
    final = {"completed": "done", "busy": "noanswer", "no-answer": "noanswer",
             "failed": "failed", "canceled": "noanswer"}.get(cs, "done")
    # A connected call that completed is 'done'; one that never connected is noanswer/failed.
    if lead["status"] == "connected":
        final = "done"
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.dn_campaign_lead SET status=%s, updated_at=now() WHERE id=%s", (final, lead_id))
    _free_and_next(lead)


# ------------------------------------------------------------------ stats
def stats(campaign_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT status, count(*) n FROM public.dn_campaign_lead
                WHERE campaign_id=%s GROUP BY status""", (campaign_id,))
            by = {r["status"]: r["n"] for r in cur.fetchall()}
            cur.execute("""SELECT state, count(*) n FROM public.dn_campaign_agent
                WHERE campaign_id=%s GROUP BY state""", (campaign_id,))
            ag = {r["state"]: r["n"] for r in cur.fetchall()}
    total = sum(by.values())
    done = by.get("done", 0) + by.get("machine", 0) + by.get("noanswer", 0) + by.get("failed", 0)
    return {"total": total, "pending": by.get("pending", 0), "dialing": by.get("dialing", 0),
            "connected": by.get("connected", 0), "done": done,
            "answered_human": by.get("connected", 0) + by.get("done", 0),
            "machine": by.get("machine", 0), "noanswer": by.get("noanswer", 0),
            "agents": ag, "by_status": by}
