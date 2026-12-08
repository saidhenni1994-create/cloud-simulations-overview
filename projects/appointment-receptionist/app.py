"""Synthetic appointment and receptionist lab."""
import asyncio
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from datetime import date, datetime, timezone
from pathlib import Path
from secrets import compare_digest
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

LOG = logging.getLogger("uvicorn.error")
DDL = """
CREATE TABLE IF NOT EXISTS bookings(id INTEGER PRIMARY KEY, patient TEXT, provider TEXT,
    slot INTEGER, state TEXT DEFAULT 'booked');
CREATE UNIQUE INDEX IF NOT EXISTS active_slot ON bookings(provider,slot) WHERE state='booked';
CREATE TABLE IF NOT EXISTS notification(id INTEGER PRIMARY KEY, booking INTEGER, type TEXT,
    due INTEGER, sent INTEGER, UNIQUE(booking,type));
"""

class Login(BaseModel):
    role: Literal["receptionist", "admin"]
    password: str

class Booking(BaseModel):
    patient: Literal["Patient-A", "Patient-B", "Patient-C"]
    provider: Literal["Clinic-1", "Clinic-2"]
    slot: datetime

class Reschedule(BaseModel):
    slot: datetime


class Interaction(BaseModel):
    intent: Literal["book", "cancel", "hours", "other"]


def create_app(database=None, credentials=None, dispatch_interval=0):
    database = database or os.getenv("BOOKING_DB", "appointments.db")
    tokens = {}
    scheme = HTTPBearer(auto_error=False)

    def db():
        conn = sqlite3.connect(database)
        conn.row_factory = sqlite3.Row
        return conn

    async def dispatch_loop():
        while True:
            await asyncio.sleep(dispatch_interval)
            try:
                await asyncio.to_thread(dispatch_due)
            except sqlite3.Error:
                LOG.exception("Scheduled notification dispatch failed")

    @asynccontextmanager
    async def lifespan(app):
        with closing(db()) as conn:
            conn.executescript(DDL)
        task = asyncio.create_task(dispatch_loop()) if dispatch_interval else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(title="Appointment Receptionist", lifespan=lifespan)

    def role(auth: HTTPAuthorizationCredentials | None = Depends(scheme)):
        identity = tokens.get(auth.credentials) if auth else None
        if not identity or identity[1] <= time.monotonic():
            raise HTTPException(401, "Sign in required", headers={"WWW-Authenticate": "Bearer"})
        return identity[0]

    def admin(current=Depends(role)):
        if current != "admin":
            raise HTTPException(403, "Administrator role required")

    @app.post("/api/login")
    def login(payload: Login):
        users = credentials if credentials is not None else {
            "admin": os.getenv("ADMIN_PASSWORD"), "receptionist": os.getenv("RECEPTION_PASSWORD"),
        }
        expected = users.get(payload.role)
        if not expected or not compare_digest(expected.encode(), payload.password.encode()):
            raise HTTPException(401, "Invalid login")
        now = time.monotonic()
        for token in list(tokens):
            if tokens.get(token, ("", now))[1] <= now:
                tokens.pop(token, None)
        token = secrets.token_urlsafe(32)
        tokens[token] = (payload.role, now + 3600)
        return {"token": token}

    @app.post("/api/reception", dependencies=[Depends(role)])
    def reception(payload: Interaction):
        responses = {"book": "Choose a synthetic patient, clinic, and future UTC slot.",
                     "cancel": "Select a booking and cancel it from the appointment list.",
                     "hours": "This demo accepts appointments at future half-hour UTC slots.",
                     "other": "A human receptionist should handle this request."}
        return {"reply": responses[payload.intent]}

    def validated_slot(value):
        if value.utcoffset() is None:
            raise HTTPException(422, "Provide a timezone")
        slot = int(value.timestamp())
        if slot <= time.time() or slot % 1800 or value.microsecond:
            raise HTTPException(422, "Choose a future half-hour slot")
        return slot

    def schedule(conn, booking, slot, now):
        conn.executemany("INSERT INTO notification(booking,type,due) VALUES (?,?,?)",
                         [(booking, "confirmation", now), (booking, "reminder", max(now, slot - 3600))])

    @app.post("/api/bookings", status_code=201, dependencies=[Depends(role)])
    def book(payload: Booking):
        slot = validated_slot(payload.slot)
        now = int(time.time())
        try:
            with closing(db()) as conn, conn:
                booking = conn.execute("INSERT INTO bookings(patient,provider,slot) VALUES (?,?,?)",
                                       (payload.patient, payload.provider, slot)).lastrowid
                schedule(conn, booking, slot, now)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Slot already booked") from exc
        LOG.info(json.dumps({"event": "booking_created", "booking_id": booking}))
        return {"id": booking, "state": "booked"}

    def booking_filter(q, state, provider, day):
        terms = ["1=1"]
        values = []
        if q and q.strip():
            terms.append("(instr(lower(patient),lower(?))>0 OR instr(lower(provider),lower(?))>0 OR CAST(id AS TEXT)=?)")
            values.extend([q.strip()] * 3)
        if state:
            terms.append("state=?")
            values.append(state)
        if provider:
            terms.append("provider=?")
            values.append(provider)
        if day:
            terms.append("date(slot,'unixepoch')=?")
            values.append(day.isoformat())
        return " AND ".join(terms), values

    @app.get("/api/bookings", dependencies=[Depends(role)])
    def bookings(q: str = Query("", max_length=80), state: Literal["booked", "cancelled"] | None = None,
                 provider: Literal["Clinic-1", "Clinic-2"] | None = None, day: date | None = None,
                 offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
        clause, values = booking_filter(q, state, provider, day)
        with closing(db()) as conn:
            return [
                dict(row) | {"slot": datetime.fromtimestamp(row["slot"], timezone.utc).isoformat()}
                for row in conn.execute(
                    f"SELECT * FROM bookings WHERE {clause} ORDER BY slot,id LIMIT ? OFFSET ?",
                    [*values, limit, offset],
                )
            ]

    @app.patch("/api/bookings/{booking}", dependencies=[Depends(role)])
    def reschedule(booking: int, payload: Reschedule):
        slot = validated_slot(payload.slot)
        now = int(time.time())
        try:
            with closing(db()) as conn, conn:
                # Take a write reservation before reading the prior slot.
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT slot FROM bookings WHERE id=? AND state='booked'", (booking,)).fetchone()
                if not row:
                    raise HTTPException(404, "Active booking not found")
                if row["slot"] != slot:
                    conn.execute("UPDATE bookings SET slot=? WHERE id=?", (slot, booking))
                    conn.execute("""INSERT INTO notification(booking,type,due) VALUES (?,?,?)
                                 ON CONFLICT(booking,type) DO UPDATE SET due=excluded.due,sent=NULL""",
                                 (booking, "reminder", max(now, slot - 3600)))
                    conn.execute("""INSERT INTO notification(booking,type,due) VALUES (?,?,?)
                                 ON CONFLICT(booking,type) DO UPDATE SET due=excluded.due,sent=NULL""",
                                 (booking, "reschedule", now))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Slot already booked") from exc
        LOG.info(json.dumps({"event": "booking_rescheduled", "booking_id": booking}))
        return {"id": booking, "state": "booked"}

    @app.delete("/api/bookings/{booking}", dependencies=[Depends(role)])
    def cancel(booking: int):
        with closing(db()) as conn, conn:
            if not conn.execute("UPDATE bookings SET state='cancelled' WHERE id=? AND state='booked'", (booking,)).rowcount:
                raise HTTPException(404, "Active booking not found")
            conn.execute("DELETE FROM notification WHERE booking=? AND sent IS NULL", (booking,))
        LOG.info(json.dumps({"event": "booking_cancelled", "booking_id": booking}))
        return {"state": "cancelled"}

    def dispatch_due():
        now = int(time.time())
        with closing(db()) as conn, conn:
            delivered = conn.execute("UPDATE notification SET sent=? WHERE sent IS NULL AND due<=?", (now, now)).rowcount
        LOG.info(json.dumps({"event": "simulated_notifications", "count": delivered}))
        return {"simulated_deliveries": delivered}

    app.post("/api/notifications/dispatch", dependencies=[Depends(admin)])(dispatch_due)

    @app.get("/api/report", dependencies=[Depends(admin)])
    def report(q: str = Query("", max_length=80), state: Literal["booked", "cancelled"] | None = None,
               provider: Literal["Clinic-1", "Clinic-2"] | None = None, day: date | None = None):
        clause, values = booking_filter(q, state, provider, day)
        with closing(db()) as conn:
            states = dict(conn.execute(f"SELECT state,count(*) FROM bookings WHERE {clause} GROUP BY state", values))
            clinics = dict(conn.execute(f"SELECT provider,count(*) FROM bookings WHERE {clause} GROUP BY provider", values))
            dates = dict(conn.execute(f"""SELECT date(slot,'unixepoch'),count(*) FROM bookings
                         WHERE {clause} GROUP BY 1 ORDER BY 1 DESC LIMIT 14""", values))
            counts = dict(conn.execute(f"""SELECT type,count(*) FROM notification WHERE sent IS NOT NULL
                          AND booking IN (SELECT id FROM bookings WHERE {clause}) GROUP BY type""", values))
        return {"bookings": states, "simulated_deliveries": counts, "by_clinic": clinics,
                "by_date": dict(sorted(dates.items()))}

    @app.get("/health")
    def health():
        with closing(db()) as conn:
            conn.execute("SELECT 1 FROM bookings LIMIT 1")
        return {"status": "ok"}

    @app.get("/")
    def dashboard():
        return FileResponse(Path(__file__).with_name("dashboard.html"))

    return app


app = create_app(dispatch_interval=max(0, int(os.getenv("NOTIFICATION_INTERVAL", "15"))))
