import os
import time
from datetime import datetime, timedelta, timezone
from typing import List

import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

DATABASE_URL = os.getenv("DATABASE_URL")
app = FastAPI(title="Seat Service", version="1.0.0")


class ReserveRequest(BaseModel):
    reservation_id: str
    concert_id: int
    user_email: str
    seat_codes: List[str] = Field(min_length=1, max_length=6)
    seconds: int = Field(default=120, ge=30, le=600)


class ReservationRef(BaseModel):
    reservation_id: str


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
                CREATE TABLE IF NOT EXISTS seats (
                    id BIGSERIAL PRIMARY KEY,
                    concert_id INTEGER NOT NULL,
                    seat_code TEXT NOT NULL,
                    section TEXT NOT NULL,
                    price NUMERIC(10,2) NOT NULL,
                    status TEXT NOT NULL DEFAULT 'AVAILABLE',
                    reservation_id TEXT,
                    reserved_by TEXT,
                    reserved_until TIMESTAMPTZ,
                    UNIQUE(concert_id, seat_code)
                )
                """
            )
            for concert_id in range(1, 9):
                seats = []
                for row in ("A", "B"):
                    for n in range(1, 9):
                        seats.append((concert_id, f"{row}{n}", "VIP", 1650 + concert_id * 35))
                for row in ("C", "D"):
                    for n in range(1, 11):
                        seats.append((concert_id, f"{row}{n}", "GENERAL", 850 + concert_id * 30))
                cur.executemany(
                    """
                    INSERT INTO seats (concert_id, seat_code, section, price)
                    VALUES (%s,%s,%s,%s)
                    ON CONFLICT (concert_id, seat_code) DO NOTHING
                    """,
                    seats,
                )


def cleanup_expired(cur):
    cur.execute(
        """
        UPDATE seats
        SET status='AVAILABLE', reservation_id=NULL, reserved_by=NULL, reserved_until=NULL
        WHERE status='RESERVED' AND reserved_until IS NOT NULL AND reserved_until < NOW()
        """
    )


init_db()


@app.get("/health")
def health():
    return {"service": "seats", "status": "UP"}


@app.get("/concerts/{concert_id}/seats")
def list_seats(concert_id: int):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cleanup_expired(cur)
            cur.execute(
                """
                SELECT seat_code, section, price, status, reserved_by, reserved_until
                FROM seats WHERE concert_id=%s
                ORDER BY LEFT(seat_code,1), LENGTH(seat_code), seat_code
                """,
                (concert_id,),
            )
            rows = cur.fetchall()
    return [
        {
            "seat_code": r[0], "section": r[1], "price": float(r[2]), "status": r[3],
            "reserved_by": r[4], "reserved_until": r[5].isoformat() if r[5] else None
        }
        for r in rows
    ]


@app.post("/internal/seats/reserve")
def reserve(req: ReserveRequest):
    codes = sorted(set(code.upper() for code in req.seat_codes))
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cleanup_expired(cur)
                cur.execute(
                    """
                    SELECT seat_code, section, price, status
                    FROM seats
                    WHERE concert_id=%s AND seat_code = ANY(%s)
                    FOR UPDATE
                    """,
                    (req.concert_id, codes),
                )
                rows = cur.fetchall()
                found = {r[0]: r for r in rows}
                missing = [c for c in codes if c not in found]
                if missing:
                    raise HTTPException(404, f"Seats not found: {', '.join(missing)}")
                unavailable = [r[0] for r in rows if r[3] != "AVAILABLE"]
                if unavailable:
                    raise HTTPException(409, f"Seats unavailable: {', '.join(unavailable)}")
                expires = datetime.now(timezone.utc) + timedelta(seconds=req.seconds)
                cur.execute(
                    """
                    UPDATE seats
                    SET status='RESERVED', reservation_id=%s, reserved_by=%s, reserved_until=%s
                    WHERE concert_id=%s AND seat_code = ANY(%s)
                    """,
                    (req.reservation_id, req.user_email, expires, req.concert_id, codes),
                )
                total = sum(float(r[2]) for r in rows)
    return {
        "reservation_id": req.reservation_id,
        "seat_codes": codes,
        "total": total,
        "expires_at": expires.isoformat(),
    }


@app.post("/internal/seats/release")
def release(req: ReservationRef):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE seats SET status='AVAILABLE', reservation_id=NULL, reserved_by=NULL, reserved_until=NULL
                WHERE reservation_id=%s AND status='RESERVED'
                """,
                (req.reservation_id,),
            )
            count = cur.rowcount
    return {"released": count}


@app.post("/internal/seats/confirm")
def confirm(req: ReservationRef):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cleanup_expired(cur)
                cur.execute(
                    "SELECT seat_code FROM seats WHERE reservation_id=%s AND status='RESERVED' FOR UPDATE",
                    (req.reservation_id,),
                )
                rows = cur.fetchall()
                if not rows:
                    raise HTTPException(409, "Reservation no longer owns reserved seats")
                cur.execute(
                    """
                    UPDATE seats SET status='SOLD', reserved_until=NULL
                    WHERE reservation_id=%s AND status='RESERVED'
                    """,
                    (req.reservation_id,),
                )
    return {"confirmed": [r[0] for r in rows]}


@app.post("/internal/seats/cancel-sale")
def cancel_sale(req: ReservationRef):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE seats SET status='AVAILABLE', reservation_id=NULL, reserved_by=NULL, reserved_until=NULL
                WHERE reservation_id=%s AND status='SOLD'
                """,
                (req.reservation_id,),
            )
            count = cur.rowcount
    return {"released_sold_seats": count}
