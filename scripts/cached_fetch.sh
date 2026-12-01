#!/usr/bin/env bash
# GET/POST con caché en disco. Uso: scripts/cached_fetch.sh URL [archivo_cuerpo_POST] [ttl_horas=168]
# Imprime la ruta del archivo cacheado (no el contenido) para no inundar el contexto.
set -euo pipefail
url="$1"; body="${2:-}"; ttl="${3:-168}"
dir="$(cd "$(dirname "$0")/.." && pwd)/.cache/http"; mkdir -p "$dir"
key=$(printf '%s\n%s' "$url" "$( [ -n "$body" ] && cat "$body" )" | sha256sum | cut -c1-24)
out="$dir/$key"
if [ -s "$out" ] && [ -z "$(find "$out" -mmin +$((ttl*60)) 2>/dev/null)" ]; then echo "$out"; exit 0; fi
ua="platinus-bacheo/0.1 (dev)"
if [ -n "$body" ]; then
  curl -fsS --retry 3 --retry-delay 5 -m 180 -A "$ua" --data-urlencode "data@$body" "$url" -o "$out.tmp"
else
  curl -fsS --retry 3 --retry-delay 5 -m 180 -A "$ua" "$url" -o "$out.tmp"
fi
mv "$out.tmp" "$out"; echo "$out"
