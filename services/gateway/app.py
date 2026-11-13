import os
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="TicketHub API Gateway", version="1.0.0")

URLS = {
    "concerts": os.getenv("CONCERTS_URL", "http://concerts:8000"),
    "seats": os.getenv("SEATS_URL", "http://seats:8000"),
    "reservations": os.getenv("RESERVATIONS_URL", "http://reservations:8000"),
    "orders": os.getenv("ORDERS_URL", "http://orders:8000"),
    "payments": os.getenv("PAYMENTS_URL", "http://payments:8000"),
    "tickets": os.getenv("TICKETS_URL", "http://tickets:8000"),
    "users": os.getenv("USERS_URL", "http://users:8000"),
    "recommendations": os.getenv("RECOMMENDATIONS_URL", "http://recommendations:8000"),
    "saga": os.getenv("SAGA_URL", "http://saga:8000"),
    "notifications": os.getenv("NOTIFICATIONS_URL", "http://notifications:8000"),
    "monitor": os.getenv("MONITOR_URL", "http://monitor:8000"),
}

breaker = {"failures": 0, "open_until": 0.0}
BREAKER_THRESHOLD = 3
BREAKER_SECONDS = 20


def remote(method, service, path, **kwargs):
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.request(method, f"{URLS[service]}{path}", **kwargs)
    except httpx.RequestError as exc:
        return JSONResponse(
            status_code=503,
            content={"detail": f"{service} service unavailable", "error": exc.__class__.__name__},
        )
    try:
        content = response.json()
    except Exception:
        content = {"detail": response.text}
    return JSONResponse(status_code=response.status_code, content=content)


@app.get("/health")
def health():
    return {"service": "gateway", "status": "UP"}


@app.get("/api/concerts")
def concerts():
    return remote("GET", "concerts", "/concerts")


@app.get("/api/concerts/{concert_id}")
def concert(concert_id: int):
    return remote("GET", "concerts", f"/concerts/{concert_id}")


@app.get("/api/concerts/{concert_id}/seats")
def seats(concert_id: int):
    return remote("GET", "seats", f"/concerts/{concert_id}/seats")


@app.post("/api/reservations")
async def create_reservation(request: Request):
    body = await request.json()
    return remote("POST", "reservations", "/reservations", json=body)


@app.post("/api/checkout")
async def checkout(request: Request):
    body = await request.json()
    return remote("POST", "saga", "/checkout", json=body)


@app.post("/api/cancellations/{order_id}")
def cancel(order_id: str):
    return remote("POST", "saga", f"/cancellations/{order_id}")


@app.get("/api/tickets")
def tickets(user_email: str):
    return remote("GET", "tickets", "/tickets", params={"user_email": user_email})


@app.get("/api/orders")
def orders(user_email: str):
    return remote("GET", "orders", "/orders", params={"user_email": user_email})


@app.post("/api/users")
async def users(request: Request):
    body = await request.json()
    return remote("POST", "users", "/users", json=body)


@app.get("/api/users/{email}")
def user(email: str):
    return remote("GET", "users", f"/users/{email}")


@app.get("/api/recommendations")
def recommendations(concert_id: int):
    now = time.time()
    if breaker["open_until"] > now:
        return JSONResponse(
            status_code=503,
            content={
                "detail": "recommendations temporarily disabled by circuit breaker",
                "circuit": "OPEN",
                "retry_in": int(breaker["open_until"] - now),
            },
        )
    try:
        with httpx.Client(timeout=2.0) as client:
            r = client.get(f"{URLS['recommendations']}/recommendations", params={"concert_id": concert_id})
        if r.status_code >= 500:
            raise RuntimeError("recommendation service error")
        breaker["failures"] = 0
        breaker["open_until"] = 0.0
        return JSONResponse(status_code=r.status_code, content=r.json())
    except Exception as exc:
        breaker["failures"] += 1
        if breaker["failures"] >= BREAKER_THRESHOLD:
            breaker["open_until"] = time.time() + BREAKER_SECONDS
        return JSONResponse(
            status_code=503,
            content={
                "detail": "recommendations unavailable",
                "circuit": "OPEN" if breaker["open_until"] > time.time() else "CLOSED",
                "failures": breaker["failures"],
            },
        )


@app.get("/api/system/status")
def system_status():
    status_response = remote("GET", "monitor", "/status")
    if isinstance(status_response, JSONResponse):
        try:
            import json
            data = json.loads(status_response.body.decode())
        except Exception:
            data = {"services": {}, "infrastructure": {}}
    else:
        data = status_response
    data["gateway"] = {
        "recommendations_circuit": "OPEN" if breaker["open_until"] > time.time() else "CLOSED",
        "recommendations_failures": breaker["failures"],
    }
    return JSONResponse(status_code=status_response.status_code if isinstance(status_response, JSONResponse) else 200, content=data)




@app.get("/api/system/topology")
def system_topology():
    return remote("GET", "monitor", "/topology")

@app.get("/api/notifications")
def notifications(user_email: str):
    return remote("GET", "notifications", "/notifications", params={"user_email": user_email})
