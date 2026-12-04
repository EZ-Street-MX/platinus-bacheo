"""Auditoría de resultados v7 de ciudad (nombradas + sin nombre). Re-ejecutable, solo lectura de resultados.
Salidas: docs/evaluacion/auditoria_ciudad.csv (una fila por anomalía) y docs/research/auditoria-ciudad.md.
Uso: nice -n 19 python scripts/auditoria_ciudad.py [--datos DIR_resultados]
Umbrales m²/km: heurísticos de cribado (ancho pavimentado total ≈ m²/1000), NO mediciones."""

# ruff: noqa: E501
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ANCHO_MIN_M, ANCHO_MAX_M, INCIERTO_MAX_PCT = 3.0, 60.0, 80.0
# m²/km (= ancho efectivo en m × 1000, ambos sentidos): (mínimo, máximo) por highway OSM
RANGO_M2_KM = {
    "motorway": (7000, 60000), "trunk": (6000, 50000), "primary": (5000, 40000),
    "secondary": (4000, 30000), "tertiary": (3500, 25000), "unclassified": (3000, 20000),
    "residential": (3000, 20000), "living_street": (2500, 15000),
    "motorway_link": (3000, 20000), "trunk_link": (3000, 20000), "primary_link": (3000, 20000),
    "secondary_link": (3000, 20000), "tertiary_link": (3000, 20000),
    "(nombrada)": (3000, 60000),
}  # fmt: skip
CAMPOS = ["tipo", "id", "clase", "anomalia", "detalle", "longitud_m", "total_m2", "m2_por_km", "incierto_pct"]


def _cargar(d: Path):
    for f in sorted(d.glob("*.json")):
        if f.name.startswith("_"):
            continue
        try:
            txt = f.read_text(encoding="utf-8")
            yield f, (json.loads(txt) if txt.strip() else None), None
        except Exception as e:  # noqa: BLE001
            yield f, None, repr(e)[:120]


def _errores_csv(d: Path):
    p = d / "_errores.csv"
    if p.exists():
        with p.open(encoding="utf-8", newline="") as fh:
            yield from csv.DictReader(fh)


def _fila(tipo, id_, clase, anom, det="", m=None):
    m = m or {}
    return {
        "tipo": tipo, "id": id_, "clase": clase, "anomalia": anom, "detalle": det,
        "longitud_m": m.get("long", ""), "total_m2": m.get("total", ""),
        "m2_por_km": m.get("m2km", ""), "incierto_pct": m.get("inc", ""),
    }  # fmt: skip


def metricas(d: dict, sn: dict | None):
    t = d.get("totales") or {}
    v = (d.get("vialidades") or [{}])[0]
    long_corr = float(t.get("longitud_corredor_m") or v.get("longitud_corredor_m") or 0)
    total = float(t.get("neta_asfalto_m2") or 0) + float(t.get("no_confirmado_m2") or 0)
    cat = t.get("m2_por_categoria") or {}
    sc = sum(float(x or 0) for x in cat.values())
    inc = 100 * float(cat.get("incierto") or 0) / sc if sc else 0.0
    long_ref = long_corr or float((sn or {}).get("longitud_m") or 0)
    m2km = total / (long_ref / 1000) if long_ref else None
    return {
        "long_corr": long_corr, "long": round(long_ref, 1), "total": round(total, 1),
        "m2km": None if m2km is None else round(m2km),
        "ancho": total / long_ref if long_ref else None, "inc": round(inc, 1),
    }  # fmt: skip


def auditar(base: Path):
    filas, ways_nombradas, ways_sn = [], defaultdict(list), {}
    n = Counter()
    resumen_clase = defaultdict(list)
    suma = {"nombradas": 0.0, "sin_nombre": 0.0, "doble": 0.0}
    for tipo, sub in (("nombrada", "v7"), ("sin_nombre", "v7_sinnombre")):
        d = base / sub
        if not d.is_dir():
            continue
        for e in _errores_csv(d):
            filas.append(_fila(tipo, e.get("id") or "?", "", "error_proceso", (e.get("error") or "")[:100]))
        for f, dat, err in _cargar(d):
            id_ = f.stem
            n[tipo] += 1
            if err or not dat:
                filas.append(_fila(tipo, id_, "", "json_vacio_o_ilegible", err or "vacío"))
                continue
            sn = dat.get("sin_nombre") or {}
            clase = sn.get("clase") or "(nombrada)"
            vs = dat.get("vialidades") or []
            if not vs or not vs[0].get("encontrada"):
                filas.append(_fila(tipo, id_, clase, "no_encontrada", "sin vialidad encontrada"))
                continue
            m = metricas(dat, sn)
            suma["nombradas" if tipo == "nombrada" else "sin_nombre"] += m["total"]
            ways = {s.get("via_osm_id") for s in vs[0].get("segmentos", []) if s.get("via_osm_id")}
            if tipo == "nombrada":
                for w in ways:
                    ways_nombradas[w].append(id_)
            else:
                ways_sn[id_] = (set(sn.get("way_ids") or ways), m, clase)
            if m["long_corr"] == 0:
                det = "longitud_corredor_m=0" + (f" (sin_nombre.longitud_m={m['long']})" if m["long"] else "")
                filas.append(_fila(tipo, id_, clase, "longitud_cero", det, m))
            if m["ancho"] is not None:
                if m["ancho"] < ANCHO_MIN_M or m["ancho"] > ANCHO_MAX_M:
                    filas.append(_fila(tipo, id_, clase, "ancho_fuera_3_60m", f"ancho_efectivo={m['ancho']:.1f} m", m))
                lo, hi = RANGO_M2_KM.get(clase, RANGO_M2_KM["(nombrada)"])
                if not lo <= m["m2km"] <= hi:
                    filas.append(_fila(tipo, id_, clase, "m2_km_fuera_rango", f"rango {lo}-{hi}", m))
                resumen_clase[clase].append(m["m2km"])
            if m["inc"] > INCIERTO_MAX_PCT:
                filas.append(_fila(tipo, id_, clase, "incierto_gt_80", f"incierto={m['inc']}%", m))
    # duplicados: mismas ways en nombrada y grupo sin nombre (doble conteo), y entre grupos sin nombre
    por_way_sn = defaultdict(list)
    for id_, (ways, m, clase) in ways_sn.items():
        for w in ways:
            por_way_sn[w].append(id_)
        comunes = {w: ways_nombradas[w] for w in ways if w in ways_nombradas}
        if comunes:
            suma["doble"] += m["total"] * len(comunes) / max(len(ways), 1)
            nom = sorted({x for v in comunes.values() for x in v})
            det = f"{len(comunes)}/{len(ways)} ways en {';'.join(nom)[:80]}"
            filas.append(_fila("sin_nombre", id_, clase, "duplicado_con_nombrada", det, m))
    for w, ids in por_way_sn.items():
        if len(ids) > 1:
            filas.append(_fila("sin_nombre", ";".join(sorted(ids))[:120], "", "duplicado_entre_sin_nombre", f"way {w}"))
    return filas, n, resumen_clase, suma


def mediana(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datos", default=None, help="carpeta data/resultados (def.: la del repo)")
    a = ap.parse_args()
    base = Path(a.datos) if a.datos else RAIZ / "data" / "resultados"
    if not (base / "v7").is_dir() and not (base / "v7_sinnombre").is_dir():
        raise SystemExit(f"sin resultados en {base}; usar --datos")
    filas, n, rc, suma = auditar(base)
    out = RAIZ / "docs" / "evaluacion" / "auditoria_ciudad.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, CAMPOS)
        w.writeheader()
        w.writerows(filas)
    cnt = Counter(f["anomalia"] for f in filas)
    md = [
        "# Auditoría de resultados de ciudad (v7)", "",
        "Generado por `scripts/auditoria_ciudad.py` (re-ejecutable). Umbrales heurísticos de cribado, no mediciones.",
        f"Archivos leídos: nombradas={n['nombrada']}, sin nombre={n['sin_nombre']}. "
        "Detalle: `docs/evaluacion/auditoria_ciudad.csv`.", "",
        "Total m² (neta+no confirmado) leído: "
        f"nombradas={suma['nombradas']:,.0f}; sin nombre={suma['sin_nombre']:,.0f}; "
        f"doble conteo estimado (grupos sin nombre con ways ya en nombradas)={suma['doble']:,.0f}.", "",
        "## Anomalías por tipo", "", "| anomalía | n |", "|---|---|",
    ]  # fmt: skip
    md += [f"| {k} | {v} |" for k, v in cnt.most_common()] or ["| (ninguna) | 0 |"]
    md += ["", "## m²/km mediana por clase", "", "| clase | n | mediana | rango esperado |", "|---|---|---|---|"]
    md += [f"| {c} | {len(x)} | {mediana(x)} | {RANGO_M2_KM.get(c, ('?', '?'))} |" for c, x in sorted(rc.items())]
    md += [
        "", "## Notas",
        "- ancho efectivo = (neta + no confirmado) / longitud; incierto % = incierto / suma de categorías.",
        "- Duplicados por `via_osm_id`/`way_ids` (no geométrico); la clase de nombradas no está en el JSON.", "",
    ]  # fmt: skip
    (RAIZ / "docs" / "research" / "auditoria-ciudad.md").write_text("\n".join(md), encoding="utf-8")
    print(f"{len(filas)} anomalías; {dict(cnt)}")


if __name__ == "__main__":
    main()
