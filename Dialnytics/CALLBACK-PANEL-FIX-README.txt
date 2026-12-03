CALL LOGS — "CALL BACK" PANEL FIX
=================================

PROBLEM:
Call Logs mein kisi number py click karo -> detail panel (drawer) khulta hai.
"Call back" dabao -> call shuru ho jati hai lekin wo panel band nahi hota,
call uske PEECHE chal rahi hoti hai.

WAJAH:
"Call back" ek /dialer?number=... link hai. page-nav.js use pakad ke
rail se hi call dial karta hai (page reload nahi hoti, taake call chalti rahe).
Lekin call_logs ka drawer khula reh jata tha — koi use band nahi kar raha tha.

FIX:
call_logs.html mein "Call back" button py click listener laga diya jo
pehle drawer band karta hai, phir call rail py chali jati hai.
(element listener document wale page-nav handler se pehle chalta hai, to
pehle panel band, phir dial.)

FILE:
  frontend/templates/call_logs.html

DEPLOY: file replace karein -> server restart -> hard refresh (Ctrl+Shift+R).
