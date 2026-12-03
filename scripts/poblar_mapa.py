"""Puebla la caché del mapa (motor «anterior» = medición 2010) con las vías PRIORITARIAS.
Reanudable y con un máximo de N procesos (2 por omisión).
Los errores se guardan en data/resultados/anterior/_errores.csv.
Uso: python scripts/poblar_mapa.py [--n 2] [--timeout 2400] [--solo "Nombre" ...]"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from platinus import mapa  # noqa: E402
from platinus.prioritarias import PRIORITARIAS  # noqa: E402

MOTOR = os.getenv("PLATINUS_MAPA_MOTOR", "anterior")  # etiqueta en la caché del mapa
# Vías ya medidas con otra etiqueta de nombre: no se recalculan.
YA_MEDIDAS = {"Boulevard Solidaridad": "Bulevar Solidaridad"}


def existe(via: str) -> bool:
    return mapa.cargar(YA_MEDIDAS.get(via, via), MOTOR) is not None


def registrar_error(via: str, err: str, seg: float) -> None:
    f = mapa._raiz() / MOTOR / "_errores.csv"
    f.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if nuevo:
            w.writerow(["via", "fecha", "seg", "error"])
        detalle = err.replace("\n", " | ")[:400]
        w.writerow([via, datetime.now(UTC).isoformat(timespec="seconds"), round(seg), detalle])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2)
    ap.add_argument("--timeout", type=int, default=2400)
    ap.add_argument("--solo", nargs="*")
    ap.add_argument("--congelado", action="store_true", help="sin descargas ni escritura de calibración")
    a = ap.parse_args()
    cola = [v for v in (a.solo or PRIORITARIAS) if not existe(v)]
    print(f"pendientes {len(cola)} de {len(a.solo or PRIORITARIAS)}", flush=True)
    tmp = mapa._raiz() / MOTOR / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    activos: list[tuple[str, subprocess.Popen, Path, float]] = []

    def cerrar(via, p, ruta, t0, vencido=False):
        seg = time.time() - t0
        if vencido:
            p.kill()
            registrar_error(via, f"timeout {a.timeout}s", seg)
            print("TIMEOUT", via, flush=True)
            return
        ef = ruta.with_suffix(".err")
        err = ef.read_text(errors="replace")[-300:] if ef.exists() else ""
        ef.unlink(missing_ok=True)
        try:
            mapa.guardar(via, json.loads(ruta.read_text(encoding="utf-8")), MOTOR)
            print("OK", via, f"{seg:.0f}s", flush=True)
        except (OSError, ValueError):
            registrar_error(via, f"rc={p.returncode} {err}", seg)
            print("ERROR", via, flush=True)
        ruta.unlink(missing_ok=True)

    while cola or activos:
        while cola and len(activos) < a.n:
            via = cola.pop(0)
            ruta = tmp / f"{mapa._etiqueta(via)}.json"
            cmd = [sys.executable, "-m", "platinus.unificada", via, "--json", str(ruta)]
            if a.congelado:
                cmd.append("--congelado")
            with ruta.with_suffix(".err").open("w") as errores:
                p = subprocess.Popen(cmd, cwd=RAIZ, stdout=subprocess.DEVNULL, stderr=errores)
            activos.append((via, p, ruta, time.time()))
        time.sleep(5)
        for item in list(activos):
            via, p, ruta, t0 = item
            if p.poll() is not None:
                activos.remove(item)
                cerrar(via, p, ruta, t0)
            elif time.time() - t0 > a.timeout:
                activos.remove(item)
                cerrar(via, p, ruta, t0, True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
