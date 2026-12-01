# Ejecuta pytest dentro de Docker. Uso: .\scripts\probar.ps1 [argumentos de pytest]  (ej. tests/test_auth.py)
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
docker info *> $null
if ($LASTEXITCODE -ne 0) { Write-Host 'Docker no está en marcha.' -ForegroundColor Red; exit 2 }
if (-not (docker images -q platinus-test)) { docker build -q -f Dockerfile.test -t platinus-test . | Out-Null }
if ($LASTEXITCODE -ne 0) { Write-Host 'Falló la imagen de pruebas.' -ForegroundColor Red; exit 2 }
$extra = if ($args) { $args } else { @() }
docker run --rm -v "${raiz}:/src:ro" --tmpfs /tmp -e PLATINUS_DATA_DIR=/tmp/datos platinus-test python -m pytest -q -p no:cacheprovider @extra
exit $LASTEXITCODE
