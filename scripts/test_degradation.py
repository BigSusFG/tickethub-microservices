import subprocess
import time
from pathlib import Path

from test_utils import TestFailure, banner, fail, ok, request, step, wait_service

ROOT = Path(__file__).resolve().parents[1]


def compose(*args):
    cmd = ["docker", "compose", *args]
    print("  $ " + " ".join(cmd))
    return subprocess.run(cmd, cwd=ROOT, check=True)


def main():
    banner("TICKETHUB - PRUEBA AUTOMATICA DE DEGRADACION")
    recommendation_stopped = False
    payment_stopped = False
    try:
        step("Apagar Recommendation Service")
        compose("stop", "recommendations")
        recommendation_stopped = True
        if not wait_service("recommendations", "DOWN", 30):
            fail("Monitor no detecto recommendations DOWN")
        ok("Monitor detecto recommendations DOWN")
        _, concerts = request("GET", "/api/concerts", expected=200)
        request("GET", f"/api/recommendations?concert_id={concerts[0]['id']}", expected=503)
        ok("La aplicacion principal sigue disponible y recomendaciones se degrada a 503")

        step("Recuperar Recommendation Service")
        compose("start", "recommendations")
        recommendation_stopped = False
        if not wait_service("recommendations", "UP", 30):
            fail("recommendations no regreso a UP")
        ok("Recommendations recuperado")

        step("Apagar Payment Service")
        compose("stop", "payments")
        payment_stopped = True
        if not wait_service("payments", "DOWN", 30):
            fail("Monitor no detecto payments DOWN")
        ok("Monitor detecto payments DOWN")
        request("GET", "/api/concerts", expected=200)
        ok("Concerts sigue funcionando aunque Payments este DOWN")

        step("Recuperar Payment Service")
        compose("start", "payments")
        payment_stopped = False
        if not wait_service("payments", "UP", 30):
            fail("payments no regreso a UP")
        ok("Payments recuperado")

        banner("RESULTADO: DEGRADACION CONTROLADA APROBADA")
        return 0
    finally:
        if recommendation_stopped:
            try:
                compose("start", "recommendations")
            except Exception:
                pass
        if payment_stopped:
            try:
                compose("start", "payments")
            except Exception:
                pass


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (TestFailure, subprocess.CalledProcessError):
        raise SystemExit(1)
