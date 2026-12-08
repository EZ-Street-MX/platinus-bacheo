#!/usr/bin/env bash
# Uso: ./iniciar.sh          (datos reales de Binance)
#      BTCI_MODE=sim ./iniciar.sh   (simulador sintético, sin red)
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
[ -f .env ] && set -a && . ./.env && set +a
exec .venv/bin/python -m btcintel
