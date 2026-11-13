import os
import time
import uuid
from typing import List

import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

DATABASE_URL = os.getenv("DATABASE_URL")
app = FastAPI(title="Ticket Service", version="1.0.0")


class IssueTickets(BaseModel):
    order_id: str
    reservation_id: str
    user_email: str
    concert_id: int
    concert_title: str
    venue: str
    event_date: str
    seat_codes: List[str]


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
                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    reservation_id TEXT NOT NULL,
                    user_email TEXT NOT NULL,
                    concert_id INTEGER NOT NULL,
                    concert_title TEXT NOT NULL,
                    venue TEXT NOT NULL,
                    event_date TIMESTAMPTZ NOT NULL,
                    seat_code TEXT NOT NULL,
                    qr_token TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'VALID',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    UNIQUE(order_id, seat_code)
                )
                """
            )


init_db()


def row_to_dict(r):
    return {
        "id":r[0],"order_id":r[1],"reservation_id":r[2],"user_email":r[3],
        "concert_id":r[4],"concert_title":r[5],"venue":r[6],"event_date":r[7].isoformat(),
        "seat_code":r[8],"qr_token":r[9],"status":r[10],"created_at":r[11].isoformat()
    }


@app.get("/health")
def health():
    return {"service": "tickets", "status": "UP"}


@app.post("/internal/tickets/issue", status_code=201)
def issue(req: IssueTickets):
    created = []
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                for seat_code in req.seat_codes:
                    ticket_id = str(uuid.uuid4())
                    qr_token = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO tickets
                        (id,order_id,reservation_id,user_email,concert_id,concert_title,venue,event_date,seat_code,qr_token,status)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'VALID')
                        ON CONFLICT (order_id, seat_code) DO NOTHING
                        RETURNING id,order_id,reservation_id,user_email,concert_id,concert_title,venue,event_date,seat_code,qr_token,status,created_at
                        """,
                        (
                            ticket_id, req.order_id, req.reservation_id, req.user_email, req.concert_id,
                            req.concert_title, req.venue, req.event_date, seat_code, qr_token
                        ),
                    )
                    row = cur.fetchone()
                    if row:
                        created.append(row_to_dict(row))
    if not created:
        raise HTTPException(409, "Tickets already issued or could not be created")
    return {"tickets": created}


@app.post("/internal/tickets/revoke/{order_id}")
def revoke(order_id: str):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE tickets SET status='REVOKED' WHERE order_id=%s AND status='VALID'", (order_id,))
            count = cur.rowcount
    return {"revoked": count}


@app.get("/tickets")
def list_tickets(user_email: str):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id,order_id,reservation_id,user_email,concert_id,concert_title,venue,event_date,seat_code,qr_token,status,created_at
                FROM tickets WHERE user_email=%s ORDER BY event_date, seat_code
                """,
                (user_email,),
            )
            rows = cur.fetchall()
    return [row_to_dict(r) for r in rows]
