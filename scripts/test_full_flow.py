import sys
import time

from test_utils import (
    TestFailure, banner, ensure_core_services, fail, find_available_seats,
    ok, pretty, request, step, unique_email, warn,
)


def main():
    banner("TICKETHUB - PRUEBA AUTOMATICA END-TO-END")
    ensure_core_services()

    email = unique_email("flujo")
    name = "Usuario Evidencia"

    step("Crear/actualizar usuario de prueba")
    _, user = request("POST", "/api/users", expected=200, json={"name": name, "email": email})
    ok(f"Usuario: {user.get('email', email)}")

    concert, seats = find_available_seats(2)
    seat_codes = [s["seat_code"] for s in seats]

    step("Crear reservacion temporal")
    _, reservation = request(
        "POST", "/api/reservations", expected=201,
        json={"user_email": email, "concert_id": concert["id"], "seat_codes": seat_codes},
    )
    reservation_id = reservation["id"]
    ok(f"Reserva {reservation_id}; total ${reservation['total']:.2f}; asientos {', '.join(seat_codes)}")

    step("Verificar que los asientos quedaron RESERVED")
    _, current_seats = request("GET", f"/api/concerts/{concert['id']}/seats", expected=200)
    by_code = {s["seat_code"]: s for s in current_seats}
    if not all(by_code[c]["status"] == "RESERVED" for c in seat_codes):
        fail("La reservacion no cambio todos los asientos a RESERVED")
    ok("Los asientos estan bloqueados temporalmente")

    step("Ejecutar checkout mediante Saga")
    _, checkout = request(
        "POST", "/api/checkout", expected=200,
        json={"reservation_id": reservation_id, "payment_method": "CARD", "simulate_payment_failure": False},
    )
    order = checkout["order"]
    tickets = checkout["tickets"]
    order_id = order["id"]
    ok(f"Orden {order_id} COMPLETED; {len(tickets)} boleto(s) emitido(s)")
    print("  Pasos Saga:")
    for item in checkout.get("steps", []):
        print(f"    - {item.get('step')}: {item.get('status')}")

    step("Verificar tickets desde Ticket Service")
    _, listed = request("GET", f"/api/tickets?user_email={email}", expected=200)
    valid = [t for t in listed if t["order_id"] == order_id and t["status"] == "VALID"]
    if len(valid) != len(seat_codes):
        fail(f"Esperaba {len(seat_codes)} tickets VALID y encontre {len(valid)}")
    ok("Los boletos VALID fueron consultados correctamente")

    step("Verificar que los asientos quedaron SOLD")
    _, current_seats = request("GET", f"/api/concerts/{concert['id']}/seats", expected=200)
    by_code = {s["seat_code"]: s for s in current_seats}
    if not all(by_code[c]["status"] == "SOLD" for c in seat_codes):
        fail("Los asientos no quedaron SOLD despues del checkout")
    ok("Asientos vendidos correctamente")

    step("Esperar evento Outbox -> RabbitMQ -> Notification Service")
    event_found = False
    for _ in range(12):
        _, notifications = request("GET", f"/api/notifications?user_email={email}", expected=200)
        if any(n.get("order_id") == order_id and n.get("event_type") == "order.completed" for n in notifications):
            event_found = True
            break
        time.sleep(.5)
    if event_found:
        ok("Evento order.completed recibido por Notification Service")
    else:
        warn("La compra funciona, pero el evento order.completed no aparecio dentro del tiempo de espera")

    step("Cancelar compra y ejecutar compensacion de negocio")
    _, cancel = request("POST", f"/api/cancellations/{order_id}", expected=200)
    ok(f"Cancelacion: {cancel.get('status')}")

    step("Verificar tickets REVOKED y asientos AVAILABLE")
    _, listed = request("GET", f"/api/tickets?user_email={email}", expected=200)
    revoked = [t for t in listed if t["order_id"] == order_id and t["status"] == "REVOKED"]
    if len(revoked) != len(seat_codes):
        fail("No todos los boletos quedaron REVOKED")
    _, current_seats = request("GET", f"/api/concerts/{concert['id']}/seats", expected=200)
    by_code = {s["seat_code"]: s for s in current_seats}
    if not all(by_code[c]["status"] == "AVAILABLE" for c in seat_codes):
        fail("Los asientos no regresaron a AVAILABLE despues de cancelar")
    ok("Cancelacion completa: boletos revocados y asientos liberados")

    banner("RESULTADO: FLUJO END-TO-END APROBADO")
    print(f"Usuario     : {email}")
    print(f"Concierto   : {concert['title']}")
    print(f"Asientos    : {', '.join(seat_codes)}")
    print(f"Reserva     : {reservation_id}")
    print(f"Orden       : {order_id}")
    print("Estado final: CANCELLED / REVOKED / AVAILABLE")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except TestFailure:
        raise SystemExit(1)
