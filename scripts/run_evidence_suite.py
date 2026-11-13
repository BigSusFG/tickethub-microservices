import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = [
    "test_full_flow.py",
    "test_concurrency.py",
    "test_saga_failure.py",
]
if "--with-degradation" in sys.argv:
    SCRIPTS.append("test_degradation.py")


def main():
    evidence_dir = ROOT / "evidencias"
    evidence_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = evidence_dir / f"suite_evidencia_{stamp}.txt"
    combined = []
    failed = []

    print("TICKETHUB - SUITE DE EVIDENCIA")
    print(f"Archivo final: {output_path}\n")

    for script in SCRIPTS:
        title = f"===== {script} ====="
        print(title)
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        print(result.stdout)
        if result.stderr:
            print(result.stderr)
        combined.extend([title, result.stdout, result.stderr or ""])
        if result.returncode != 0:
            failed.append(script)

    clean = "\n".join(combined)
    # Strip common ANSI escape sequences from the evidence text file.
    import re
    clean = re.sub(r"\x1b\[[0-9;]*m", "", clean)
    output_path.write_text(clean, encoding="utf-8")

    print("\n" + "=" * 78)
    if failed:
        print("SUITE CON FALLAS: " + ", ".join(failed))
        print(f"Evidencia guardada en: {output_path}")
        return 1
    print("TODAS LAS PRUEBAS APROBADAS")
    print(f"Evidencia guardada en: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
