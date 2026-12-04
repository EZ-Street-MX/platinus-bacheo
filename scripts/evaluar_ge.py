"""Valida la captura de Google Earth y compara con v8 por partición: anchos (ge_captura) o áreas (--tramos).

La comparación solo se muestra con la captura completa (cada punto medido o con motivo en `nota`),
para que quien mide no vea ancho_v8 antes de tiempo.
Uso: python scripts/evaluar_ge.py [--tramos] [--captura RUTA] [--puntos RUTA]
"""
from __future__ import annotations

import argparse
import csv
import re
import statistics
from pathlib import Path

EV = Path(__file__).resolve().parent.parent / "docs" / "evaluacion"
CAMPOS = ["id", "via", "lat", "lon", "ancho_medido_m", "fecha_imagen", "dudoso_si_no", "nota"]
CAMPOS_TRAMOS = ["id", "via", "lat_ini", "lon_ini", "lat_fin", "lon_fin", "largo_m", "area_medida_m2",
                 "fecha_imagen", "dudoso_si_no", "nota"]
# modo: (columnas de captura, columna medida, columna v8, rango válido)
MODOS = {"anchos": (CAMPOS, "ancho_medido_m", "ancho_v8_m", (1, 60)),
         "areas": (CAMPOS_TRAMOS, "area_medida_m2", "area_v8_m2", (50, 50000))}
FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def leer(ruta: Path) -> tuple[list[str], list[dict]]:
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def validar(campos: list[str], filas: list[dict], puntos: list[dict], modo: str = "anchos") -> list[str]:
    """Errores de estructura y contenido; lista vacía si la hoja es válida."""
    esperado, col, _, (lo, hi) = MODOS[modo]
    err = []
    if campos != esperado:
        err.append(f"columnas {campos} != {esperado}")
    if [f.get("id") for f in filas] != [p["id"] for p in puntos]:
        err.append("ids u orden distintos de ge_puntos")
    for f in filas:
        i, a = f.get("id"), (f.get(col) or "").strip()
        if a:
            try:
                if not lo <= float(a) <= hi:
                    err.append(f"{i}: {col} fuera de {lo}–{hi}")
            except ValueError:
                err.append(f"{i}: {col} no numérico")
            if not FECHA.match(f.get("fecha_imagen") or ""):
                err.append(f"{i}: fecha_imagen debe ser AAAA-MM-DD")
            if f.get("dudoso_si_no") not in ("si", "no"):
                err.append(f"{i}: dudoso_si_no debe ser si/no")
    return err


def completa(filas: list[dict], modo: str = "anchos") -> bool:
    col = MODOS[modo][1]
    return all((f.get(col) or "").strip() or (f.get("nota") or "").strip() for f in filas)


def comparar(filas: list[dict], puntos: list[dict], modo: str = "anchos") -> list[dict]:
    """Error v8 − medido por partición; con y sin dudosos. Sin mediciones → n = 0, sin cifras."""
    _, col, ref, _ = MODOS[modo]
    v8 = {p["id"]: p for p in puntos}
    salida = []
    for part in ("AJUSTE", "PRUEBA"):
        for con_dudosos in (True, False):
            e = [float(v8[f["id"]][ref]) - float(f[col]) for f in filas
                 if f[col].strip() and v8[f["id"]]["particion"] == part
                 and (con_dudosos or f["dudoso_si_no"] == "no")]
            m = [float(f[col]) for f in filas if f[col].strip()
                 and v8[f["id"]]["particion"] == part and (con_dudosos or f["dudoso_si_no"] == "no")]
            fila = {"particion": part, "dudosos": "incluidos" if con_dudosos else "excluidos", "n": len(e)}
            if e:
                u = "m" if modo == "anchos" else "m2"
                fila |= {f"sesgo_{u}": round(statistics.mean(e), 2),
                         f"mae_{u}": round(statistics.mean(map(abs, e)), 2),
                         "error_rel_pct": round(100 * sum(map(abs, e)) / sum(m), 1)}
            salida.append(fila)
    return salida


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tramos", action="store_true", help="áreas de ge_tramos en vez de anchos de ge_puntos")
    ap.add_argument("--captura", type=Path)
    ap.add_argument("--puntos", type=Path)
    a = ap.parse_args()
    modo = "areas" if a.tramos else "anchos"
    base = "ge_tramos" if a.tramos else "ge"
    campos, filas = leer(a.captura or EV / f"{base}_captura.csv")
    _, puntos = leer(a.puntos or EV / ("ge_tramos.csv" if a.tramos else "ge_puntos.csv"))
    err = validar(campos, filas, puntos, modo)
    medidos = sum(bool(f[MODOS[modo][1]].strip()) for f in filas)
    dudosos = sum(f["dudoso_si_no"] == "si" for f in filas)
    print(f"{medidos} medidos, {dudosos} dudosos, {len(filas) - medidos} sin medir")
    if err:
        print("\n".join(err[:30]))
        return 1
    if not completa(filas, modo):
        print("captura incompleta: la comparación con v8 se muestra al terminar")
        return 0
    for r in comparar(filas, puntos, modo):
        print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
