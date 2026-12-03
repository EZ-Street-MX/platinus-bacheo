# ruff: noqa: E501
"""Auditoría de las 51 vías prioritarias (data/resultados/v7 con nombre en docs/evaluacion/rango_m2_v7.csv).
Solo lectura. Salidas: docs/evaluacion/auditoria_51.csv y docs/research/auditoria-51.md.
Uso: nice -n 19 python scripts/auditoria_51.py [--datos DIR_v7] [--rango CSV]
Revisa: ancho/m²-km por tramo, traslape geométrico y de ways entre vías, longitud vs OSM (alternativas) y
cuadre del rango del CSV contra los JSON. Umbrales heurísticos de cribado, no mediciones."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
TRAMO_ANCHO = {"ambos": (3.0, 60.0), "A→B": (2.5, 30.0), "B→A": (2.5, 30.0), "enlace": (2.0, 20.0)}
SOLAPE_MIN_M2 = 100.0
LONG_RATIO = (0.5, 1.5)
TOL_PCT = 0.5
CAMPOS = ["via", "anomalia", "detalle", "valor", "referencia"]


def _f(via, anom, det="", valor="", ref=""):
    return {"via": via, "anomalia": anom, "detalle": det, "valor": valor, "referencia": ref}


def cargar(datos: Path, rango: Path):
    nombre_a_json = {}
    for m in datos.glob("*.meta"):
        try:
            nombre_a_json[json.loads(m.read_text(encoding="utf-8")).get("nombre")] = m.with_suffix(".json")
        except Exception:  # noqa: BLE001
            pass
    with rango.open(encoding="utf-8", newline="") as fh:
        filas = list(csv.DictReader(fh))
    return filas, nombre_a_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datos", default=str(RAIZ / "data/resultados/v7"))
    ap.add_argument("--rango", default=str(RAIZ / "docs/evaluacion/rango_m2_v7.csv"))
    a = ap.parse_args()
    import shapely
    from shapely.strtree import STRtree

    from platinus.unificada import _a_utm

    filas, mapa = cargar(Path(a.datos), Path(a.rango))
    out, geoms, ways, resumen, sin_ref = [], {}, defaultdict(set), [], []
    s_inf = s_json = s_inc = s_inc_json = 0.0
    for r in filas:
        via = r["via"]
        p = mapa.get(via)
        if not p or not p.exists() or p.stat().st_size == 0:
            out.append(_f(via, "sin_json", str(p)))
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            v = d["vialidades"][0]
        except Exception as e:  # noqa: BLE001
            out.append(_f(via, "json_ilegible", repr(e)[:80]))
            continue
        if not v.get("encontrada"):
            out.append(_f(via, "no_encontrada"))
            continue
        neta, nc = float(v["neta_asfalto_m2"]), float(v["no_confirmado_m2"])
        rn = v.get("rango_neta_m2") or [neta, neta]
        inf_csv, inc_csv = float(r["inferior_m2_v7"]), float(r["incierto_m2_v7"])
        s_inf, s_json, s_inc, s_inc_json = s_inf + inf_csv, s_json + rn[0], s_inc + inc_csv, s_inc_json + nc
        if abs(inf_csv - rn[0]) > max(1.0, rn[0] * TOL_PCT / 100):
            out.append(_f(via, "rango_csv_vs_json_inferior", "inferior_csv != rango_neta_m2[0]", inf_csv, rn[0]))
        if abs(inc_csv - nc) > max(1.0, nc * TOL_PCT / 100):
            out.append(_f(via, "rango_csv_vs_json_incierto", "incierto_csv != no_confirmado_m2", inc_csv, nc))
        if abs(neta - rn[0]) > max(1.0, neta * 0.005):
            out.append(_f(via, "neta_vs_rango_json", "neta_asfalto_m2 != rango_neta_m2[0]", neta, rn[0]))
        segs = v.get("segmentos") or []
        a_seg = sum(s.get("area_m2") or 0 for s in segs)
        bruta = float(v.get("superficie_bruta_m2") or 0)
        if bruta and abs(a_seg - bruta) / bruta > 0.05:
            out.append(_f(via, "suma_segmentos_vs_bruta", "Σ area_m2 de segmentos difiere >5% de superficie_bruta", round(a_seg), round(bruta)))
        # tramos
        for s in segs:
            L, A = s.get("longitud_m") or 0, s.get("area_m2") or 0
            if L <= 0:
                continue
            w = A / L
            lo, hi = TRAMO_ANCHO.get(s.get("sentido"), (2.5, 60.0))
            if w < lo or w > hi:
                out.append(_f(via, "tramo_ancho_fuera", f"{s.get('id')} sentido={s.get('sentido')} L={L:.0f} m2/km={w * 1000:.0f}", round(w, 1), f"{lo}-{hi}"))
        for s in segs:
            if s.get("via_osm_id"):
                ways[s["via_osm_id"]].add(via)
        # longitud vs OSM (alternativas con mismo nombre; la primera es la propia búsqueda)
        L = float(v.get("longitud_corredor_m") or 0)
        osm = [x["longitud_m"] for x in v.get("alternativas", []) if x.get("nombre") in (v.get("nombres_osm_fusionados") or [])]
        ref = sum(osm) if osm else None  # sin alternativas del mismo nombre no hay referencia OSM independiente
        if not ref:
            sin_ref.append(via)
        if L == 0:
            out.append(_f(via, "longitud_cero"))
        elif ref and not LONG_RATIO[0] <= L / ref <= LONG_RATIO[1] and osm is not None:
            out.append(_f(via, "longitud_vs_osm", f"corredor/ref={L / ref:.2f} (alternativas)", round(L), round(ref)))
        if L and neta + nc and not 3 <= (neta + nc) / L <= 60:
            out.append(_f(via, "ancho_efectivo_fuera_3_60", "", round((neta + nc) / L, 1)))
        if L and (neta + nc) / L > 0 and (nc / (neta + nc) > 0.8):
            out.append(_f(via, "incierto_gt_80", "", round(100 * nc / (neta + nc), 1)))
        resumen.append((via, L, neta, nc, round((neta + nc) / L) if L else 0))
        g = _a_utm(v.get("geometria"))
        if not g.is_empty:
            geoms[via] = shapely.make_valid(g).buffer(0)
    # ways compartidas
    for w, vs in ways.items():
        if len(vs) > 1:
            out.append(_f(";".join(sorted(vs)), "way_compartida", f"way {w} en {len(vs)} vías"))
    # traslape geométrico (misma calzada en dos vías)
    nombres = list(geoms)
    arbol = STRtree([geoms[n] for n in nombres])
    solape_total = 0.0
    for i, n in enumerate(nombres):
        for j in arbol.query(geoms[n]):
            if j <= i:
                continue
            m = nombres[j]
            ar = geoms[n].intersection(geoms[m]).area
            if ar >= SOLAPE_MIN_M2:
                solape_total += ar
                out.append(_f(f"{n};{m}", "traslape_geometrico", f"Σ área común {ar:.0f} m2", round(ar), ""))
    cnt = Counter(f["anomalia"] for f in out)
    pc = RAIZ / "docs/evaluacion/auditoria_51.csv"
    pc.parent.mkdir(parents=True, exist_ok=True)
    with pc.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, CAMPOS)
        w.writeheader()
        w.writerows(out)
    md = [
        "# Auditoría de las 51 vías prioritarias (v7)", "",
        "Generado por `scripts/auditoria_51.py` (re-ejecutable, solo lectura). Umbrales heurísticos de cribado. Detalle: `docs/evaluacion/auditoria_51.csv`.", "",
        f"Vías en `rango_m2_v7.csv`: {len(filas)}; JSON auditados: {len(resumen)}.",
        f"Cuadre: Σ inferior CSV = {s_inf:,.0f} vs Σ rango_neta[0] JSON = {s_json:,.0f}; Σ incierto CSV = {s_inc:,.0f} vs Σ no_confirmado JSON = {s_inc_json:,.0f}.",
        f"Vías sin referencia OSM independiente de longitud (sin alternativas del mismo nombre): {len(sin_ref)} de {len(resumen)}.",
        f"Traslape geométrico entre pares (≥ {SOLAPE_MIN_M2:.0f} m²): Σ = {solape_total:,.0f} m² (cota de doble conteo si ambas vías lo cuentan).", "",
        "| anomalía | n |", "|---|---|",
    ]  # fmt: skip
    md += [f"| {k} | {v} |" for k, v in cnt.most_common()] or ["| (ninguna) | 0 |"]
    md += [
        "", "Notas: longitud de referencia = alternativas OSM del mismo nombre si existen; si no, no hay referencia (no se usa el propio motor). Traslapes pequeños (mediana ~260 m²) son cruces; revisar los > 1000 m².",
        "m²-km por tramo = area_m2/longitud_m·1000 (el ancho incluye todos los carriles del sentido).", "",
    ]  # fmt: skip
    (RAIZ / "docs/research/auditoria-51.md").write_text("\n".join(md), encoding="utf-8")
    print(f"{len(out)} anomalías; {dict(cnt)}")


if __name__ == "__main__":
    main()
