"""docs/evaluacion/comparacion_motores.csv: motor «anterior» vs «nuevo» por vía (misma ortofoto INEGI 2010).
Columnas: m² por categoría, neta, diferencia %, % incierto y causa dominante del incierto (motor nuevo).
Comparación, no validación. Uso: python scripts/comparar_motores.py [motor_a motor_b]"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RES = RAIZ / "data" / "resultados"
CATS = ("medido", "inferido", "estimado", "incierto")


def _leer(motor: str) -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (RES / motor).glob("*.json")}


def _causas(d: dict) -> Counter:
    c: Counter = Counter()
    for v in d.get("vialidades") or []:
        inc = (v.get("geometrias_categorias") or {}).get("incierto") or {}
        for f in inc.get("features", []) if isinstance(inc, dict) else []:
            pr = f.get("properties") or {}
            c[pr.get("causa", "sin_causa")] += float(pr.get("area_m2") or 0) or 1.0
    return c


def fila(slug: str, a: dict | None, n: dict | None) -> dict:
    r: dict = {"via": slug}
    for tag, d in (("ant", a), ("nvo", n)):
        cat = ((d or {}).get("totales") or {}).get("m2_por_categoria") or {}
        for c in CATS:
            r[f"{c}_m2_{tag}"] = round(cat.get(c, 0.0), 1) if d else ""
        r[f"neta_m2_{tag}"] = round(sum(cat.get(c, 0.0) for c in CATS[:3]), 1) if d else ""
        tot = sum(cat.get(c, 0.0) for c in CATS)
        r[f"pct_incierto_{tag}"] = round(100 * cat.get("incierto", 0.0) / tot, 1) if d and tot else ""
    if a and n and r["neta_m2_ant"]:
        r["dif_neta_pct"] = round(100 * (r["neta_m2_nvo"] - r["neta_m2_ant"]) / r["neta_m2_ant"], 1)
    else:
        r["dif_neta_pct"] = ""
    cs = _causas(n) if n else Counter()
    r["causa_incierto_dominante"] = cs.most_common(1)[0][0] if cs else ""
    return r


def main() -> None:
    a, b = (sys.argv[1:3] + ["anterior", "nuevo"][len(sys.argv[1:3]):])[:2]
    ant, nvo = _leer(a), _leer(b)
    filas = [fila(s, ant.get(s), nvo.get(s)) for s in sorted(set(ant) | set(nvo))]
    nombre = "comparacion_motores.csv" if (a, b) == ("anterior", "nuevo") else f"comparacion_{a}_{b}.csv"
    out = RAIZ / "docs" / "evaluacion" / nombre
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    ambos = [r for r in filas if r["dif_neta_pct"] != ""]
    print(f"{out.relative_to(RAIZ)}: {len(filas)} vías, {len(ambos)} con ambos motores")
    for k in ("ant", "nvo"):
        v = [r[f"pct_incierto_{k}"] for r in ambos if r[f"pct_incierto_{k}"] != ""]
        if v:
            print(f"  % incierto medio {k}: {sum(v) / len(v):.1f}")


if __name__ == "__main__":
    main()
