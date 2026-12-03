SWITCH PROVIDER — TWILIO / TELNYX OPTION ADDED
==============================================
Masla: /routing ke "Switch provider" tool mein sirf SIP providers (EchoDial,
DID Logic, ECONNET-CS, Infinity USA) thے — Twilio/Telnyx ka option nahi tha.

Ab From/To dono dropdowns mein Twilio aur Telnyx bhi aa gaye (users count ke sath).

- "To = Twilio" chuno + Switch all users -> sab (ya From-waly) users ka
  provider 'twilio' ho jata hai, sip_provider_id clear, aur Twilio inbound
  (hybrid) re-sync ho jata hai. (Twilio server par configured hona chahiye,
  warna error dega.)
- "To = Telnyx" -> provider 'telnyx', har number ka Telnyx account set.
- SIP <-> SIP switch pehle jaisa chalta hai.
- Agli call par users naye provider se register/route honge.

FILES:
  backend/main.py                 (generalized /routing/switch-sip + opts)
  frontend/templates/routing.html (note/subtitle update; dropdowns auto-include Twilio/Telnyx)

DEPLOY: dono replace -> server restart -> /routing refresh.
