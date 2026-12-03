"""Mide las vías sintéticas SIN nombre (platinus.sin_nombre) con la cadena v3–v7. Reanudable, 1 proceso.
Salida: data/resultados/v7_sinnombre/<id>.json (esquema v7 + compartida) y _progreso.json.
Uso: python scripts/poblar_sin_nombre.py [--solo ID ...] [--limite N] [--timeout 1800] [--marcar]
--marcar: solo recalcula compartida_nombradas_m2 de lo medido contra data/resultados/v7."""

from __future__ import annotations

import argparse
import csv
import json
import os
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from platinus import config, sin_nombre  # noqa: E402

PRIORIDAD = [
    "motorway_link", "trunk", "primary", "secondary", "tertiary", "trunk_link", "primary_link",
    "secondary_link", "tertiary_link", "unclassified", "living_street", "residential",
]  # fmt: skip
SALIDA = config.DATA_DIR / "resultados" / "v7_sinnombre"
NOMBRADAS = config.DATA_DIR / "resultados" / "v7"


def geoms_nombradas() -> list:
    """Geometría neta (UTM) de las vías nombradas ya medidas en v7."""
    from platinus.unificada import _a_utm

    out = []
    for f in sorted(NOMBRADAS.glob("*.json")):
        try:
            for v in json.loads(f.read_text(encoding="utf-8")).get("vialidades", []):
                if v.get("encontrada") and v.get("geometria"):
                    g = _a_utm(v["geometria"])
                    if not g.is_empty:
                        out.append(g)
        except (OSError, ValueError):
            continue
    return out


def cercanas(res: dict, todas: list) -> list:
    from platinus.unificada import _a_utm

    caja = None
    for v in res.get("vialidades", []):
        if v.get("geometria"):
            g = _a_utm(v["geometria"])
            caja = g if caja is None else caja.union(g)
    if caja is None or caja.is_empty:
        return []
    return [g for g in todas if g.intersects(caja)]


def escribir(ruta: Path, obj: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, ruta)


def registrar_error(v: dict, exc: Exception, seg: float) -> None:
    f = SALIDA / "_errores.csv"
    nuevo = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if nuevo:
            w.writerow(["id", "fecha", "seg", "error"])
        detalle = repr(exc).replace("\n", " | ")[:400]
        w.writerow([v["id"], datetime.now(UTC).isoformat(timespec="seconds"), round(seg), detalle])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", nargs="*")
    ap.add_argument("--limite", type=int)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--marcar", action="store_true")
    a = ap.parse_args()
    ext = sin_nombre.cargar_o_extraer()
    vias = sin_nombre.agrupar(ext)
    vias.sort(
        key=lambda v: (
            PRIORIDAD.index(v["clase"]) if v["clase"] in PRIORIDAD else 99,
            -v["longitud_m"],
            v["id"],
        )
    )
    if a.solo:
        vias = [v for v in vias if v["id"] in a.solo]
    existentes = {f.stem for f in SALIDA.glob("sin-nombre-*.json")}
    if a.marcar:
        todas = geoms_nombradas()
        for v in vias:
            f = SALIDA / f"{v['id']}.json"
            if f.is_file():
                res = json.loads(f.read_text(encoding="utf-8"))
                escribir(f, sin_nombre.marcar_compartida(res, cercanas(res, todas)))
        return 0
    cola = [v for v in vias if v["id"] not in existentes]
    if a.limite:
        cola = cola[: a.limite]
    todas = geoms_nombradas()
    prog = {
        "pid": os.getpid(), "inicio": datetime.now(UTC).isoformat(timespec="seconds"), "total": len(vias),
        "hechas": len(existentes & {v["id"] for v in vias}), "errores": 0,
        "km_total": round(sum(v["longitud_m"] for v in vias) / 1000, 1),
        "comando": "nohup python scripts/poblar_sin_nombre.py >> data/resultados/v7_sinnombre/_log.txt 2>&1 &"  # noqa: E501,
    }  # fmt: skip
    escribir(SALIDA / "_progreso.json", prog)
    print(f"pendientes {len(cola)} de {len(vias)}", flush=True)

    def vencido(*_):
        raise TimeoutError(f"timeout {a.timeout}s")

    signal.signal(signal.SIGALRM, vencido)
    t_ini = time.time()
    for i, v in enumerate(cola, 1):
        t0 = time.time()
        try:
            signal.alarm(a.timeout)
            res = sin_nombre.medir(v, ext, carpeta=config.DATA_DIR / "ortofotos", registrar_calibracion=False)
            signal.alarm(0)
            res["sin_nombre"] = {k: v[k] for k in ("id", "clase", "way_ids", "longitud_m")}
            escribir(SALIDA / f"{v['id']}.json", sin_nombre.marcar_compartida(res, cercanas(res, todas)))
            prog["hechas"] += 1
            print("OK", v["id"], f"{time.time() - t0:.0f}s", flush=True)
        except Exception as exc:  # noqa: BLE001 - una vía defectuosa no detiene el lote
            signal.alarm(0)
            prog["errores"] += 1
            registrar_error(v, exc, time.time() - t0)
            print("ERROR", v["id"], repr(exc)[:120], flush=True)
        prog["ultima"] = v["id"]
        prog["seg_medios"] = round((time.time() - t_ini) / i, 1)
        prog["restantes"] = len(cola) - i
        escribir(SALIDA / "_progreso.json", prog)
    prog["fin"] = datetime.now(UTC).isoformat(timespec="seconds")
    escribir(SALIDA / "_progreso.json", prog)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
