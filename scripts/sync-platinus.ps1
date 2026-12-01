# Sincronización con GitHub (EZ-Street-MX/platinus-bacheo).
#   .\scripts\sync-platinus.ps1 antes                 -> trae novedades y lista ramas de otros agentes
#   .\scripts\sync-platinus.ps1 publicar "mensaje"    -> pruebas + commit [claude] + push a la rama actual
# Reglas (AGENTS.md): una rama por tarea (claude/<tarea>), nunca push directo a main, no reescribir ramas ajenas.
param([Parameter(Mandatory)][ValidateSet('antes','publicar')][string]$accion, [string]$mensaje)
$env:Path += ";C:\Program Files\Git\cmd"
Set-Location (Split-Path -Parent $PSScriptRoot)
$rama = git rev-parse --abbrev-ref HEAD

if ($accion -eq 'antes') {
    git fetch --all --prune
    if ($rama -eq 'main') { git pull --ff-only origin main }
    else {
        $atras = git rev-list --count "HEAD..origin/main"
        Write-Host "Rama '$rama': $atras commit(s) nuevos en main. Integra con: git merge origin/main"
    }
    Write-Host "`nRamas de otros agentes con actividad reciente:"
    git for-each-ref --sort=-committerdate --count=10 --format='  %(refname:short)  %(committerdate:relative)' refs/remotes/origin
    Write-Host "`nLee HANDOFF.md, PROJECT_STATUS.md y TASKS.md antes de trabajar."
    exit 0
}

# publicar
if ($rama -eq 'main') { Write-Host "Estás en main: crea una rama (git switch -c claude/<tarea>) antes de publicar." -ForegroundColor Red; exit 1 }
if (-not $mensaje) { Write-Host 'Falta el mensaje de commit.' -ForegroundColor Red; exit 1 }
git fetch origin
Write-Host 'Ejecutando pruebas...'
& "$PSScriptRoot\probar.ps1" 2>&1 | Select-Object -Last 8
if ($LASTEXITCODE -ne 0) { Write-Host 'Pruebas fallidas: NO se publica.' -ForegroundColor Red; exit 1 }
git add -A
Write-Host "`nArchivos que se publicarán:"
git status --short
$ajenos = git diff --cached --name-only | Where-Object { $_ -match '(^|/)(datos-usuario|data|\.env|secrets)(/|$)|\.(sqlite|tif|tiff|pem|key|onnx)$' }
if ($ajenos) { git reset -q; Write-Host "Se detectaron archivos de datos/secretos, NO se publica:`n$ajenos" -ForegroundColor Red; exit 1 }
git commit -m "[claude] $mensaje"
git push -u origin $rama
