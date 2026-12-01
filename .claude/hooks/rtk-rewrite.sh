#!/usr/bin/env bash
# PreToolUse(Bash): delega en `rtk hook claude` si rtk está instalado; si no, no hace nada.
RTK="$(command -v rtk 2>/dev/null || echo "$HOME/.local/bin/rtk")"
[ -x "$RTK" ] || exit 0
exec "$RTK" hook claude
