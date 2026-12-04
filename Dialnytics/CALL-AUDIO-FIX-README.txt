CALL AUDIO FIXES — recording + conference (3-way)
=================================================
Pura dialer code review kiya. Do asli bugs mile aur theek kiye:

1) RECORDING MEIN AGENT KI AWAZ NAHI AATI (har provider, Twilio bhi)
   Wajah: REC button ka recordingStream() sirf call.localStream dekhta tha.
   EchoDial shim mein localStream getter hai hi nahi (Twilio par bhi kabhi
   null), to local=null -> sirf saamne wale ki awaz record hoti thi, agent
   (jo dialer use kar raha) ki mic drop ho jati thi.
   Fix: ab callStreams() use hota hai jo RTCPeerConnection ke senders se
   mic reliably nikaalta hai — har provider par dono awazein record hongi.
   (Conference recording pehle se dono side le raha tha — wo theek tha.)

2) 3-WAY CONFERENCE: C ko B ki awaz nahi aati (A ko aati)
   Wajah: Chrome/Safari remote WebRTC stream se WebAudio mix mein awaz tab
   tak nahi laata jab tak wo stream kisi <audio> element se "sink" na ho.
   Non-active legs ko sink milta tha, par ACTIVE leg (B) ko nahi -> B ki
   source khamosh -> mix B ko C tak nahi bhejta. A ko B isliye aati thi
   kyunki A use seedha main audio element se sunta hai (mix se nahi).
   Fix: ab har leg ko ek muted <audio> element se prime kiya jata hai, to
   har caller ki awaz mix mein aati hai -> sab ek doosre ko sunte hain.

FILES:
  frontend/static/js/dialer.js    (recordingStream + conference priming)
  frontend/templates/base.html    (dialer.js ?v=audio1 cache-bust)

DEPLOY: dono replace -> server restart -> HARD REFRESH (Ctrl+Shift+R).

TEST:
  - Recording: ek call karo, REC dabao, baat karo, stop -> Recordings mein
    dono awazein honi chahiye (aap + saamne wala).
  - Conference: A->B call, phir "+ Add call" se C add/merge. Ab C ko B ki
    aur B ko C ki awaz aani chahiye (teeno ek doosre ko sunein).

NOTE: audio main sun nahi sakta, isliye ye code-level fixes hain (standard
WebRTC+WebAudio patterns). Deploy karke live 2-3 test calls se confirm karein.
Baaki code review mein koi aur call-breaking bug nazar nahi aaya; mute/hold/
DTMF/auto-reconnect theek hain.
