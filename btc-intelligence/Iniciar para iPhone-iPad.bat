@echo off
rem Abre la app en tu red wifi (con contraseña automática) para usarla en iPhone/iPad.
rem En la computadora se abre sola; en el iPhone usa el enlace o el QR (Ajustes -> Abrir en iPhone/iPad).
cd /d "%~dp0"
where python >nul 2>nul || (echo No encuentro Python. Instala Python 3.11 o superior desde python.org ^(marca "Add python.exe to PATH"^). & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (python -m venv .venv || (echo No se pudo crear el entorno .venv & pause & exit /b 1))
echo Comprobando dependencias...
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || (echo Fallo al instalar dependencias: revisa tu internet. & pause & exit /b 1)
set BTCI_LAN=1
set BTCI_OPEN_BROWSER=1
.venv\Scripts\python -m btcintel
echo.
echo BTC Intelligence se detuvo. Si ves un error arriba, copialo (sin claves) y mandaselo a Claude.
pause
