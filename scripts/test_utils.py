from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

GATEWAY = os.getenv("TICKETHUB_GATEWAY", "http://localhost:8000")
MONITOR = os.getenv("TICKETHUB_MONITOR", "http://localhost:8010")
RESERVATIONS_DIRECT = os.getenv("TICKETHUB_RESERVATIONS", "http://localhost:8103")

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"

# Windows 10/11 terminals support ANSI when virtual terminal processing is enabled.
if os.name == "nt":
    os.system("")


class TestFailure(RuntimeError):
    pass


def banner(title: str):
    print("\n" + "=" * 78)
    print(f"{BOLD}{title}{RESET}")
    print("=" * 78)


def step(text: str):
    print(f"\n{CYAN}[STEP]{RESET} {text}")


def ok(text: str):
    print(f"{GREEN}[PASS]{RESET} {text}")


def warn(text: str):
    print(f"{YELLOW}[WARN]{RESET} {text}")


def fail(text: str):
    print(f"{RED}[FAIL]{RESET} {text}")
    raise TestFailure(text)


def pretty(data):
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def request(method: str, path: str, *, base: str = GATEWAY, expected=None, timeout=10, **kwargs):
    url = f"{base}{path}"
    print(f"  {method.upper():6} {url}")
    try:
        response = requests.request(method, url, timeout=timeout, **kwargs)
    except requests.RequestException as exc:
        fail(f"No se pudo conectar: {exc}")
    print(f"  HTTP {response.status_code}")
    try:
        data = response.json()
    except Exception:
        data = response.text
    if expected is not None:
        expected_set = {expected} if isinstance(expected, int) else set(expected)
        if response.status_code not in expected_set:
            print(pretty(data))
            fail(f"HTTP esperado {sorted(expected_set)}, obtenido {response.status_code}")
    return response, data


def wait_service(name: str, expected_status="UP", timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            data = requests.get(f"{MONITOR}/status", timeout=3).json()
            if name in data.get("services", {}):
                status = data["services"][name].get("status")
            else:
                status = data.get("infrastructure", {}).get(name, {}).get("status")
            if status == expected_status:
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def ensure_core_services():
    step("Comprobar que los microservicios principales estan UP")
    _, data = request("GET", "/api/system/status", expected=200)
    required = ["concerts", "seats", "reservations", "orders", "payments", "tickets", "saga"]
    down = [name for name in required if data.get("services", {}).get(name, {}).get("status") != "UP"]
    if down:
        fail("Servicios requeridos DOWN: " + ", ".join(down))
    ok("Servicios principales disponibles")
    return data


def find_available_seats(count=1):
    step(f"Buscar {count} asiento(s) disponible(s) de forma automatica")
    _, concerts = request("GET", "/api/concerts", expected=200)
    for concert in concerts:
        _, seats = request("GET", f"/api/concerts/{concert['id']}/seats", expected=200)
        available = [s for s in seats if s.get("status") == "AVAILABLE"]
        if len(available) >= count:
            chosen = available[:count]
            ok(f"Concierto {concert['id']} - {concert['title']}; asientos: {', '.join(s['seat_code'] for s in chosen)}")
            return concert, chosen
    fail("No hay suficientes asientos AVAILABLE para ejecutar la prueba")


def unique_email(prefix="evidencia"):
    return f"{prefix}.{int(time.time()*1000)}@demo.local"


def write_evidence(name: str, text: str):
    root = Path(__file__).resolve().parents[1]
    folder = root / "evidencias"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = folder / f"{name}_{stamp}.txt"
    path.write_text(text, encoding="utf-8")
    return path
