"""Δ por vía v7 − v6 (medido+inferido, incierto, causa limite_fisico_mds) -> docs/evaluacion/mds_limite_delta.csv.
Uso: python scripts/mds_limite_delta.py [v7 v6]"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from platinus import config

RAIZ = Path(__file__).resolve().parent.parent
RES = config.DATA_DIR / "resultados"


def cifras(d: dict) -> tuple[float, float, float]:
    c = d["totales"]["m2_por_categoria"]
    causa = d["vialidades"][0].get("incierto_causas_m2", {}).get("limite_fisico_mds", 0.0)
    return c.get("medido", 0.0) + c.get("inferido", 0.0), c.get("incierto", 0.0), causa


def main() -> None:
    nv, nb = (sys.argv[1:3] + ["v7", "v6"][len(sys.argv[1:3]):])[:2]
    filas = []
    for p in sorted((RES / nv).glob("*.json")):
        q = RES / nb / p.name
        if not q.exists():
            continue
        (m7, i7, c7), (m6, i6, _) = cifras(json.loads(p.read_text())), cifras(json.loads(q.read_text()))
        meta = p.with_suffix(".meta")
        nombre = json.loads(meta.read_text()).get("nombre", p.stem) if meta.exists() else p.stem
        filas.append({"via": nombre, f"medido_inf_{nb}": round(m6), f"medido_inf_{nv}": round(m7),
                      "d_medido_inf": round(m7 - m6),
                      "d_medido_pct": round(100 * (m7 - m6) / m6, 1) if m6 else "",
                      f"incierto_{nb}": round(i6), f"incierto_{nv}": round(i7), "d_incierto": round(i7 - i6),
                      "m2_limite_fisico_mds": round(c7)})
    ruta = RAIZ / "docs" / "evaluacion" / "mds_limite_delta.csv"
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    t = {k: sum(r[k] for r in filas) for k in ("d_medido_inf", "d_incierto", "m2_limite_fisico_mds")}
    print(len(filas), "vías", t, f"medido+inf {nb}={sum(r[f'medido_inf_{nb}'] for r in filas):,}")
    for r in sorted(filas, key=lambda r: r["d_medido_inf"])[:10]:
        print(r["via"][:30], r["d_medido_inf"], r["d_medido_pct"], r["d_incierto"])


if __name__ == "__main__":
    main()
