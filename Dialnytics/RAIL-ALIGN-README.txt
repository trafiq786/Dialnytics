DIALER RAIL — ALIGNMENT FIX (sahi file)
=======================================
Pichli baar maine GALAT file (dialer.html) edit ki thi. Dashboard waala
dialer RAIL asal mein "dialer_rail.html" se aata hai (base.html usko include
karti hai). Isi liye deploy ke baad farq nahi aaya.

Ab SAHI file (dialer_rail.html) mein 2 cheezein theek ki:

1) TIMER center: "00:04" left py aa raha tha (text-align nahi tha).
   Ab .incall-timer center -> 00:04 "Started..." ke upar center.

2) CALL LIST center: 3-column grid mein 7th button (Call List) akela left
   latka tha. Ab poori row par center (3 / 3 / 1-centered).
   Chhoti screen ke 4-column layout (fit-2) par reset -> wahan wese hi full row.

FILE: frontend/templates/dialer_rail.html  (sirf CSS)

DEPLOY: file replace -> restart -> HARD REFRESH (Ctrl+Shift+R).
Note: pichla dialer.html change harmless hai (wo /dialer standalone page,
jo waise bhi dashboard par redirect hota) -- usko rakho ya chhodo, farq nahi.
