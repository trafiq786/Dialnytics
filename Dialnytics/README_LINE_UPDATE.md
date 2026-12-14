# Update LINE: ConnexCS (browser-SIP) line ko stable banaya

Sirf un users par asar hai jin ka provider **EchoDial / ConnexCS (browser SIP)** hai.
Telnyx aur Twilio users ka code bilkul waisa hi hai.

## Kya badla
1. **Stable line (registration)** — har browser tab ka ab ek fixed SIP Contact hai.
   Pehle har reload / auto-reconnect naya Contact bhejta tha aur purane 10 min tak switch par
   rehte the, is liye incoming calls "murda" tabs par ring hoti thin. Ab:
   - register expiry 600s -> **120s**
   - tab band karne par foran **unregister**
   - reconnect par purani line poori band hone ke baad nayi line register hoti hai
2. **"Reset line" button** — status ("Ready") ke saath. Incoming ring na ho ya call na lage to
   dabayein. Apna SIP user ho to us user ki SAARI purani registrations saaf karta hai;
   shared login ho to sirf apna tab refresh karta hai (dusre agents nahi katte).
3. **Call jaldi lagti hai** — INVITE ab pehla public address milte hi chala jata hai
   (zyada se zyada 2.5 sec), poori ICE gathering ka intezar nahi.
4. **Incoming calls par STUN** — pehle answer mein STUN band tha (one-way / no audio ki wajah).
5. **DTMF** — ab sirf RFC2833 (browser ka RTCDTMFSender). SIP INFO hata diya, kyunki
   ConnexCS Class 4 INFO ko 200 OK deta hai magar carrier tak nahi bhejta.
6. **Diagnostics** — browser console mein `__dnLineLog` likhein: registration, INVITE,
   ICE timing, DTMF sab ka log. Masla ho to is ka screenshot bhejein.
7. **TURN (optional)** — Render env `SIP_TURN_JSON` set karein to TURN relay use hoga.
   Khali chhorein to pehle ki tarah sirf STUN.

## Files
- frontend/static/js/dialer.js
- frontend/templates/base.html (dialer.js?v=line2 cache-bust)
- backend/main.py (`/api/echodial-token` ab `shared` aur `turn` bhi bhejta hai)

## Deploy
1. Upar wali 3 files GitHub par replace karein -> Render -> Manual Deploy.
2. Koi naya env variable zaroori NAHI. (TURN chahiye to `SIP_TURN_JSON`, misal:
   `[{"urls":["turn:turn.example.com:3478"],"username":"u","credential":"p"}]`)
3. Sab users ek dafa **Ctrl+Shift+R** (hard refresh) karein.

## Sab se zaroori config (code se bahar)
Har agent ka **apna ConnexCS SIP user** hona chahiye. Agar kai agents ek hi SIP login share
karte hain to incoming aur registration ke masle rahenge. Customers -> customer -> Agents
form mein har agent ka SIP username + password daalein (ConnexCS mein bana hua user).
Shared login wale agent ke console mein `WARNING: this agent shares one SIP login` aata hai.

## Test (pehle 1 user par)
1. Dialer kholein -> "Ready" + "Reset line" button nazar aaye.
2. Outbound call -> ring jaldi aani chahiye. Console: `__dnLineLog` mein "sending after ... ms".
3. Kisi IVR par call karke digits dabayein -> IVR react kare.
4. Inbound call -> ring ho, answer karein, dono taraf awaz.
5. Kuch toote to Render -> Events -> Rollback.
