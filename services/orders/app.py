import json
import os
import threading
import time
import uuid

import pika
import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

DATABASE_URL = os.getenv("DATABASE_URL")
RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
QUEUE = "tickethub.events"
app = FastAPI(title="Order Service", version="1.0.0")


class CreateOrder(BaseModel):
    reservation_id: str
    user_email: str
    concert_id: int
    total: float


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
                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY,
                    reservation_id TEXT NOT NULL,
                    user_email TEXT NOT NULL,
                    concert_id INTEGER NOT NULL,
                    total NUMERIC(10,2) NOT NULL,
                    status TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS outbox (
                    id BIGSERIAL PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    payload JSONB NOT NULL,
                    published BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    published_at TIMESTAMPTZ
                )
                """
            )


init_db()


def get_order(order_id: str):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id,reservation_id,user_email,concert_id,total,status,created_at,updated_at FROM orders WHERE id=%s",
                (order_id,),
            )
            r = cur.fetchone()
    if not r:
        raise HTTPException(404, "Order not found")
    return {
        "id": r[0], "reservation_id": r[1], "user_email": r[2], "concert_id": r[3],
        "total": float(r[4]), "status": r[5], "created_at": r[6].isoformat(), "updated_at": r[7].isoformat()
    }


def outbox_worker():
    while True:
        connection = None
        try:
            params = pika.URLParameters(RABBITMQ_URL)
            params.heartbeat = 30
            params.blocked_connection_timeout = 60
            connection = pika.BlockingConnection(params)
            channel = connection.channel()
            channel.queue_declare(queue=QUEUE, durable=True)

            while connection.is_open:
                event_published = False

                with psycopg.connect(DATABASE_URL) as conn:
                    with conn.transaction():
                        with conn.cursor() as cur:
                            cur.execute(
                                """
                                SELECT id,event_type,payload FROM outbox
                                WHERE published=FALSE ORDER BY id
                                FOR UPDATE SKIP LOCKED LIMIT 1
                                """
                            )
                            row = cur.fetchone()

                            if row:
                                event_id, event_type, payload = row
                                body = json.dumps(
                                    {"event_type": event_type, "payload": payload},
                                    default=str,
                                )
                                channel.basic_publish(
                                    exchange="",
                                    routing_key=QUEUE,
                                    body=body.encode(),
                                    properties=pika.BasicProperties(delivery_mode=2),
                                )
                                cur.execute(
                                    "UPDATE outbox SET published=TRUE,published_at=NOW() WHERE id=%s",
                                    (event_id,),
                                )
                                event_published = True

                # BlockingConnection necesita procesar eventos de red para
                # enviar/recibir heartbeats incluso cuando el Outbox esta vacio.
                connection.process_data_events(time_limit=0.2)

                if not event_published:
                    time.sleep(0.8)

        except Exception as exc:
            print(f"Outbox publisher retry: {exc}", flush=True)
            time.sleep(2)
        finally:
            try:
                if connection and connection.is_open:
                    connection.close()
            except Exception:
                pass


threading.Thread(target=outbox_worker, daemon=True).start()


@app.get("/health")
def health():
    return {"service": "orders", "status": "UP"}


@app.post("/internal/orders", status_code=201)
def create_order(req: CreateOrder):
    order_id = str(uuid.uuid4())
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO orders (id,reservation_id,user_email,concert_id,total,status)
                VALUES (%s,%s,%s,%s,%s,'PENDING')
                """,
                (order_id, req.reservation_id, req.user_email, req.concert_id, req.total),
            )
    return get_order(order_id)


@app.get("/internal/orders/{order_id}")
def internal_get(order_id: str):
    return get_order(order_id)


@app.post("/internal/orders/{order_id}/complete")
def complete(order_id: str):
    order = get_order(order_id)
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("UPDATE orders SET status='COMPLETED',updated_at=NOW() WHERE id=%s", (order_id,))
                payload = {**order, "status": "COMPLETED"}
                cur.execute(
                    "INSERT INTO outbox (event_type,payload) VALUES ('order.completed',%s::jsonb)",
                    (json.dumps(payload),),
                )
    return get_order(order_id)


@app.post("/internal/orders/{order_id}/cancel")
def cancel(order_id: str):
    order = get_order(order_id)
    if order["status"] == "CANCELLED":
        return order
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("UPDATE orders SET status='CANCELLED',updated_at=NOW() WHERE id=%s", (order_id,))
                payload = {**order, "status": "CANCELLED"}
                cur.execute(
                    "INSERT INTO outbox (event_type,payload) VALUES ('order.cancelled',%s::jsonb)",
                    (json.dumps(payload),),
                )
    return get_order(order_id)


@app.get("/orders")
def list_orders(user_email: str | None = None):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            if user_email:
                cur.execute(
                    "SELECT id,reservation_id,user_email,concert_id,total,status,created_at,updated_at FROM orders WHERE user_email=%s ORDER BY created_at DESC",
                    (user_email,),
                )
            else:
                cur.execute("SELECT id,reservation_id,user_email,concert_id,total,status,created_at,updated_at FROM orders ORDER BY created_at DESC LIMIT 50")
            rows = cur.fetchall()
    return [
        {"id":r[0],"reservation_id":r[1],"user_email":r[2],"concert_id":r[3],"total":float(r[4]),"status":r[5],"created_at":r[6].isoformat(),"updated_at":r[7].isoformat()}
        for r in rows
    ]
