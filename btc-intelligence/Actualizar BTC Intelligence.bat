@echo off
rem Descarga la ultima version de BTC Intelligence desde GitHub (rama del proyecto). Cierra antes la ventana de la app.
cd /d "%~dp0"
where git >nul 2>nul || (echo No encuentro Git. Instala Git desde git-scm.com o descarga el ZIP de la rama en GitHub. & pause & exit /b 1)
git rev-parse --is-inside-work-tree >nul 2>nul || (echo Esta carpeta no es un clon de Git: descarga el ZIP nuevo de la rama claude/btc-intelligence-analysis-mvtx42. & pause & exit /b 1)
echo Descargando la ultima version...
git fetch origin claude/btc-intelligence-analysis-mvtx42 || (echo No se pudo conectar con GitHub. & pause & exit /b 1)
git checkout claude/btc-intelligence-analysis-mvtx42 || (echo No se pudo cambiar de rama: si modificaste archivos, guardalos aparte. & pause & exit /b 1)
git pull --ff-only origin claude/btc-intelligence-analysis-mvtx42 || (echo No se pudo actualizar automaticamente. & pause & exit /b 1)
echo.
git log -1 --format="Version instalada: %%h %%cd" --date=format:"%%Y-%%m-%%d %%H:%%M"
echo Listo. Ahora abre "Iniciar BTC Intelligence.bat" (tus claves en .env no se tocan).
pause
