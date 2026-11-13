import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx
import pika
import psycopg
from fastapi import FastAPI

app = FastAPI(title="Monitor Service", version="2.0.0")
DATABASE_URL = os.getenv("DATABASE_URL")
RABBITMQ_URL = os.getenv("RABBITMQ_URL")

SERVICES = {
    "concerts": os.getenv("CONCERTS_URL"),
    "seats": os.getenv("SEATS_URL"),
    "reservations": os.getenv("RESERVATIONS_URL"),
    "orders": os.getenv("ORDERS_URL"),
    "payments": os.getenv("PAYMENTS_URL"),
    "tickets": os.getenv("TICKETS_URL"),
    "users": os.getenv("USERS_URL"),
    "recommendations": os.getenv("RECOMMENDATIONS_URL"),
    "saga": os.getenv("SAGA_URL"),
    "notifications": os.getenv("NOTIFICATIONS_URL"),
}

# Metadata used by the frontend to draw the live architecture map.
# The map is data-driven: React does not hard-code service status.
TOPOLOGY_NODES = [
    {"id": "frontend", "label": "React PWA", "kind": "client", "x": 500, "y": 45},
    {"id": "gateway", "label": "API Gateway", "kind": "gateway", "x": 500, "y": 130},
    {"id": "concerts", "label": "Concerts", "kind": "service", "x": 105, "y": 245},
    {"id": "users", "label": "Users", "kind": "service", "x": 260, "y": 245},
    {"id": "seats", "label": "Seats", "kind": "service", "x": 415, "y": 245},
    {"id": "reservations", "label": "Reservations", "kind": "service", "x": 580, "y": 245},
    {"id": "recommendations", "label": "Recommendations", "kind": "service", "x": 780, "y": 245},
    {"id": "saga", "label": "Saga", "kind": "orchestrator", "x": 500, "y": 355},
    {"id": "orders", "label": "Orders + Outbox", "kind": "service", "x": 180, "y": 465},
    {"id": "payments", "label": "Payments", "kind": "service", "x": 360, "y": 465},
    {"id": "tickets", "label": "Tickets", "kind": "service", "x": 540, "y": 465},
    {"id": "rabbitmq", "label": "RabbitMQ", "kind": "broker", "x": 720, "y": 465},
    {"id": "notifications", "label": "Notifications", "kind": "service", "x": 875, "y": 465},
    {"id": "postgres", "label": "PostgreSQL", "kind": "database", "x": 500, "y": 565},
]

TOPOLOGY_EDGES = [
    {"from": "frontend", "to": "gateway", "label": "HTTP/JSON"},
    {"from": "gateway", "to": "concerts"},
    {"from": "gateway", "to": "users"},
    {"from": "gateway", "to": "seats"},
    {"from": "gateway", "to": "reservations"},
    {"from": "gateway", "to": "recommendations"},
    {"from": "gateway", "to": "saga"},
    {"from": "reservations", "to": "seats", "label": "reserve/release"},
    {"from": "saga", "to": "reservations"},
    {"from": "saga", "to": "orders"},
    {"from": "saga", "to": "payments"},
    {"from": "saga", "to": "tickets"},
    {"from": "saga", "to": "concerts"},
    {"from": "orders", "to": "rabbitmq", "label": "Outbox events"},
    {"from": "rabbitmq", "to": "notifications", "label": "AMQP"},
    {"from": "concerts", "to": "postgres"},
    {"from": "users", "to": "postgres"},
    {"from": "seats", "to": "postgres"},
    {"from": "reservations", "to": "postgres"},
    {"from": "orders", "to": "postgres"},
    {"from": "payments", "to": "postgres"},
    {"from": "tickets", "to": "postgres"},
]


def check_http(name, url):
    if not url:
        return name, {"status": "UNKNOWN"}
    try:
        r = httpx.get(f"{url}/health", timeout=1.5)
        return name, {"status": "UP" if r.status_code == 200 else "DOWN", "code": r.status_code}
    except Exception as exc:
        return name, {"status": "DOWN", "error": exc.__class__.__name__}


def check_postgres():
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return {"status": "UP"}
    except Exception as exc:
        return {"status": "DOWN", "error": exc.__class__.__name__}


def check_rabbit():
    try:
        params = pika.URLParameters(RABBITMQ_URL)
        params.heartbeat = 10
        connection = pika.BlockingConnection(params)
        connection.close()
        return {"status": "UP"}
    except Exception as exc:
        return {"status": "DOWN", "error": exc.__class__.__name__}


def current_status():
    result = {}
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(check_http, name, url) for name, url in SERVICES.items()]
        for future in as_completed(futures):
            name, data = future.result()
            result[name] = data
    return {
        "services": result,
        "infrastructure": {
            "postgres": check_postgres(),
            "rabbitmq": check_rabbit(),
        },
    }


@app.get("/health")
def health():
    return {"service": "monitor", "status": "UP"}


@app.get("/status")
def status():
    return current_status()


@app.get("/topology")
def topology():
    status_data = current_status()
    states = {
        **{name: data.get("status", "UNKNOWN") for name, data in status_data["services"].items()},
        **{name: data.get("status", "UNKNOWN") for name, data in status_data["infrastructure"].items()},
        "frontend": "UP",
        "gateway": "UP",
    }
    nodes = [{**node, "status": states.get(node["id"], "UNKNOWN")} for node in TOPOLOGY_NODES]
    return {"nodes": nodes, "edges": TOPOLOGY_EDGES, "status": status_data}
