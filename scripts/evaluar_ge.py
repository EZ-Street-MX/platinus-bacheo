"""Valida la hoja de captura de Google Earth (ge_captura.csv) y compara con ancho_v8 por partición.

La comparación solo se muestra con la captura completa (cada punto medido o con motivo en `nota`),
para que quien mide no vea ancho_v8 antes de tiempo.
Uso: python scripts/evaluar_ge.py [--captura RUTA] [--puntos RUTA]
"""
from __future__ import annotations

import argparse
import csv
import re
import statistics
from pathlib import Path

EV = Path(__file__).resolve().parent.parent / "docs" / "evaluacion"
CAMPOS = ["id", "via", "lat", "lon", "ancho_medido_m", "fecha_imagen", "dudoso_si_no", "nota"]
FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def leer(ruta: Path) -> tuple[list[str], list[dict]]:
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def validar(campos: list[str], filas: list[dict], puntos: list[dict]) -> list[str]:
    """Errores de estructura y contenido; lista vacía si la hoja es válida."""
    err = []
    if campos != CAMPOS:
        err.append(f"columnas {campos} != {CAMPOS}")
    if [f.get("id") for f in filas] != [p["id"] for p in puntos]:
        err.append("ids u orden distintos de ge_puntos")
    for f in filas:
        i, a = f.get("id"), (f.get("ancho_medido_m") or "").strip()
        if a:
            try:
                if not 1 <= float(a) <= 60:
                    err.append(f"{i}: ancho fuera de 1–60 m")
            except ValueError:
                err.append(f"{i}: ancho no numérico")
            if not FECHA.match(f.get("fecha_imagen") or ""):
                err.append(f"{i}: fecha_imagen debe ser AAAA-MM-DD")
            if f.get("dudoso_si_no") not in ("si", "no"):
                err.append(f"{i}: dudoso_si_no debe ser si/no")
    return err


def completa(filas: list[dict]) -> bool:
    return all((f.get("ancho_medido_m") or "").strip() or (f.get("nota") or "").strip() for f in filas)


def comparar(filas: list[dict], puntos: list[dict]) -> list[dict]:
    """Error ancho_v8 − medido por partición; con y sin dudosos. Sin mediciones → n = 0, sin cifras."""
    v8 = {p["id"]: p for p in puntos}
    salida = []
    for part in ("AJUSTE", "PRUEBA"):
        for con_dudosos in (True, False):
            e = [float(v8[f["id"]]["ancho_v8_m"]) - float(f["ancho_medido_m"]) for f in filas
                 if f["ancho_medido_m"].strip() and v8[f["id"]]["particion"] == part
                 and (con_dudosos or f["dudoso_si_no"] == "no")]
            m = [float(f["ancho_medido_m"]) for f in filas if f["ancho_medido_m"].strip()
                 and v8[f["id"]]["particion"] == part and (con_dudosos or f["dudoso_si_no"] == "no")]
            fila = {"particion": part, "dudosos": "incluidos" if con_dudosos else "excluidos", "n": len(e)}
            if e:
                fila |= {"sesgo_m": round(statistics.mean(e), 2),
                         "mae_m": round(statistics.mean(map(abs, e)), 2),
                         "error_rel_pct": round(100 * sum(map(abs, e)) / sum(m), 1)}
            salida.append(fila)
    return salida


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--captura", type=Path, default=EV / "ge_captura.csv")
    ap.add_argument("--puntos", type=Path, default=EV / "ge_puntos.csv")
    a = ap.parse_args()
    campos, filas = leer(a.captura)
    _, puntos = leer(a.puntos)
    err = validar(campos, filas, puntos)
    medidos = sum(bool(f["ancho_medido_m"].strip()) for f in filas)
    dudosos = sum(f["dudoso_si_no"] == "si" for f in filas)
    print(f"{medidos} medidos, {dudosos} dudosos, {len(filas) - medidos} sin medir")
    if err:
        print("\n".join(err[:30]))
        return 1
    if not completa(filas):
        print("captura incompleta: la comparación con ancho_v8 se muestra al terminar")
        return 0
    for r in comparar(filas, puntos):
        print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
