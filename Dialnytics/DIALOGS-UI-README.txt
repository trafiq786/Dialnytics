DIALNYTICS — STYLED DIALOGS UI (har cheez ka acha UI)
=====================================================

KYA CHANGE HUA
--------------
Pehle jagah jagah browser ka purana ganda popup aata tha —
  - "Contact name for +1..."  (prompt)
  - "Delete this? OK / Cancel" (confirm)
  - plain alert()
Ye system waly box they, theme sy match nahi karty thy, mobile py bhi bure lagty.

Ab in sab ki jagah apna styled modal aata hai:
  - Dark/light theme ke sath match karta hai (CSS variables use karta)
  - Icon + title + message + accent buttons
  - Prompt mein focused input (accent border)
  - Delete waly confirm py red "Delete" button + warning icon
  - Keyboard: Enter = OK, Esc = Cancel

EK NAYI FILE
------------
  frontend/static/js/dn-dialogs.js   <-- ye nayi file hai, zaroor add karein

Ye define karti hai:
  window.dnConfirm(msg, opts)   -> Promise<bool>
  window.dnAlert(msg, opts)     -> Promise
  window.dnPrompt(msg, def, opts) -> Promise<string|null>
  window.dnConfirmShared(...)    -> wahi confirm (crm.js / power-dialer.js / dialer.js ise use karti hain, auto-upgrade ho gayin)
  window.alert ko bhi styled kar diya (non-blocking)

AUTO-REWIRE (important)
-----------------------
Bohat sari templates mein inline likha tha:
  onsubmit="return confirm('...')"   ya   onclick="return confirm('...')"
Un sab ko dn-dialogs.js KHUD RUNTIME PY pakad ke styled modal mein badal deti hai.
MutationObserver laga hai, naye elements bhi cover ho jaty hain.
Matlab: announcements, companies, invoices, routing, sip_providers, local_presence
waghaira — in templates ko haath lagane ki zaroorat nahi, khud sundar ho jayenge.

FILES IS ZIP MEIN
-----------------
  frontend/static/js/dn-dialogs.js      (NAYI)
  frontend/templates/base.html          (dn-dialogs.js load karti hai)
  frontend/templates/call_logs.html     (prompt + delete confirm -> styled)
  frontend/templates/contacts.html      (name/number prompts + delete)
  frontend/templates/messages.html      (contact name prompt + delete)
  frontend/templates/campaigns.html     (2 prompts)
  frontend/templates/scripts.html       (link URL prompt)
  frontend/templates/recordings.html    (delete confirm)
  frontend/templates/voicemails.html    (delete confirm)
  frontend/templates/users.html         (share / transfer caller-id confirms)

DEPLOY
------
1. Ye files apne project mein ussi jagah replace/add karein.
2. Server restart.
3. Browser mein HARD REFRESH (Ctrl+Shift+R / Cmd+Shift+R) —
   base.html dn-dialogs.js?v=1 load karti hai, cache saaf hona chahiye.

Koi aur page py purana popup dikhe to bata dena, uska bhi pakar lenge.
