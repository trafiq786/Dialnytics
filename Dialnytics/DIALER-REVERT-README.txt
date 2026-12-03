DIALER — LOCAL PRESENCE FALLBACK REVERT
=======================================
Ye update LOCALPRESENCE-FALLBACK waala change HATA deta hai (wapas us se
pehle waali dialer.js py le jata hai). Auto-reconnect waala fix (recon)
abhi bhi maujood hai — sirf fallback-retry nikaala gaya.

FILES:
  frontend/static/js/dialer.js   (fallback-retry removed)
  frontend/templates/base.html   (dialer.js ?v=recon2 -> naya file load hoga)

DEPLOY: dono replace -> restart -> HARD REFRESH (Ctrl+Shift+R).

TEST: isi 2522514083 (ya doosre US num) py call karo.
 - Agar ab lag jaye  -> fallback hi masla tha, mujhe batao.
 - Agar phir bhi fail -> masla carrier py hai (logs 503/408 wahi dikha rahe):
     Infinity gateway + pre_ring_timeout + balance recharge waali baat.
