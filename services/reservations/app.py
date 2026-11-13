import os
import time
import uuid
from datetime import datetime, timezone
from typing import List

import httpx
import psycopg
from psycopg.types.json import Jsonb
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

DATABASE_URL = os.getenv("DATABASE_URL")
SEATS_URL = os.getenv("SEATS_URL", "http://seats:8000")
RESERVATION_SECONDS = 120
app = FastAPI(title="Reservation Service", version="1.0.0")


class CreateReservation(BaseModel):
    user_email: str
    concert_id: int
    seat_codes: List[str] = Field(min_length=1, max_length=6)


def connect_retry():
    last = None
    for _ in range(30):
        try:
            return psycopg.connect(DATABASE_URL)
        except Exception as exc:
            last = exc
            time.sleep(1)
    raise last


def init_db():
    with connect_retry() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS reservations (
                    id TEXT PRIMARY KEY,
                    user_email TEXT NOT NULL,
                    concert_id INTEGER NOT NULL,
                    seat_codes JSONB NOT NULL,
                    total NUMERIC(10,2) NOT NULL,
                    status TEXT NOT NULL,
                    expires_at TIMESTAMPTZ NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )


init_db()


def call(method, path, **kwargs):
    try:
        with httpx.Client(timeout=4.0) as client:
            response = client.request(method, f"{SEATS_URL}{path}", **kwargs)
    except httpx.RequestError as exc:
        raise HTTPException(503, f"Seat service unavailable: {exc.__class__.__name__}")
    if response.status_code >= 400:
        detail = response.json().get("detail", response.text)
        raise HTTPException(response.status_code, detail)
    return response.json()


def row_to_dict(r):
    return {
        "id": r[0], "user_email": r[1], "concert_id": r[2], "seat_codes": r[3],
        "total": float(r[4]), "status": r[5], "expires_at": r[6].isoformat(),
        "created_at": r[7].isoformat()
    }


def fetch_reservation(reservation_id: str):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, user_email, concert_id, seat_codes, total, status, expires_at, created_at
                FROM reservations WHERE id=%s
                """,
                (reservation_id,),
            )
            r = cur.fetchone()
            if not r:
                raise HTTPException(404, "Reservation not found")
            if r[5] == "ACTIVE" and r[6] < datetime.now(timezone.utc):
                try:
                    call("POST", "/internal/seats/release", json={"reservation_id": reservation_id})
                finally:
                    cur.execute("UPDATE reservations SET status='EXPIRED' WHERE id=%s", (reservation_id,))
                cur.execute(
                    """
                    SELECT id, user_email, concert_id, seat_codes, total, status, expires_at, created_at
                    FROM reservations WHERE id=%s
                    """,
                    (reservation_id,),
                )
                r = cur.fetchone()
    return row_to_dict(r)


@app.get("/health")
def health():
    return {"service": "reservations", "status": "UP"}


@app.post("/reservations", status_code=201)
def create_reservation(req: CreateReservation):
    reservation_id = str(uuid.uuid4())
    seat_result = call(
        "POST",
        "/internal/seats/reserve",
        json={
            "reservation_id": reservation_id,
            "concert_id": req.concert_id,
            "user_email": req.user_email,
            "seat_codes": req.seat_codes,
            "seconds": RESERVATION_SECONDS,
        },
    )
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO reservations (id, user_email, concert_id, seat_codes, total, status, expires_at)
                    VALUES (%s,%s,%s,%s,%s,'ACTIVE',%s)
                    """,
                    (
                        reservation_id, req.user_email, req.concert_id,
                        Jsonb(seat_result["seat_codes"]), seat_result["total"], seat_result["expires_at"]
                    ),
                )
    except Exception:
        try:
            call("POST", "/internal/seats/release", json={"reservation_id": reservation_id})
        finally:
            raise
    return fetch_reservation(reservation_id)


@app.get("/internal/reservations/{reservation_id}")
def get_internal(reservation_id: str):
    return fetch_reservation(reservation_id)


@app.post("/internal/reservations/{reservation_id}/confirm")
def confirm(reservation_id: str):
    reservation = fetch_reservation(reservation_id)
    if reservation["status"] != "ACTIVE":
        raise HTTPException(409, f"Reservation is {reservation['status']}")
    call("POST", "/internal/seats/confirm", json={"reservation_id": reservation_id})
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE reservations SET status='COMPLETED' WHERE id=%s", (reservation_id,))
    return fetch_reservation(reservation_id)


@app.post("/internal/reservations/{reservation_id}/cancel")
def cancel(reservation_id: str):
    reservation = fetch_reservation(reservation_id)
    if reservation["status"] in ("CANCELLED", "EXPIRED"):
        return reservation
    if reservation["status"] == "ACTIVE":
        call("POST", "/internal/seats/release", json={"reservation_id": reservation_id})
    elif reservation["status"] == "COMPLETED":
        call("POST", "/internal/seats/cancel-sale", json={"reservation_id": reservation_id})
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE reservations SET status='CANCELLED' WHERE id=%s", (reservation_id,))
    return fetch_reservation(reservation_id)
