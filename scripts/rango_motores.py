"""docs/evaluacion/rango_m2.csv: m² por vía como RANGO entre dos motores (docs/research/panel-decision.md).
inferior = medido+inferido del motor bajo (v6); superior = el del motor alto (v5); incierto aparte.
No es IC: es desacuerdo entre versiones. Uso: python scripts/rango_motores.py [bajo alto]
(par distinto de v6 v5 -> rango_m2_<bajo>.csv, sin tocar rango_m2.csv)"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RES = RAIZ / "data" / "resultados"


def m2(d: dict) -> tuple[float, float]:
    c = d["totales"]["m2_por_categoria"]
    return c.get("medido", 0.0) + c.get("inferido", 0.0), c.get("incierto", 0.0)


def main() -> None:
    bajo, alto = (sys.argv[1:3] + ["v6", "v5"][len(sys.argv[1:3]):])[:2]
    filas, tot = [], [0.0, 0.0, 0.0]
    for p in sorted((RES / bajo).glob("*.json")):
        q = RES / alto / p.name
        if not q.exists() or not p.with_suffix(".meta").exists():  # sin .meta = archivo de prueba suelto
            continue
        db = json.loads(p.read_text())
        (b, inc), (a, _) = m2(db), m2(json.loads(q.read_text()))
        causas: dict[str, float] = {}
        for v in db.get("vialidades", []):
            for k, x in (v.get("incierto_causas_m2") or {}).items():
                causas[k] = causas.get(k, 0.0) + x
        meta = p.with_suffix(".meta")
        nombre = json.loads(meta.read_text()).get("nombre", p.stem) if meta.exists() else p.stem
        lo, hi = min(a, b), max(a, b)
        filas.append({"via": nombre, f"inferior_m2_{bajo}": round(lo), f"superior_m2_{alto}": round(hi),
                      "amplitud_pct": round(100 * (hi - lo) / hi, 1) if hi else "",
                      f"incierto_m2_{bajo}": round(inc),
                      "causas_incierto_m2": json.dumps(
                          {k: round(x) for k, x in sorted(causas.items(), key=lambda t: -t[1]) if x >= 1})})
        tot = [tot[0] + lo, tot[1] + hi, tot[2] + inc]
    filas.sort(key=lambda r: -r[f"superior_m2_{alto}"])
    nom = "rango_m2.csv" if (bajo, alto) == ("v6", "v5") else f"rango_m2_{bajo}.csv"
    out = RAIZ / "docs" / "evaluacion" / nom
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    print(f"{out.relative_to(RAIZ)}: {len(filas)} vías; total {tot[0]:,.0f} – {tot[1]:,.0f} m²"
          f" (+ incierto {tot[2]:,.0f})")


if __name__ == "__main__":
    main()
