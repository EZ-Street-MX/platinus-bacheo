"""docs/evaluacion/mapa_resumen.csv: por vía PRIORITARIA, m² 2010 por categoría, cobertura fotos 2023+, ancho mediano fotos vs 2010, errores.
Ancho 2010 por tramo = (medido+inferido) en ventana ±30 m / longitud, la misma comparación que usa platinus.mapa (solo comparación, no validación).
Uso: python scripts/resumen_mapa.py"""
from __future__ import annotations

import csv
import json
import statistics as st
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from platinus import mapa  # noqa: E402
from platinus.prioritarias import PRIORITARIAS  # noqa: E402

SAL = RAIZ / "docs" / "evaluacion" / "mapa_resumen.csv"
MLY = RAIZ / "data" / "resultados" / "mapillary"
ANT = RAIZ / "data" / "resultados" / "anterior"
YA = {"Boulevard Solidaridad": "Bulevar Solidaridad"}


def errores(f: Path) -> dict:
    if not f.exists():
        return {}
    return {r["via"]: r["error"] for r in csv.DictReader(f.open(encoding="utf-8"))}


def main() -> None:
    e10, em = errores(ANT / "_errores.csv"), errores(MLY / "_errores.csv")
    filas = []
    for via in PRIORITARIAS:
        r = {"via": via}
        res = mapa.cargar(YA.get(via, via), "anterior")
        err = []
        if res:
            m = res["vialidades"][0].get("m2_por_categoria") or {}
            for k in ("medido", "inferido", "estimado", "incierto"):
                r[f"{k}_m2_2010"] = round(m.get(k, 0))
        else:
            err.append("2010: " + e10.get(via, "sin resultado"))
        slug = mapa._etiqueta(via)
        fc = MLY / f"{slug}_cobertura.geojson"
        if fc.exists():
            f = json.loads(fc.read_text())["features"]
            r["estaciones"] = len(f)
            r["pct_cobertura_fotos_2023"] = round(100 * sum(x["properties"]["con_foto"] for x in f) / len(f), 1) if f else 0.0
        elif via in em:
            err.append("cobertura: " + em[via])
        fm = MLY / f"{slug}.geojson"
        if fm.exists():
            d = mapa.cargar_mapillary(via, "imagen", comparar=bool(res)) or {"features": []}
            F = [x["properties"] for x in d["features"]]
            w = [p["ancho_m"] for p in F if p.get("ancho_m")]
            r["tramos_con_ancho_foto"] = len(w)
            if w:
                r["ancho_mediano_fotos_m"] = round(st.median(w), 1)
            c = [p["ancho_motor_2010_m"] for p in F if p.get("ancho_m") and p.get("ancho_motor_2010_m")]
            dp = [p["dif_pct"] for p in F if p.get("ancho_m") and p.get("dif_pct") is not None]
            if c:
                r["ancho_mediano_2010_m"] = round(st.median(c), 1)
                r["n_tramos_comparados"] = len(c)
                r["dif_mediana_pct"] = round(st.median(dp), 1) if dp else ""
        elif via in em:
            err.append("fotos: " + em[via])
        r["errores"] = " ; ".join(err)
        filas.append(r)
    cols = ["via", "medido_m2_2010", "inferido_m2_2010", "estimado_m2_2010", "incierto_m2_2010", "estaciones", "pct_cobertura_fotos_2023",
            "tramos_con_ancho_foto", "ancho_mediano_fotos_m", "ancho_mediano_2010_m", "n_tramos_comparados", "dif_mediana_pct", "errores"]
    with SAL.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols)
        w.writeheader()
        w.writerows(filas)
    print(SAL, len(filas))


if __name__ == "__main__":
    main()
