from test_utils import (
    TestFailure, banner, ensure_core_services, fail, find_available_seats,
    ok, request, step, unique_email,
)


def main():
    banner("TICKETHUB - PRUEBA AUTOMATICA SAGA + COMPENSACION")
    ensure_core_services()
    email = unique_email("saga")
    concert, seats = find_available_seats(1)
    seat = seats[0]["seat_code"]

    step("Crear reserva antes de provocar el fallo")
    _, reservation = request(
        "POST", "/api/reservations", expected=201,
        json={"user_email": email, "concert_id": concert["id"], "seat_codes": [seat]},
    )
    ok(f"Reserva {reservation['id']} creada para {seat}")

    step("Forzar rechazo de pago durante la Saga")
    response, body = request(
        "POST", "/api/checkout", expected=409,
        json={"reservation_id": reservation["id"], "payment_method": "CARD", "simulate_payment_failure": True},
    )
    detail = body.get("detail", {}) if isinstance(body, dict) else {}
    steps = detail.get("steps", []) if isinstance(detail, dict) else []
    print("  Pasos reportados por Saga:")
    for item in steps:
        print(f"    - {item.get('step')}: {item.get('status')} {item.get('actions','')}")
    if not any(s.get("step") == "compensation" and s.get("status") == "OK" for s in steps):
        fail("La respuesta no confirma una compensacion exitosa")
    ok("Saga detecto el fallo y ejecuto compensacion")

    step("Verificar que el asiento fue liberado")
    _, current = request("GET", f"/api/concerts/{concert['id']}/seats", expected=200)
    state = next(s["status"] for s in current if s["seat_code"] == seat)
    if state != "AVAILABLE":
        fail(f"El asiento quedo {state}; esperaba AVAILABLE")
    ok("El asiento regreso a AVAILABLE")

    step("Verificar que la orden quedo CANCELLED")
    _, orders = request("GET", f"/api/orders?user_email={email}", expected=200)
    matching = [o for o in orders if o.get("reservation_id") == reservation["id"]]
    if not matching or matching[0].get("status") != "CANCELLED":
        fail("No se encontro la orden CANCELLED de la Saga")
    ok(f"Orden {matching[0]['id']} CANCELLED")

    banner("RESULTADO: SAGA Y COMPENSACION APROBADAS")
    print(f"Asiento final: {seat} -> AVAILABLE")
    print("Pago         : FAILED (simulado)")
    print("Orden        : CANCELLED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except TestFailure:
        raise SystemExit(1)
