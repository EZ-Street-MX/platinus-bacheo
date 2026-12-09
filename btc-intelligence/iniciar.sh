#!/usr/bin/env bash
# Uso: ./iniciar.sh          (datos reales de Binance)
#      BTCI_MODE=sim ./iniciar.sh   (simulador sintético, sin red)
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
export BTCI_OPEN_BROWSER=${BTCI_OPEN_BROWSER:-1}
[ -f .env ] && set -a && . ./.env && set +a
exec .venv/bin/python -m btcintel
