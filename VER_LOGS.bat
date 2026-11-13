@echo off
cd /d "%~dp0"
echo Logs en vivo. Presiona Ctrl+C para salir.
echo.
docker compose logs -f --tail=40 gateway reservations seats saga orders payments tickets notifications monitor
