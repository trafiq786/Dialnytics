LOCAL PRESENCE — CARRIER 503 FIX (auto-fallback to assigned CLI)
===============================================================

TUMHARE LOG SE KYA PATA CHALA
-----------------------------
Dialed: 12522514083 (area 252, North Carolina)
CLI bheji: 12524734629 (area 252)  <- local presence ne SAHI area match ki
Auth: reg 1002 (econnet-cs legacy), LCR se route mil gaya.

PHIR BHI call nahi lagi kyunki EGRESS CARRIER ne reject ki:
    CDR sip_code "503" "Service Unavailable", duration 0, ring 0
    carrier/provider 215043, gateway 266904

MATLAB: local presence ka logic theek hai. Switch tak sab pohncha.
Carrier (215043) sirf un CLIs ko accept karta hai jo us py registered/
whitelisted hain. Tumhari ASSIGNED CLI us list mein hai (isi liye wo lagti),
par pool ki rotated CLI us py registered nahi -> carrier 503 de deta.

DO FIX — EK CODE, EK CARRIER
----------------------------
1) CODE SAFETY NET (is zip mein):
   Ab jab local-presence CLI py call answer hue baghair 503/403 py fail ho,
   dialer KHUD-BAKHUD ek baar tumhari assigned CLI se dobara try karta hai.
   User ko sirf "Reconnecting with your main caller ID..." dikhta hai aur
   call lag jati hai. (Ek hi baar retry, loop nahi.)
   - Faida: calls girna band.
   - Trade-off: us retry py local-presence number nahi, tumhari main CLI
     jati hai (kam-az-kam call to lagti).

2) ASAL FIX (ConnexCS / carrier side — code se bahar):
   Local presence pool ke numbers ko egress carrier 215043 py
   authorized/registered CLI ki tarah add karwao (ya aisa carrier use karo
   jo "CLI not screened" allow karta ho). Jab pool CLIs carrier py allowed
   ho jayengi, to 503 aana band, aur retry ki zaroorat hi nahi paregi —
   har call asli local (252) number se jayegi.

FILES
-----
  frontend/static/js/dialer.js    (auto-fallback logic)
  frontend/templates/base.html    (dialer.js ?v=lpfb1 cache-bust)

DEPLOY: dono replace -> server restart -> HARD REFRESH (Ctrl+Shift+R).
