"""Local incident monitoring for an allowlisted synthetic API."""
import asyncio
import json
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel

LOG = logging.getLogger("uvicorn.error")
SCENARIOS = {
    "401": ("Authentication failed", "Compare credential validity and token expiration."),
    "403": ("Permission denied", "Compare the service identity with its required scopes."),
    "404": ("Route unavailable", "Verify the request path and release routing configuration."),
    "429": ("Rate limited", "Inspect quota usage and the Retry-After header."),
    "500": ("Application error", "Correlate the request with application logs."),
    "502": ("Bad upstream response", "Compare proxy and upstream health."),
    "503": ("Service unavailable", "Inspect dependency readiness and rollout events."),
    "504": ("Gateway timeout", "Compare proxy and upstream latency budgets."),
    "dns": ("DNS failure", "Verify the expected DNS record from the service network."),
    "network": ("Connection failure", "Verify service endpoints and connectivity."),
    "timeout": ("Read timeout", "Compare observed latency with the probe deadline."),
    "json": ("Invalid JSON", "Compare the response content type and schema with the contract."),
    "database": ("Database unavailable", "Inspect database readiness and pool errors."),
    "slow": ("Latency threshold exceeded", "Check upstream latency and dependency saturation."),
}
TRANSIENT = {"429", "502", "503", "504", "network", "timeout", "database"}
DDL = """
CREATE TABLE IF NOT EXISTS probes(at REAL, outcome TEXT, latency REAL, attempts INTEGER);
CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY, outcome TEXT, severity TEXT,
    opened REAL, state TEXT, owner TEXT DEFAULT '', closed REAL);
CREATE UNIQUE INDEX IF NOT EXISTS active_incident ON incidents(outcome) WHERE closed IS NULL;
CREATE TABLE IF NOT EXISTS timeline(incident INTEGER, at REAL, action TEXT);
"""


def create_app(database=None, interval=0, retries=1, auto_recover_after=0):
    database = database or os.environ.get("MONITOR_DB", "monitor.db")

    def db():
        con = sqlite3.connect(database)
        con.row_factory = sqlite3.Row
        return con

    @asynccontextmanager
    async def lifespan(app):
        with closing(db()) as con:
            con.executescript(DDL)
        task = asyncio.create_task(schedule()) if interval else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(title="Intelligent API Monitoring", lifespan=lifespan)
    app.state.scenario = "healthy"
    app.state.probe_lock = asyncio.Lock()

    class Ticket(BaseModel):
        state: Literal["acknowledged", "resolved"]
        owner: str = ""

    @app.get("/synthetic/health")
    async def health():
        scenario = app.state.scenario
        if scenario.isdigit():
            return Response(status_code=int(scenario))
        if scenario == "database":
            return Response(status_code=503, headers={"X-Lab-Dependency": "database"})
        if scenario == "json":
            return PlainTextResponse("invalid upstream document", media_type="application/json")
        if scenario == "slow":
            await asyncio.sleep(.12)
        return {"status": "ok"}

    async def transport(request):
        scenario = app.state.scenario
        if scenario == "timeout":
            raise httpx.ReadTimeout("synthetic deadline", request=request)
        if scenario in {"network", "dns"}:
            error = httpx.ConnectError("synthetic connection failure", request=request)
            if scenario == "dns":
                import socket
                raise error from socket.gaierror("synthetic resolver failure")
            raise error
        return await httpx.ASGITransport(app=app).handle_async_request(request)

    async def probe():
        async with app.state.probe_lock:
            return await perform_probe()

    async def perform_probe():
        started = time.perf_counter()
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport), base_url="http://lab") as client:
            for attempt in range(retries + 1):
                try:
                    response = await asyncio.wait_for(client.get("/synthetic/health"), timeout=.5)
                    if response.is_error:
                        outcome = "database" if response.headers.get("X-Lab-Dependency") == "database" else str(response.status_code)
                    else:
                        try:
                            response.json()
                            outcome = "healthy"
                        except ValueError:
                            outcome = "json"
                except (httpx.ReadTimeout, TimeoutError):
                    outcome = "timeout"
                except httpx.ConnectError as error:
                    import socket
                    outcome = "dns" if isinstance(error.__cause__, socket.gaierror) else "network"
                if outcome not in TRANSIENT or attempt == retries:
                    break
                await asyncio.sleep(.025 * (2 ** attempt))
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        if outcome == "healthy" and elapsed >= 100:
            outcome = "slow"
        now = time.time()
        recovered = False
        with closing(db()) as con, con:
            con.execute("INSERT INTO probes VALUES (?, ?, ?, ?)", (now, outcome, elapsed, attempt + 1))
            if outcome != "healthy":
                severity = "critical" if outcome in {"database", "503", "network", "dns"} else "warning"
                result = con.execute("INSERT OR IGNORE INTO incidents(outcome,severity,opened,state) VALUES (?,?,?,'open')",
                                     (outcome, severity, now))
                if result.rowcount:
                    con.execute("INSERT INTO timeline VALUES (?,?,?)", (result.lastrowid, now, "detected"))
                if auto_recover_after and outcome in TRANSIENT:
                    recent = [row["outcome"] for row in con.execute(
                        "SELECT outcome FROM probes ORDER BY rowid DESC LIMIT ?", (auto_recover_after,)
                    )]
                    if recent == [outcome] * auto_recover_after:
                        incident = con.execute(
                            "SELECT id FROM incidents WHERE outcome=? AND closed IS NULL", (outcome,)
                        ).fetchone()
                        con.execute("INSERT INTO timeline VALUES (?,?,?)",
                                    (incident["id"], now, "synthetic service reset"))
                        recovered = True
        if recovered:
            app.state.scenario = "healthy"
        LOG.info(json.dumps({"event": "probe", "outcome": outcome, "latency_ms": elapsed,
                             "attempts": attempt + 1, "synthetic_reset": recovered}))
        return {"outcome": outcome, "latency_ms": elapsed, "attempts": attempt + 1,
                "synthetic_reset": recovered}

    async def schedule():
        while True:
            try:
                await probe()
            except Exception:
                LOG.exception("Scheduled probe failed")
            await asyncio.sleep(interval)

    @app.post("/api/scenarios/{name}")
    async def scenario(name: str):
        if name not in {*SCENARIOS, "healthy"}:
            raise HTTPException(404, "Unknown simulation")
        async with app.state.probe_lock:
            app.state.scenario = name
            return await perform_probe()

    @app.post("/api/recover")
    async def recover():
        return await scenario("healthy")

    @app.patch("/api/incidents/{ticket}")
    def update(ticket: int, change: Ticket):
        now = time.time()
        with closing(db()) as con, con:
            result = con.execute("UPDATE incidents SET state=?, owner=?, closed=? WHERE id=? AND closed IS NULL",
                                 (change.state, change.owner[:80], now if change.state == "resolved" else None, ticket))
            if not result.rowcount:
                raise HTTPException(404, "No active incident with that ID")
            con.execute("INSERT INTO timeline VALUES (?,?,?)", (ticket, now, change.state))
        return {"state": change.state}

    @app.get("/api/report")
    def report():
        with closing(db()) as con:
            total, good = con.execute(
                "SELECT count(*),sum(outcome IN ('healthy','slow')) FROM probes WHERE at>=?",
                (time.time() - 86400,),
            ).fetchone()
            history = [dict(row) for row in con.execute("SELECT * FROM probes ORDER BY at DESC LIMIT 30")]
            incidents = [dict(row) for row in con.execute("SELECT * FROM incidents ORDER BY id DESC LIMIT 30")]
            for incident in incidents:
                incident["evidence"], incident["action"] = SCENARIOS[incident["outcome"]]
                incident["timeline"] = [
                    dict(row) for row in con.execute("SELECT at,action FROM timeline WHERE incident=? ORDER BY at", (incident["id"],))
                ]
        return {"scenarios": list(SCENARIOS), "samples_24h": total,
                "availability_24h": round(100 * good / total, 2) if total else None,
                "probes": history, "incidents": incidents}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics():
        with closing(db()) as con:
            rows = con.execute("SELECT outcome,count(*) FROM probes GROUP BY outcome").fetchall()
            last = con.execute("SELECT latency FROM probes ORDER BY at DESC LIMIT 1").fetchone()
        counts = "".join(f'lab_probe_total{{outcome="{outcome}"}} {count}\n' for outcome, count in rows)
        return "# TYPE lab_probe_total counter\n" + counts + (
            f"# TYPE lab_last_latency_milliseconds gauge\nlab_last_latency_milliseconds {last[0]}\n" if last else ""
        )

    @app.get("/")
    def dashboard():
        return FileResponse(Path(__file__).with_name("dashboard.html"))

    return app


app = create_app(interval=max(0, int(os.environ.get("PROBE_INTERVAL", "5"))),
                 retries=max(0, min(3, int(os.environ.get("PROBE_RETRIES", "1")))),
                 auto_recover_after=max(0, min(10, int(os.environ.get("AUTO_RECOVER_AFTER", "0")))))
