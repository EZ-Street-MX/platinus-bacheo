@echo off
rem Abre la app en tu red wifi (con contraseña automática) para usarla en iPhone/iPad.
cd /d "%~dp0"
if not exist .venv (python -m venv .venv && .venv\Scripts\pip install -r requirements.txt)
set BTCI_LAN=1
start "" http://127.0.0.1:8000
.venv\Scripts\python -m btcintel
pause
