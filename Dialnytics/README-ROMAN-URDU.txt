==========================================================
  DIALER AUTO-RECONNECT — "calls switch tak nahi pohnchti" FIX
==========================================================

MAINE KHUD TEST KIYA (dialnytics.co.uk, 2522514083)
---------------------------------------------------
- Switch WSS reachable, token 200 (valid SIP creds), UI "Ready" -- sab theek.
- Lekin STALE page se call -> koi INVITE bheji hi nahi jaa rahi thi ->
  call foran "ended". (Yahi "switch tak nahi pohnchti".)
- Page REFRESH ke baad -> INVITE gayi -> Ringing -> ANSWERED, 16s baat hui.

ASLI WAJAH
----------
Dialer ka SIP WebSocket raat bhar / laptop sleep / net blip / switch
restart ke baad DEAD (half-open) ho jata tha, par UI jhooti "Ready"
dikhata rehta tha aur khud reconnect nahi karta tha. Isliye har call
bina INVITE ke fail hoti thi -- jab tak user manually refresh na kare.
("Kal chal rahi thi, aaj nahi, kuch change nahi kiya" -- yahi tha.)

AB KYA THEEK HUA (dialer.js)
----------------------------
1) WATCHDOG (har 20s): agar SIP socket gir gaya ho to line khud dobara
   register ho jati hai.
2) TAB WAPAS AANE PAR: laptop wake / tab refocus (25s+ away) par line
   khud re-register hoti hai -- subah aate hi calls ready.
3) ONLINE event: net wapas aane par khud reconnect.
4) PRE-CALL GUARD: agar line stale ho to call silently fail nahi hoti --
   "Reconnecting the line... try again in a few seconds" dikha kar khud
   reconnect kar leta hai (agli dafa call chal jati hai).
5) bootEcho ab purana UA theek se band karke naya banata hai (clean).

NATEEJA: subah/kabhi bhi aao -- refresh ki zaroorat nahi, dialer khud
line bahaal kar lega.

BADLI FILES
-----------
  frontend/static/js/dialer.js     (auto-reconnect + watchdog + guards)
  frontend/templates/base.html     (dialer.js ?v=recon1)

DEPLOY ke baad dialer page ek dafa HARD-REFRESH (Ctrl+F5) -- us ke baad
khud reconnect hota rahega.
