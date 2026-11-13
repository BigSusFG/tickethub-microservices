import os
import time
import uuid

import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

DATABASE_URL = os.getenv("DATABASE_URL")
app = FastAPI(title="Payment Service", version="1.0.0")


class Charge(BaseModel):
    order_id: str
    user_email: str
    amount: float
    method: str = "CARD"
    force_fail: bool = False


class Refund(BaseModel):
    order_id: str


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
                CREATE TABLE IF NOT EXISTS payments (
                    id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    user_email TEXT NOT NULL,
                    amount NUMERIC(10,2) NOT NULL,
                    method TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )


init_db()


@app.get("/health")
def health():
    return {"service": "payments", "status": "UP"}


@app.post("/internal/payments/charge")
def charge(req: Charge):
    payment_id = str(uuid.uuid4())
    status = "FAILED" if req.force_fail else "PAID"
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO payments (id,order_id,user_email,amount,method,status)
                VALUES (%s,%s,%s,%s,%s,%s)
                """,
                (payment_id, req.order_id, req.user_email, req.amount, req.method, status),
            )
    if status == "FAILED":
        raise HTTPException(402, "Simulated payment rejection")
    return {"payment_id": payment_id, "order_id": req.order_id, "status": status, "amount": req.amount}


@app.post("/internal/payments/refund")
def refund(req: Refund):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE payments SET status='REFUNDED',updated_at=NOW()
                WHERE order_id=%s AND status='PAID'
                RETURNING id, amount
                """,
                (req.order_id,),
            )
            row = cur.fetchone()
    if not row:
        return {"order_id": req.order_id, "status": "NO_PAYMENT_TO_REFUND"}
    return {"payment_id": row[0], "order_id": req.order_id, "amount": float(row[1]), "status": "REFUNDED"}


@app.get("/internal/payments/by-order/{order_id}")
def by_order(order_id: str):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id,order_id,user_email,amount,method,status,created_at,updated_at FROM payments WHERE order_id=%s ORDER BY created_at DESC LIMIT 1",
                (order_id,),
            )
            r = cur.fetchone()
    if not r:
        raise HTTPException(404, "Payment not found")
    return {"id":r[0],"order_id":r[1],"user_email":r[2],"amount":float(r[3]),"method":r[4],"status":r[5],"created_at":r[6].isoformat(),"updated_at":r[7].isoformat()}
