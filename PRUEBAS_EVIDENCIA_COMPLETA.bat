@echo off
cd /d "%~dp0"
chcp 65001 >nul
python -m pip install -r scripts\requirements.txt
python scripts\run_evidence_suite.py --with-degradation
pause
