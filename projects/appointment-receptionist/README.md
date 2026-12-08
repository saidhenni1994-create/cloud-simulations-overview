# Appointment Receptionist

Local scheduling and administrative reporting with a rule-based receptionist. Patient identifiers are fixed synthetic labels. Notifications are simulated database deliveries. No personal data, external messaging, AI API, or clinical workflow is involved.

![Working local appointment dashboard](screenshot.png)

[Mobile dashboard capture](screenshot-mobile.png)

```mermaid
flowchart LR
  Browser --> API[FastAPI and bearer session]
  API --> Router[Intent rules]
  API --> DB[(SQLite bookings and notification outbox)]
  Admin --> Report[Admin-only report and due dispatch]
  Report --> DB
```

## Run and verify

With Python 3.12, install `requirements.txt` and run `python -m unittest discover -s tests -v`. Set distinct local values for `ADMIN_PASSWORD` and `RECEPTION_PASSWORD` before starting `uvicorn app:app --host 127.0.0.1 --port 8101`. Open http://127.0.0.1:8101/. For Docker, build the included image and bind container port 8000 to host loopback only. Pass the two password environment variables and mount a writable volume at `/data` if persistence is needed.

The receptionist can book, reschedule, and cancel appointments and route enumerated patient intents. The table supports case-insensitive search, status and clinic filters, UTC-day filtering, and pagination. Administrators also see filter-aware charts by status, clinic, and UTC day. Selecting a bar filters the appointment table. The admin can also read aggregate counts and dispatch due events. Schedule a local half-hour slot, cancel an appointment, or run the report. The app schedules confirmation at booking and reminder one hour before the slot. The background task dispatches due notifications every 15 seconds by default. The admin button runs the same dispatcher immediately. Set `NOTIFICATION_INTERVAL=0` to disable scheduled dispatch. SQLite records each due notification once.

The browser smoke test in `tests/browser-smoke.cjs` covers booking, rescheduling, cancellation, filters, chart drill-down and sign-out. Run it against an empty disposable database with `DEMO_URL` and `ADMIN_PASSWORD` set. Install Playwright and Chromium for the test runner. Set `CAPTURE=1` to regenerate the captures.

## Runbook and limitations

A 409 means that a clinic slot is occupied. Pick another half hour or cancel the existing booking. If a reminder is missing, verify the slot timezone and due time before running administrative dispatch. Rescheduling resets the pending or sent marker for the reminder and records a simulated reschedule notice in the same transaction. Repeating the same slot change does not resend. A 403 means the signed-in role lacks admin access. Health checks verify database connectivity, and structured events omit patient identifiers and credentials.

Sessions are in-memory, expire after one hour, and reset on process restart. Use one process and loopback only. External delivery, automatic polling, identity federation, and production healthcare controls are future work.
