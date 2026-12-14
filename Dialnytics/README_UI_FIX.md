# UI consistency fix
Upload on top of the admin-customers files (backend/main.py from that zip is still needed; this zip does not touch backend logic).
- frontend/static/css/ui-fix.css (new): one look for every input/select/textarea/date/file/checkbox and button in page content, dark + light
- frontend/templates/base.html: loads ui-fix.css (one line added, based on the LAYOUT update base.html)
- frontend/static/css/admin-ui.css, customers.html, customer_detail.html, users.html: flat fields in label rows, select arrows, placeholders, bumped to admin-ui.css?v=2
Hard refresh after deploy (Ctrl+Shift+R).
