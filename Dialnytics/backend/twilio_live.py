"""Live call listening for supervisors on Twilio lines.

Telnyx keeps both call legs server-side, so it can move a running call into a
conference at any time (see live_listen.py). Twilio outgoing calls are placed
from the browser as a plain ``<Dial><Number>`` and the server controls nothing,
so there is nothing to move. To make coaching/whisper possible on Twilio the
agent's call has to START as a conference. That only happens for agents whose
"Live listening" toggle is on (dialnytics_users.live_route); every other Twilio
agent keeps the ordinary direct-dial path untouched.

Flow for a live-route Twilio agent:
  1. /twilio/voice returns ``<Dial><Conference>dnc-xxxx</Conference></Dial>`` and
     records the call in public.live_legs (agent_leg = agent CallSid,
     conference_id = friendly name until Twilio tells us the real ConferenceSid).
  2. When the agent joins, Twilio fires conference-start to /twilio/conf; the
     server then dials the customer into the same conference (REST Participant)
     and stores the real ConferenceSid + customer CallSid.
  3. A supervisor presses Listen on the Team page. The server adds them to the
     conference as a participant dialed to their browser (To=client:dn_<id>),
     muted for "listen". Their dialer answers it silently (see dialer.js).
       listen  -> Muted=true,  Coaching=false        (hears both, silent)
       whisper -> Muted=false, Coaching=true + coach  (only the agent hears them)
       join    -> Muted=false, Coaching=false         (everyone hears them)
  4. Stop removes the supervisor participant; the agent/customer are untouched.

Shared with the Telnyx path: the public.live_monitors table and the permission
rule (live_listen.can_listen). Distinguished by live_monitors.provider.
"""
import logging
import re
import time
import uuid

import live_listen as ll
from live_listen import LiveError

log = logging.getLogger("dialnytics.twlive")

SCHEMA_SQL = """
ALTER TABLE public.live_monitors ADD COLUMN IF NOT EXISTS provider text NOT NULL DEFAULT 'telnyx';
"""

# mode -> (Muted, Coaching) for the Twilio participant REST resource
MODES = {
    "listen":  {"Muted": "true",  "Coaching": "false"},
    "whisper": {"Muted": "false", "Coaching": "true"},
    "join":    {"Muted": "false", "Coaching": "false"},
}

D = {}
# friendly conference name -> {"to","cli","acct","user_id"} while the conference
# is being set up (single-process, short-lived; falls back to DB for the number).
PENDING = {}


def setup(**deps):
    """deps:
    db()                      -> psycopg connection context manager
    tw(method, path, form, acct) -> Twilio REST call on that account
    identity_for_user(id)     -> 'dn_<id>' browser client identity
    account_live_listen(aid)  -> bool   (reused from live_listen)
    """
    D.update(deps)


# ----------------------------------------------------------------- helpers
def _digits(v):
    return re.sub(r"\D", "", str(v or ""))


def _leg(agent_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT l.*, GREATEST(0, EXTRACT(EPOCH FROM (now()-l.started_at)))::int AS secs
                FROM public.live_legs l WHERE l.user_id=%s AND l.ended_at IS NULL AND l.kind<>'ext'
                ORDER BY l.started_at DESC LIMIT 1""", (str(agent_id),))
            return cur.fetchone()


def _open_monitor(listener_id):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT * FROM public.live_monitors WHERE listener_id=%s AND ended_at IS NULL
                ORDER BY created_at DESC LIMIT 1""", (str(listener_id),))
            return cur.fetchone()


def _mon_json(m):
    return {"id": str(m["id"]), "mode": m["mode"], "status": m["status"], "error": m.get("error") or ""}


def _mine(viewer, mid, open_only=True):
    try:
        uuid.UUID(str(mid))
    except ValueError:
        raise LiveError("Not found", 404)
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM public.live_monitors WHERE id=%s AND listener_id=%s",
                        (str(mid), str(viewer["id"])))
            m = cur.fetchone()
    if not m or (open_only and m["ended_at"]):
        raise LiveError("Listening has ended", 404)
    return m


# --------------------------------------------------- agent call -> conference
def open_call(agent, conf_name, agent_sid, customer_number, cli, acct):
    """Called from /twilio/voice when a live-route agent places a call."""
    PENDING[conf_name] = {"to": customer_number, "cli": cli, "acct": acct, "user_id": str(agent["id"])}
    try:
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO public.live_legs(agent_leg,user_id,customer_leg,customer_number,kind,conference_id)
                    VALUES (%s,%s,%s,%s,'out',%s)
                    ON CONFLICT (agent_leg) DO UPDATE SET conference_id=EXCLUDED.conference_id,
                        customer_number=EXCLUDED.customer_number, ended_at=NULL, started_at=now()""",
                    (agent_sid, str(agent["id"]), "pending:" + conf_name, customer_number, conf_name))
    except Exception as exc:
        log.warning("tw live open_call failed: %s", exc)


def conf_started(friendly, conf_sid):
    """conference-start webhook: dial the customer in and record the real SID."""
    info = PENDING.get(friendly)
    to = (info or {}).get("to") or ""
    cli = (info or {}).get("cli") or ""
    acct = (info or {}).get("acct")
    if not to or not cli:
        # PENDING may be missing (process restart / multi-worker): recover from DB.
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT l.customer_number, u.phone_number, u.twilio_account
                    FROM public.live_legs l JOIN public.dialnytics_users u ON u.id=l.user_id
                    WHERE l.conference_id=%s AND l.ended_at IS NULL ORDER BY l.started_at DESC LIMIT 1""", (friendly,))
                row = cur.fetchone()
        if row:
            to = to or (row.get("customer_number") or "")
            cli = cli or (row.get("phone_number") or "")
            acct = acct or (row.get("twilio_account") or "w1")
    # Point the live_legs row at the real ConferenceSid (REST needs CFxxxx).
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.live_legs SET conference_id=%s WHERE conference_id=%s AND ended_at IS NULL",
                        (conf_sid, friendly))
    if not to:
        log.warning("tw live: no customer number for conference %s", friendly)
        return
    try:
        resp = D["tw"]("POST", "/Conferences/%s/Participants.json" % conf_sid, {
            "From": cli, "To": to,
            "EndConferenceOnExit": "true",      # customer hangs up -> call ends
            "Beep": "false", "EarlyMedia": "true",
        }, acct)
        cust_sid = (resp or {}).get("call_sid") or ""
    except Exception as exc:
        msg = str(getattr(exc, "detail", exc)).replace("\n", " ")[:220]
        log.warning("tw live: could not dial customer into %s: %s", conf_sid, msg)
        _set_customer_leg(conf_sid, "ERR:" + msg)   # surfaced in details() for debugging
        return
    if cust_sid:
        _set_customer_leg(conf_sid, cust_sid)
    PENDING.pop(friendly, None)


def _set_customer_leg(conf_sid, value):
    try:
        with D["db"]() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE public.live_legs SET customer_leg=%s WHERE conference_id=%s AND ended_at IS NULL",
                            (value, conf_sid))
    except Exception as exc:
        log.warning("tw live: could not store customer_leg: %s", exc)


def conf_ended(conf_sid, friendly=""):
    """conference-end webhook: close the leg and every listener on it."""
    keys = [k for k in (conf_sid, friendly) if k]
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE public.live_legs SET ended_at=now()
                WHERE conference_id = ANY(%s) AND ended_at IS NULL RETURNING customer_leg""", (keys,))
            rows = cur.fetchall()
    for k in keys:
        PENDING.pop(k, None)
    for r in rows:
        _end_monitors_for(r["customer_leg"])


def _end_monitors_for(customer_leg):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT * FROM public.live_monitors
                WHERE customer_leg=%s AND provider='twilio' AND ended_at IS NULL""", (customer_leg,))
            rows = cur.fetchall()
    for m in rows:
        _end(m, "call ended")


# ----------------------------------------------------------------- Team page
def details(viewer, agent):
    if not ll.can_listen(viewer, agent):
        raise LiveError("Live call listening is not turned on for your company", 403)
    leg = _leg(agent["id"])
    out = {"agent": {"id": agent["id"], "name": agent.get("name") or "", "phone_number": agent.get("phone_number") or ""},
           "live": bool(leg), "can_listen": False, "reason": ""}
    if not leg:
        out["reason"] = ("Outgoing calls of this agent cannot be heard yet. Turn on Live listening for this agent "
                         "(Users -> Edit), then the agent refreshes the dialer once."
                         if not agent.get("live_route") else "No live call right now")
        return out
    if not str(leg.get("conference_id") or "").startswith("CF"):
        out["reason"] = "The call is still connecting"
        return out
    cl = str(leg.get("customer_leg") or "")
    if cl.startswith("ERR:"):
        out["reason"] = "Customer could not be dialed in: " + cl[4:]
        return out
    if cl.startswith("pending:"):
        out["reason"] = "Connecting the customer…"
        return out
    out.update(number=leg["customer_number"] or "", seconds=int(leg["secs"] or 0),
               direction="outgoing", can_listen=True)
    mine = _open_monitor(viewer["id"])
    if mine and mine["customer_leg"] == leg["customer_leg"]:
        out["monitor"] = _mon_json(mine)
    return out


def start(viewer, agent, mode="listen"):
    if mode not in MODES:
        mode = "listen"
    if not ll.can_listen(viewer, agent):
        raise LiveError("Live call listening is not turned on for your company", 403)
    if str(viewer["id"]) == str(agent["id"]):
        raise LiveError("You cannot listen to your own call")
    if (viewer.get("provider") or "") != "twilio":
        raise LiveError("To hear a Twilio line your own calling line must also be Twilio (the call comes to your dialer)")
    leg = _leg(agent["id"])
    if not leg:
        raise LiveError("This call has ended or cannot be heard", 404)
    conf_sid = str(leg.get("conference_id") or "")
    if not conf_sid.startswith("CF"):
        raise LiveError("The call is still connecting. Try again in a moment.", 409)
    acct = _acct_of(agent)
    old = _open_monitor(viewer["id"])
    if old:
        try:
            stop(viewer, str(old["id"]))
        except Exception:
            pass
    m = _insert_monitor(viewer, agent, leg, conf_sid, mode, acct)
    mid = str(m["id"])
    form = {
        "From": agent.get("phone_number") or viewer.get("phone_number") or "",
        "To": "client:" + D["identity_for_user"](viewer["id"]),
        "EndConferenceOnExit": "false",
        "Beep": "false",
    }
    form.update(MODES[mode])
    if mode == "whisper":
        form["CallSidToCoach"] = leg["agent_leg"]
    try:
        resp = D["tw"]("POST", "/Conferences/%s/Participants.json" % conf_sid, form, acct)
        sup_sid = (resp or {}).get("call_sid") or ""
    except Exception as exc:
        sup_sid = ""
        log.warning("tw live: could not ring supervisor %s: %s", viewer["id"], getattr(exc, "detail", exc))
    with D["db"]() as conn:
        with conn.cursor() as cur:
            if sup_sid:
                cur.execute("UPDATE public.live_monitors SET listener_leg=%s, status='active' WHERE id=%s RETURNING *",
                            (sup_sid, mid))
            else:
                cur.execute("""UPDATE public.live_monitors SET status='failed', error='Could not reach your dialer',
                    ended_at=now() WHERE id=%s RETURNING *""", (mid,))
            m = cur.fetchone()
    if not sup_sid:
        raise LiveError("Could not reach your dialer. Keep the dialer open and signed in on a Twilio line.", 502)
    return _mon_json(m)


def set_mode(viewer, mid, mode):
    if mode not in MODES:
        raise LiveError("Unknown mode", 422)
    m = _mine(viewer, mid)
    if m["status"] == "active" and m["listener_leg"]:
        form = dict(MODES[mode])
        if mode == "whisper":
            form["CallSidToCoach"] = m["agent_leg"]
        try:
            D["tw"]("POST", "/Conferences/%s/Participants/%s.json" % (m["conference_id"], m["listener_leg"]),
                    form, m.get("tx_account"))
        except Exception as exc:
            log.warning("tw live: mode change failed for %s: %s", mid, getattr(exc, "detail", exc))
            raise LiveError("Could not switch. You are still in the previous mode.", 502)
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE public.live_monitors SET mode=%s WHERE id=%s RETURNING *", (mode, str(mid)))
            m = cur.fetchone()
    return _mon_json(m)


def stop(viewer, mid):
    m = _mine(viewer, mid, open_only=False)
    _end(m, "stopped")
    return {"ended": True}


def status(viewer, mid):
    return _mon_json(_mine(viewer, mid, open_only=False))


# ----------------------------------------------------------------- internals
def _acct_of(agent):
    return agent.get("twilio_account") or "w1"


def _insert_monitor(viewer, agent, leg, conf_sid, mode, acct):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO public.live_monitors
                (listener_id,agent_id,customer_leg,agent_leg,conference_id,mode,tx_account,provider,status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'twilio','dialing') RETURNING *""",
                (str(viewer["id"]), str(agent["id"]), leg["customer_leg"], leg["agent_leg"],
                 conf_sid, mode, acct or "w1"))
            return cur.fetchone()


def _end(m, reason):
    with D["db"]() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE public.live_monitors SET status='ended', ended_at=now(),
                error=CASE WHEN error='' THEN %s ELSE error END WHERE id=%s AND ended_at IS NULL""",
                (reason, str(m["id"])))
    sup = m.get("listener_leg")
    if sup and m.get("conference_id"):
        try:
            D["tw"]("DELETE", "/Conferences/%s/Participants/%s.json" % (m["conference_id"], sup), None,
                    m.get("tx_account"))
        except Exception as exc:
            log.info("tw live: supervisor participant already gone (%s)", getattr(exc, "detail", exc))
