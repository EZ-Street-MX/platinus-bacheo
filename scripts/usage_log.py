#!/usr/bin/env python3
"""Hook Stop: registra tokens por modelo de la sesión en metrics/usage.csv (upsert por sesión).
Determinista, sin red. Lee el JSON del hook por stdin (transcript_path, session_id)."""
import csv
import datetime
import json
import os
import pathlib
import sys


def main() -> None:
    try:
        hook = json.load(sys.stdin)
    except Exception:
        return
    tp, sid = hook.get("transcript_path"), hook.get("session_id", "?")
    if not tp or not os.path.exists(tp):
        return
    tot: dict[str, list[int]] = {}
    seen = set()
    with open(tp, encoding="utf-8") as f:
        for line in f:
            try:
                e = json.loads(line)
            except Exception:
                continue
            m = e.get("message") or {}
            u = m.get("usage")
            if e.get("type") != "assistant" or not u:
                continue
            mid = m.get("id")
            if mid in seen:  # un mensaje puede repetirse en varios bloques
                continue
            seen.add(mid)
            t = tot.setdefault(m.get("model", "?"), [0, 0, 0, 0, 0])
            t[0] += u.get("input_tokens", 0)
            t[1] += u.get("output_tokens", 0)
            t[2] += u.get("cache_read_input_tokens", 0)
            t[3] += u.get("cache_creation_input_tokens", 0)
            t[4] += 1
    # .cache/ (ignorado): evita ensuciar git en cada turno; copiar a metrics/ al actualizar HANDOFF
    root = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")) / ".cache"
    root.mkdir(exist_ok=True)
    out = root / "usage.csv"
    hdr = ["fecha", "sesion", "modelo", "input", "output", "cache_read", "cache_write", "mensajes"]
    rows = []
    if out.exists():
        with open(out, newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["sesion"] != sid[:12]]
    today = datetime.date.today().isoformat()
    for model, t in tot.items():
        rows.append(dict(zip(hdr, [today, sid[:12], model, *t], strict=True)))
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hdr)
        w.writeheader()
        w.writerows(rows)

if __name__ == "__main__":
    main()
