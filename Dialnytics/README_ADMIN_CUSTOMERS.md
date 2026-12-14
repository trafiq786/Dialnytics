# Admin customer pages redesign
Upload these 5 files into the matching folders of your repo (they sit on top of the LAYOUT/LINE update files), then Manual Deploy on Render.

- backend/main.py                      (customers_page rewritten; customer_detail adds numbers + company name)
- frontend/templates/customers.html    (stat cards, filters, table, summary popup)
- frontend/templates/customer_detail.html (profile header + tabs: Overview, Agents, Numbers, Account & Provisioning, Plan & Billing, Payments, Notes)
- frontend/templates/users.html        (Create Customer page; list mode untouched)
- frontend/static/css/admin-ui.css     (new, all classes prefixed ac-)

No database changes. All form actions/field names are unchanged. After deploy hard-refresh (Ctrl+Shift+R).
