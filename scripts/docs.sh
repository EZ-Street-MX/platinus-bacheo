#!/usr/bin/env bash
# Context7 con caché. Uso: scripts/docs.sh search <lib> <pregunta> | scripts/docs.sh docs </org/proyecto> <pregunta>
set -euo pipefail
cmd="$1"; shift
case "$cmd" in search) sub=library;; docs) sub=docs;; *) echo "uso: $0 search|docs ..."; exit 2;; esac
dir="$(cd "$(dirname "$0")/.." && pwd)/.cache/context7"; mkdir -p "$dir"
key=$(printf '%s|' "$cmd" "$@" | sha256sum | cut -c1-24); out="$dir/$key.txt"
if [ ! -s "$out" ] || [ -n "$(find "$out" -mtime +7 2>/dev/null)" ]; then
  NODE_USE_ENV_PROXY=1 NODE_NO_WARNINGS=1 npx -y -q ctx7@0.13.1 "$sub" "$@" > "$out.tmp" 2>/dev/null \
    || { rm -f "$out.tmp"; echo "error: ctx7 falló (¿red/límite?)"; exit 1; }
  mv "$out.tmp" "$out"
fi
cat "$out"
