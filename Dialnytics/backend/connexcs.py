"""Thin ConnexCS REST client used by the dialer's super-admin tools.

Auth: a long-lived opaque API token from the environment (CONNEXCS_API_TOKEN,
format cxo.<id>.<secret>), sent as a Bearer token. The ConnexCS Customers are
the dialer's "providers": each dialer agent gets a SIP user under the chosen
customer, with the agent's own number as the SIP username and the shared global
SIP password (SIP_PASSWORD) as the password.

Base: https://app.connexcs.com/api/cp   (docs: https://api-docs.connexcs.com)
"""
import logging
import os

import voice_helpers as vh

log = logging.getLogger("dialnytics.connexcs")
BASE = "https://app.connexcs.com/api/cp"


class ConnexError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.detail = message
        self.status = status


def token():
    return (os.getenv("CONNEXCS_API_TOKEN") or "").strip()


def enabled():
    return bool(token())


def _req(method, path, body=None):
    t = token()
    if not t:
        raise ConnexError("CONNEXCS_API_TOKEN is not set on the server", 503)
    url = path if path.startswith("http") else BASE + path
    try:
        status, data = vh.http_json(method, url, headers={"Authorization": "Bearer " + t}, body=body)
    except Exception as exc:
        raise ConnexError(f"Network error reaching ConnexCS: {exc}", 502) from exc
    if status >= 400:
        msg = data.get("message") or data.get("error") if isinstance(data, dict) else str(data)
        raise ConnexError(f"ConnexCS {status}: {msg}", 502)
    return data


def _as_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("data") or data.get("rows") or []
    return []


# --------------------------------------------------------------- customers
def list_customers():
    """[{id, name}] — the dialer's selectable providers."""
    out = []
    for c in _as_list(_req("GET", "/customer")):
        out.append({"id": c.get("id"),
                    "name": c.get("name") or c.get("company") or c.get("company_name") or str(c.get("id"))})
    return [c for c in out if c["id"] is not None]


# --------------------------------------------------------------- SIP users
def list_sip_users():
    return _as_list(_req("GET", "/switch/user"))


def find_sip_user(username, users=None):
    """The SIP user whose username matches, or None. Pass `users` to avoid a refetch."""
    uname = str(username or "").strip()
    if not uname:
        return None
    for u in (users if users is not None else list_sip_users()):
        if str(u.get("username") or "").strip() == uname:
            return u
    return None


# Fields copied from a template SIP user when creating a new one (so routing,
# rewrite, codec and dial-pattern match the customer's working config).
_COPY_FIELDS = ("bandwidth", "channels", "cps", "protocol", "codec", "dial_pattern",
                "prefix", "cli_prefix", "strip", "status", "rewrite", "voicemail",
                "voicemail_password", "ip_whitelist", "sip_ping", "smart", "retain_did",
                "sip_profile_id")

# Safe defaults when a customer has no existing SIP user to copy from.
_DEFAULTS = {"bandwidth": None, "channels": 0, "cps": 0, "protocol": "SIP_UDP",
             "codec": [], "dial_pattern": "E164", "prefix": "", "cli_prefix": "",
             "strip": 0, "status": 0, "rewrite": [], "voicemail": 0,
             "voicemail_password": "", "ip_whitelist": [], "sip_ping": 0,
             "smart": 0, "retain_did": 0, "sip_profile_id": None}


def template_for(company_id, users=None):
    """An existing SIP user under this customer, to copy settings from (or None)."""
    users = users if users is not None else list_sip_users()
    for u in users:
        if u.get("company_id") == company_id:
            return u
    return None


def create_sip_user(company_id, username, password, template=None):
    """Create a SIP user under `company_id`. Returns the created record."""
    body = {}
    src = template or {}
    for k in _COPY_FIELDS:
        body[k] = src.get(k, _DEFAULTS[k]) if src else _DEFAULTS[k]
    body.update(company_id=int(company_id), username=str(username), password=str(password), email="")
    return _req("POST", "/switch/user", body=body)


def delete_sip_user(sip_id):
    return _req("DELETE", "/switch/user/%s" % sip_id)


def ping():
    """Verify the token works; returns {ok, customers}."""
    cs = list_customers()
    return {"ok": True, "customers": len(cs), "names": [c["name"] for c in cs]}
