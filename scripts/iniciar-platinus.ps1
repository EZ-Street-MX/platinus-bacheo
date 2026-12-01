# Actualiza PLATINUS desde GitHub, reconstruye la imagen Docker y abre http://localhost:7860
# Datos del usuario (proyectos, ortofotos, anotaciones) viven en ..\datos-usuario\datos (no se tocan).
$ErrorActionPreference = 'Continue'   # PS 5.1 trata stderr de docker/git como error terminante con 'Stop'
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$env:Path += ";C:\Program Files\Git\cmd"
$url = 'http://localhost:7860'
$nombre = 'platinus-app'

function Fallo($m) { Write-Host "`nERROR: $m" -ForegroundColor Red; Read-Host 'Enter para cerrar'; exit 1 }

# 1) Docker en marcha
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Iniciando Docker Desktop...'
    $dd = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $dd) { Start-Process $dd } else { Fallo 'No encuentro Docker Desktop.' }
    for ($i = 0; $i -lt 60; $i++) { Start-Sleep 3; docker info *> $null; if ($LASTEXITCODE -eq 0) { break } }
    if ($LASTEXITCODE -ne 0) { Fallo 'Docker no arrancó a tiempo.' }
}

# 2) Actualizar código (solo avance rápido; nunca pisa cambios locales)
Write-Host 'Buscando actualizaciones en GitHub...'
$antes = git rev-parse HEAD
git pull --ff-only origin main
if ($LASTEXITCODE -ne 0) { Write-Host 'No se pudo actualizar (¿sin internet o cambios locales?). Sigo con la versión actual.' -ForegroundColor Yellow }
$despues = git rev-parse HEAD

# 3) Reconstruir imagen si cambió el código o no existe (la caché de Docker hace rápido el caso sin cambios)
if ($antes -ne $despues -or -not (docker images -q platinus:local)) {
    Write-Host 'Construyendo imagen (la primera vez tarda unos minutos)...'
    docker build -t platinus:local .
    if ($LASTEXITCODE -ne 0) { Fallo 'Falló docker build.' }
}

# 4) Reiniciar contenedor con datos persistentes
$datos = Join-Path $raiz 'datos-usuario\datos'
New-Item -ItemType Directory -Force $datos | Out-Null
docker rm -f $nombre *> $null
# Libera el puerto 7860 solo si lo ocupa un contenedor de PLATINUS (imagen platinus*); si es otro, avisa y no lo toca.
foreach ($c in (docker ps --filter "publish=7860" --format "{{.ID}}|{{.Image}}|{{.Names}}")) {
    $id, $img, $n = $c -split '\|'
    if ($img -like 'platinus*') { docker stop $id | Out-Null }
    else { Fallo "El puerto 7860 lo usa el contenedor ajeno '$n' ($img). No lo detengo; ciérralo tú." }
}
docker run -d --name $nombre --restart unless-stopped -p 127.0.0.1:7860:7860 `
    -v "${datos}:/data" -e PLATINUS_DATA_DIR=/data platinus:local | Out-Null
if ($LASTEXITCODE -ne 0) { Fallo 'No se pudo iniciar el contenedor.' }

# 5) Esperar y abrir
for ($i = 0; $i -lt 30; $i++) {
    try { if ((Invoke-WebRequest "$url/api/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { break } } catch { Start-Sleep 1 }
}
Write-Host "PLATINUS listo en $url" -ForegroundColor Green
Start-Process $url
