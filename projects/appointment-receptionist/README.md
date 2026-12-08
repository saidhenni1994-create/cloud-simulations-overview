# Appointment Receptionist

Local scheduling and administrative reporting with a rule-based receptionist. Patient identifiers are fixed synthetic labels. Notifications are simulated database deliveries. No personal data, external messaging, AI API, or clinical workflow is involved.

![Working local appointment dashboard](screenshot.png)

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

The receptionist can book and cancel appointments and route enumerated patient intents. The admin can also read aggregate counts and dispatch due events. Schedule a local half-hour slot, cancel an appointment, or run the report. The app schedules confirmation at booking and reminder one hour before the slot. The background task dispatches due notifications every 15 seconds by default. The admin button runs the same dispatcher immediately. Set `NOTIFICATION_INTERVAL=0` to disable scheduled dispatch. SQLite records each due notification once.

## Runbook and limitations

A 409 means that a clinic slot is occupied. Pick another half hour or cancel the existing booking. If a reminder is missing, verify the slot timezone and due time before running administrative dispatch. A 403 means the signed-in role lacks admin access. Health checks verify database connectivity, and structured events omit patient identifiers and credentials.

Sessions are in-memory, expire after one hour, and reset on process restart. Use one process and loopback only. External delivery, automatic polling, identity federation, and production healthcare controls are future work.
