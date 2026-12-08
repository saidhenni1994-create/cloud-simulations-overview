# Intelligent API Monitoring & Incident Management Platform

This local implementation combines the historical API Log Analysis and Voice AI Troubleshooting labs. It probes a fixed in-process synthetic endpoint, records structured outcomes and latency, and turns recurring fault evidence into incident tickets.

![Working local incident dashboard](screenshot.png)

```mermaid
flowchart LR
  Clock[Periodic probes] --> Probe[HTTPX probe]
  Probe --> Lab[Allowlisted synthetic API]
  Probe --> DB[(SQLite samples and tickets)]
  DB --> UI[FastAPI and browser dashboard]
  DB --> Metrics[Prometheus endpoint]
  Metrics --> Prom[Prometheus]
  Prom --> Grafana
```

## Run and verify

Use Python 3.12. Install `requirements.txt`, run `python -m unittest discover -s tests -v`, then `uvicorn app:app --host 127.0.0.1 --port 8100`. Open http://127.0.0.1:8100/. For the optional local stack, set a local `GRAFANA_PASSWORD` and run `docker compose up --build`. Prometheus uses port 9095 and Grafana uses 3010. Stop with `docker compose down`.

Use scenario controls to inject 401, 403, 404, 429, 500, 502, 503, 504, DNS, connection failures, timeout, malformed JSON, database failure, or high latency. Retry counts are limited by `PROBE_RETRIES` (0–3). The safe recovery control resets the synthetic endpoint to healthy. Set `AUTO_RECOVER_AFTER=2` to enable automatic recovery after two consecutive probes with the same transient outcome, after each probe exhausts its configured retries. Automation resets only the local synthetic fixture, adds a timeline event, and leaves the ticket open until an operator confirms recovery. Ticket acknowledgment and resolution are retained in the timeline.

## Runbook and limitations

Compare the fault hypothesis with the stored HTTP status, exception category, or synthetic dependency header. Check latency and attempts before acknowledging. Restore the simulated endpoint, confirm a healthy probe, then resolve the incident. Inspect stdout structured probe records if the dashboard stops updating. Root cause labels are evidence-based rules for the fixture and require corroboration in real operations.

Availability is successful request samples divided by total samples over 24 hours. Slow successful requests count as available. This is sample availability, with no production SLA implied. Authentication, retention, durable scheduling, external monitoring targets, and notification integrations are outside this localhost lab. The operator endpoints must stay bound to loopback. DNS and network faults are fixtures with no arbitrary host probing.
