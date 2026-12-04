#!/usr/bin/env bash
# Instala herramientas de desarrollo si faltan (idempotente). Uso: bash scripts/setup-tools.sh
# Lo invoca el hook SessionStart y el setup script del entorno cloud.
set -u
RTK_VERSION="v0.49.0"   # edición OSS (Apache-2.0), sin motor BUSL
# Dependencias del proyecto: solo si faltan (evita reinstalar y diagnósticos manuales al iniciar)
if ! python3 -c "import rasterio, shapely, pyproj, osmium" >/dev/null 2>&1; then
  ( cd "$(dirname "$0")/.." && pip install -q -e ".[dev]" osmium >/dev/null 2>&1 ) \
    && echo "[setup] deps OK" || echo "[setup] deps: fallo pip"
fi
BIN="$HOME/.local/bin"; mkdir -p "$BIN"
export PATH="$BIN:$HOME/.cargo/bin:$PATH"

if ! command -v rtk >/dev/null 2>&1; then
  if command -v cargo >/dev/null 2>&1; then
    echo "[setup] compilando rtk $RTK_VERSION (OSS)..."
    cargo install --git https://github.com/rtk-ai/rtk --tag "$RTK_VERSION" rtk \
      --no-default-features --locked --root "$HOME/.local" -q >/dev/null 2>&1 \
      && echo "[setup] rtk OK" || echo "[setup] rtk: fallo de compilación (el hook se omite)"
  else
    echo "[setup] rtk omitido: falta cargo"
  fi
fi
# Enlace en el PATH estándar para que los comandos reescritos por el hook encuentren rtk
if [ -x "$BIN/rtk" ] && [ -w /usr/local/bin ]; then ln -sf "$BIN/rtk" /usr/local/bin/rtk; fi
exit 0
