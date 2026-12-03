IN-CALL UI — ALIGNMENT FIX
==========================
Masla: in-call screen py 7 buttons (Mute, Keypad, Hold, Add Call, Transfer,
REC, Call List) 3-column grid mein thy, to 7th "Call List" akela baayein
(left) latka hua tha — unbalanced lagta tha.

Fix: "Call List" ab poori row par center ho jata hai (3 / 3 / 1-centered),
iOS dialer jaisa balanced look. Grid bhi justify-content:center.

FILE: frontend/templates/dialer.html  (sirf CSS, do chhote rule)

DEPLOY: file replace -> restart -> refresh. (Inline CSS hai, cache-buster
ki zaroorat nahi, par hard refresh behtar.)
