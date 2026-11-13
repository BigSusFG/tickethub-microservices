import concurrent.futures

from test_utils import (
    RESERVATIONS_DIRECT, TestFailure, banner, ensure_core_services, fail,
    find_available_seats, ok, request, step, unique_email,
)

CLIENTS = 5


def main():
    banner("TICKETHUB - PRUEBA AUTOMATICA DE CONCURRENCIA")
    ensure_core_services()
    concert, seats = find_available_seats(1)
    seat = seats[0]["seat_code"]

    step(f"{CLIENTS} clientes intentan reservar simultaneamente {seat}")

    def reserve(i):
        email = unique_email(f"concurrencia{i}")
        response, data = request(
            "POST", "/api/reservations", expected=(201, 409),
            json={"user_email": email, "concert_id": concert["id"], "seat_codes": [seat]},
        )
        return i, email, response.status_code, data

    with concurrent.futures.ThreadPoolExecutor(max_workers=CLIENTS) as pool:
        results = list(pool.map(reserve, range(1, CLIENTS + 1)))

    successes = [r for r in results if r[2] == 201]
    conflicts = [r for r in results if r[2] == 409]
    print("\nResumen de competencia:")
    for i, email, status, data in results:
        detail = data.get("id") if status == 201 and isinstance(data, dict) else data.get("detail") if isinstance(data, dict) else str(data)
        print(f"  Cliente{i}: HTTP {status} -> {detail}")

    if len(successes) != 1 or len(conflicts) != CLIENTS - 1:
        fail(f"Resultado inesperado: {len(successes)} exitos, {len(conflicts)} conflictos")
    ok("Exactamente un cliente obtuvo el asiento y los demas recibieron HTTP 409")

    winner = successes[0]
    reservation_id = winner[3]["id"]

    step("Liberar la reserva ganadora para dejar limpia la evidencia")
    request("POST", f"/internal/reservations/{reservation_id}/cancel", base=RESERVATIONS_DIRECT, expected=200)
    _, current = request("GET", f"/api/concerts/{concert['id']}/seats", expected=200)
    state = next(s["status"] for s in current if s["seat_code"] == seat)
    if state != "AVAILABLE":
        fail(f"El asiento quedo en estado {state}")
    ok("Asiento liberado nuevamente")

    banner("RESULTADO: CONTROL DE CONCURRENCIA APROBADO")
    print(f"Concierto: {concert['title']}")
    print(f"Asiento  : {seat}")
    print("Esperado : 1 x HTTP 201 + 4 x HTTP 409")
    print("Obtenido : 1 x HTTP 201 + 4 x HTTP 409")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except TestFailure:
        raise SystemExit(1)
