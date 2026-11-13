import os
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

RESERVATIONS_URL = os.getenv("RESERVATIONS_URL", "http://reservations:8000")
ORDERS_URL = os.getenv("ORDERS_URL", "http://orders:8000")
PAYMENTS_URL = os.getenv("PAYMENTS_URL", "http://payments:8000")
TICKETS_URL = os.getenv("TICKETS_URL", "http://tickets:8000")
CONCERTS_URL = os.getenv("CONCERTS_URL", "http://concerts:8000")
app = FastAPI(title="Saga Service", version="1.0.0")


class Checkout(BaseModel):
    reservation_id: str
    payment_method: str = "CARD"
    simulate_payment_failure: bool = False


def request(method, url, **kwargs):
    try:
        with httpx.Client(timeout=4.0) as client:
            return client.request(method, url, **kwargs)
    except httpx.RequestError as exc:
        raise HTTPException(503, f"Service unavailable: {url}") from exc


def json_or_text(resp):
    try:
        return resp.json()
    except Exception:
        return {"detail": resp.text}


@app.get("/health")
def health():
    return {"service":"saga","status":"UP"}


@app.post("/checkout")
def checkout(req: Checkout):
    steps = []
    reservation = request("GET", f"{RESERVATIONS_URL}/internal/reservations/{req.reservation_id}")
    if reservation.status_code != 200:
        raise HTTPException(reservation.status_code, json_or_text(reservation).get("detail", "Reservation error"))
    reservation = reservation.json()
    if reservation["status"] != "ACTIVE":
        raise HTTPException(409, f"Reservation is {reservation['status']}")
    steps.append({"step":"reservation","status":"OK"})

    order_resp = request(
        "POST",
        f"{ORDERS_URL}/internal/orders",
        json={
            "reservation_id": reservation["id"],
            "user_email": reservation["user_email"],
            "concert_id": reservation["concert_id"],
            "total": reservation["total"],
        },
    )
    if order_resp.status_code >= 400:
        raise HTTPException(order_resp.status_code, "Could not create order")
    order = order_resp.json()
    order_id = order["id"]
    steps.append({"step":"order","status":"OK","order_id":order_id})

    try:
        payment_resp = request(
            "POST",
            f"{PAYMENTS_URL}/internal/payments/charge",
            json={
                "order_id": order_id,
                "user_email": reservation["user_email"],
                "amount": reservation["total"],
                "method": req.payment_method,
                "force_fail": req.simulate_payment_failure,
            },
        )
        if payment_resp.status_code >= 400:
            raise RuntimeError(json_or_text(payment_resp).get("detail", "Payment failed"))
        payment = payment_resp.json()
        steps.append({"step":"payment","status":"OK"})
    except Exception as exc:
        steps.append({"step":"payment","status":"FAILED","detail":str(exc)})
        request("POST", f"{ORDERS_URL}/internal/orders/{order_id}/cancel")
        request("POST", f"{RESERVATIONS_URL}/internal/reservations/{reservation['id']}/cancel")
        steps.append({"step":"compensation","status":"OK","actions":["order_cancelled","reservation_released"]})
        raise HTTPException(409, {"message":"Saga compensated after payment failure","steps":steps})

    try:
        confirm_resp = request("POST", f"{RESERVATIONS_URL}/internal/reservations/{reservation['id']}/confirm")
        if confirm_resp.status_code >= 400:
            raise RuntimeError("Could not confirm reservation")
        steps.append({"step":"seat_confirmation","status":"OK"})

        concert_resp = request("GET", f"{CONCERTS_URL}/concerts/{reservation['concert_id']}")
        if concert_resp.status_code != 200:
            raise RuntimeError("Could not read concert data")
        concert = concert_resp.json()

        ticket_resp = request(
            "POST",
            f"{TICKETS_URL}/internal/tickets/issue",
            json={
                "order_id": order_id,
                "reservation_id": reservation["id"],
                "user_email": reservation["user_email"],
                "concert_id": reservation["concert_id"],
                "concert_title": concert["title"],
                "venue": concert["venue"],
                "event_date": concert["event_date"],
                "seat_codes": reservation["seat_codes"],
            },
        )
        if ticket_resp.status_code >= 400:
            raise RuntimeError("Could not issue tickets")
        tickets = ticket_resp.json()["tickets"]
        steps.append({"step":"tickets","status":"OK","count":len(tickets)})

        complete = request("POST", f"{ORDERS_URL}/internal/orders/{order_id}/complete")
        if complete.status_code >= 400:
            raise RuntimeError("Could not complete order")
        steps.append({"step":"order_complete","status":"OK"})
        return {"status":"COMPLETED","order":complete.json(),"payment":payment,"tickets":tickets,"steps":steps}
    except Exception as exc:
        steps.append({"step":"post_payment","status":"FAILED","detail":str(exc)})
        request("POST", f"{PAYMENTS_URL}/internal/payments/refund", json={"order_id":order_id})
        request("POST", f"{TICKETS_URL}/internal/tickets/revoke/{order_id}")
        request("POST", f"{RESERVATIONS_URL}/internal/reservations/{reservation['id']}/cancel")
        request("POST", f"{ORDERS_URL}/internal/orders/{order_id}/cancel")
        steps.append({"step":"compensation","status":"OK","actions":["payment_refunded","tickets_revoked","seats_released","order_cancelled"]})
        raise HTTPException(409, {"message":"Saga compensated after downstream failure","steps":steps})


@app.post("/cancellations/{order_id}")
def cancel_purchase(order_id: str):
    steps = []
    order_resp = request("GET", f"{ORDERS_URL}/internal/orders/{order_id}")
    if order_resp.status_code != 200:
        raise HTTPException(order_resp.status_code, "Order not found")
    order = order_resp.json()
    if order["status"] == "CANCELLED":
        return {"status":"CANCELLED","steps":[{"step":"already_cancelled","status":"OK"}]}
    request("POST", f"{PAYMENTS_URL}/internal/payments/refund", json={"order_id":order_id})
    steps.append({"step":"refund","status":"OK"})
    request("POST", f"{TICKETS_URL}/internal/tickets/revoke/{order_id}")
    steps.append({"step":"tickets_revoke","status":"OK"})
    request("POST", f"{RESERVATIONS_URL}/internal/reservations/{order['reservation_id']}/cancel")
    steps.append({"step":"seats_release","status":"OK"})
    request("POST", f"{ORDERS_URL}/internal/orders/{order_id}/cancel")
    steps.append({"step":"order_cancel","status":"OK"})
    return {"status":"CANCELLED","order_id":order_id,"steps":steps}
