# ruff: noqa: E501
"""Triple colocación (Stoffelen 1998; McColl et al. 2014) de 3 fuentes de ancho por tramo de 50 m + fusión.

Fuentes (ancho total de asfalto en la sección del tramo, todas las calzadas):
  A  imagen INEGI 2010, motor «nuevo»: área medido+inferido en ventana plana ±30 m / longitud (platinus.mapa._ancho_motor).
  B  fotos Mapillary 2023+: `ancho_m` de la estación (data/resultados/mapillary/<slug>.geojson).
  C  Sentinel-2 2025 (compuesto en caché de scripts/cambio_sentinel2.py): desmezcla NNLS «integral menos fondo» por transecto ±40 m.
Se excluyen tramos con cambio Sentinel-2 2017→2025 (clase != sin_cambio) y tramos a < RADIO_CRUCE_M de un cruce.
Supuestos: errores independientes entre fuentes y de la señal, misma señal (la verdad cambia entre 2010/2023/2025: se
excluye solo el cambio detectado). El sesgo absoluto NO se ancla (no hay referencia): solo se estiman σ y sesgos relativos.

Uso: PLATINUS_DATA_DIR=<repo>/data PLATINUS_INDICE_OSM=<idx> python -m scripts.triple_colocacion [--recolectar] [--boot 2000]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
RADIO_CRUCE_M = 25.0
PASO_M = 50.0
Z95 = 1.96
FUENTES = ("A", "B", "C")
EVAL = RAIZ / "docs" / "evaluacion"
MOTOR = "v4"  # carpeta data/resultados/<motor>/ de la fuente A (--motor)


# ---------------------------------------------------------------- estadística pura
def covarianzas(X: np.ndarray) -> np.ndarray:
    return np.cov(np.asarray(X, float), rowvar=False)


def triple(X: np.ndarray) -> dict:
    """σ de error de cada columna (3 fuentes) y escala relativa a la columna 0.

    estándar (sin escala): σ_i² = <(x_i−x_j)(x_i−x_k)> = C_ii − C_ij − C_ik + C_jk (misma escala/sin sesgo multiplicativo).
    con escala (McColl): σ_i² = C_ii − C_ij·C_ik / C_jk;  pendiente de i respecto de 0: β_i = C_ij / C_0j (j≠0,i).
    Una varianza negativa (ruido de muestreo) se devuelve como NaN en la versión con escala y se conserva en la estándar.
    """
    C = covarianzas(X)
    est, esc = np.full(3, np.nan), np.full(3, np.nan)
    for i in range(3):
        j, k = [m for m in range(3) if m != i]
        est[i] = C[i, i] - C[i, j] - C[i, k] + C[j, k]
        if abs(C[j, k]) > 1e-12:
            esc[i] = C[i, i] - C[i, j] * C[i, k] / C[j, k]
    beta = np.array(
        [
            1.0,
            C[1, 2] / C[0, 2] if abs(C[0, 2]) > 1e-12 else np.nan,
            C[1, 2] / C[0, 1] if abs(C[0, 1]) > 1e-12 else np.nan,
        ]
    )
    return {"var_estandar": est, "var_escala": esc, "beta": beta, "cov": C}


def _sig(v: np.ndarray) -> np.ndarray:
    return np.where(v > 0, np.sqrt(np.where(v > 0, v, np.nan)), np.nan)


def pendiente_intercepto(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    """b = α + β·a por Deming (varianzas de error iguales a σ desconocidas → ortogonal; robusto frente a MCO atenuado)."""
    ma, mb = a.mean(), b.mean()
    sxx, syy, sxy = a.var(ddof=1), b.var(ddof=1), np.cov(a, b)[0, 1]
    if abs(sxy) < 1e-12:
        return float("nan"), float("nan")
    beta = (syy - sxx + math.sqrt((syy - sxx) ** 2 + 4 * sxy**2)) / (2 * sxy)
    return float(beta), float(mb - beta * ma)


def escala_tc(X: np.ndarray) -> list[float]:
    """[β_B, α_B, β_C, α_C] de B y C respecto de A por triple colocación (β_k = pendiente de k vs señal en unidades de A;
    no se atenúa por el ruido de A como MCO): β_B = C_BC/C_AC, β_C = C_BC/C_AB; α_k = media_k − β_k·media_A."""
    b = triple(X)["beta"]
    m = np.asarray(X, float).mean(0)
    return [float(b[1]), float(m[1] - b[1] * m[0]), float(b[2]), float(m[2] - b[2] * m[0])]


def bootstrap_por_via(X: np.ndarray, vias: np.ndarray, n: int = 2000, seed: int = 0) -> dict:
    """Remuestreo de vías completas (bloques) → percentiles 2.5/50/97.5 de σ y pendientes/interceptos vs A."""
    rng = np.random.default_rng(seed)
    uv = np.unique(vias)
    idx = {v: np.flatnonzero(vias == v) for v in uv}
    sig_e, sig_s, bet, sesg = [], [], [], []
    for _ in range(n):
        ch = rng.choice(uv, len(uv))
        ii = np.concatenate([idx[v] for v in ch])
        t = triple(X[ii])
        sig_e.append(_sig(t["var_estandar"]))
        sig_s.append(_sig(t["var_escala"]))
        sesg.append(escala_tc(X[ii]))
        bet.append(t["beta"])
    q = lambda M: np.nanpercentile(np.array(M), [2.5, 50, 97.5], axis=0)  # noqa: E731
    neg = lambda M: np.mean(np.isnan(np.array(M)), axis=0)  # noqa: E731
    return {
        "sig_estandar": q(sig_e),
        "sig_escala": q(sig_s),
        "sesgo": q(sesg),
        "beta": q(bet),
        "frac_neg_estandar": neg(sig_e),
        "frac_neg_escala": neg(sig_s),
    }


def sesgo_robusto(ic_pend: tuple[float, float], ic_int: tuple[float, float], ancho_max: float = 0.5) -> bool:
    """Corregir el sesgo relativo solo si el IC95 (bootstrap por vía) de la pendiente excluye 1 (o el intercepto excluye 0)
    y es estrecho (<ancho_max). Si no, la diferencia no se distingue de ruido de muestreo: no se corrige."""
    if not all(np.isfinite([*ic_pend, *ic_int])):
        return False
    estrecho = (ic_pend[1] - ic_pend[0]) < ancho_max
    distinto = not (ic_pend[0] <= 1 <= ic_pend[1]) or not (ic_int[0] <= 0 <= ic_int[1])
    return bool(estrecho and distinto)


def fusionar(w: np.ndarray, sig: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Inversa de la varianza por fila; NaN = fuente ausente. Devuelve (ancho, σ)."""
    w = np.asarray(w, float)
    p = np.where(np.isfinite(w) & np.isfinite(sig)[None, :], 1.0 / np.asarray(sig) ** 2, 0.0)
    sp = p.sum(1)
    num = np.where(p > 0, np.nan_to_num(w) * p, 0).sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(sp > 0, num / sp, np.nan), np.where(sp > 0, 1 / np.sqrt(sp), np.nan)


def hampel(y: np.ndarray, sig: np.ndarray, ventana: int = 5, k: float = 3.0) -> np.ndarray:
    """Suavizado robusto a lo largo del eje: un valor se sustituye por la mediana local solo si se aleja > k·max(σ_i, 1.48·MAD)."""
    y = np.asarray(y, float)
    out = y.copy()
    h = ventana // 2
    for i in range(len(y)):
        loc = y[max(0, i - h) : i + h + 1]
        loc = loc[np.isfinite(loc)]
        if len(loc) < 3 or not np.isfinite(y[i]):
            continue
        med = np.median(loc)
        s = max(1.4826 * np.median(np.abs(loc - med)), sig[i] if np.isfinite(sig[i]) else 0.0)
        if abs(y[i] - med) > k * s:
            out[i] = med
    return out


def sigma_m2(
    L: np.ndarray, sig: np.ndarray, modelo: str, ell_m: float = 200.0, s: np.ndarray | None = None
) -> float:
    """σ del área Σ L_i W_i (m²): 'independiente', 'correlado' (ρ=1) o 'exp' (ρ=exp(−|Δs|/ℓ) a lo largo del eje)."""
    a = L * sig
    if modelo == "independiente":
        return float(math.sqrt(np.sum(a**2)))
    if modelo == "correlado":
        return float(a.sum())
    d = np.abs(s[:, None] - s[None, :])
    return float(math.sqrt(a @ np.exp(-d / ell_m) @ a))


# ---------------------------------------------------------------- recolección (E/S real)
def _slugs_utiles(D: Path) -> list[str]:
    return sorted(
        f.stem
        for f in (D / "resultados" / MOTOR).glob("*.json")
        if (D / "resultados" / "sentinel2" / f"{f.stem}.geojson").exists()
    )


def _asfalto_nuevo(slug: str, D: Path):
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform, unary_union

    d = json.loads((D / "resultados" / MOTOR / f"{slug}.json").read_text(encoding="utf-8"))
    gc = (d.get("vialidades") or [{}])[0].get("geometrias_categorias") or {}
    t = Transformer.from_crs(4326, 32612, always_xy=True).transform
    partes = []
    for cat in ("medido", "inferido"):
        g = gc.get(cat)
        if not g:
            continue
        gs = [x["geometry"] for x in g["features"]] if g.get("type") == "FeatureCollection" else [g]
        partes += [transform(t, shape(x)) for x in gs if x]
    return (unary_union(partes) if partes else None), t


def _saturacion(cota: float, linea_xy, asf, asf_b, ext_max: float) -> dict:
    """3 transectos × 2 lados: longitud contigua de asfalto desde el eje hasta el primer vacío o la cota."""
    from shapely.geometry import LineString, Point

    p0, p1 = np.array(linea_xy[0]), np.array(linea_xy[-1])
    d = p1 - p0
    u = d / (np.linalg.norm(d) or 1.0)
    n = np.array([-u[1], u[0]])
    sat, sat_ext, tot = 0, 0, 0
    lados = []
    for s in (0.2, 0.5, 0.8):
        c = p0 + d * s
        for sg in (1, -1):
            if asf is None or not asf_b.contains(Point(*c)):
                continue  # el eje no está sobre asfalto medido: no es un lado evaluable
            seg = LineString([c, c + sg * n * ext_max])
            inter = asf.intersection(seg)
            geoms = list(inter.geoms) if hasattr(inter, "geoms") else [inter]
            L = 0.0
            for g in sorted(
                (g for g in geoms if g.length > 0), key=lambda g: seg.project(Point(g.coords[0]))
            ):
                a = seg.project(Point(g.coords[0]))
                if a > L + 0.6:
                    break
                L = max(L, seg.project(Point(g.coords[-1])))
            tot += 1
            sat += L >= cota - 0.5
            sat_ext += L >= ext_max - 0.5
            lados.append(L)
    return {"lados": tot, "sat_cota": sat, "sat_ext": sat_ext}


def recolectar(D: Path, salida: Path) -> list[dict]:
    from shapely.geometry import LineString
    from shapely.ops import transform

    from platinus import config, corridor, mapa, medicion
    from platinus.vias_nuevas import AnchoS2
    from scripts.vias_nuevas import cargar_s2, endmiembros

    filas, lineas = [], []
    pre = {}
    for slug in _slugs_utiles(D):
        s2 = json.loads((D / "resultados" / "sentinel2" / f"{slug}.geojson").read_text())["features"]
        mly = {}
        mf = D / "resultados" / "mapillary" / f"{slug}.geojson"
        if mf.exists():
            for f in json.loads(mf.read_text())["features"]:
                p = f["properties"]
                if p.get("ancho_m"):
                    v, o = p["estacion"].split(":")
                    mly[f"{v}:{int(o) - 25}"] = (float(p["ancho_m"]), f["geometry"])
        asf, ut = _asfalto_nuevo(slug, D)
        asf_b = asf.buffer(0.6) if asf is not None else None
        nombre = s2[0]["properties"]["via"]
        try:
            cor = corridor.identificar(nombre)
            cruces = [c.xy for c in cor.cruces]
            cotas = {i: c for i, _, c in medicion.cotas_calzada(cor)}
        except Exception as e:  # noqa: BLE001
            print("sin corredor", slug, e, file=sys.stderr)
            cruces, cotas = [], {}
        from shapely.geometry import MultiPoint

        cr = MultiPoint(cruces) if cruces else None
        for f in s2:
            p = f["properties"]
            g = transform(ut, LineString(f["geometry"]["coordinates"]))
            if g.length < 5:
                continue
            xy = list(g.coords)
            wid = int(p["tramo"].split(":")[0])
            sat = (
                _saturacion(cotas[wid], xy, asf, asf_b, min(config.CTX_COTA_MAX_M, 2 * cotas[wid]))
                if wid in cotas
                else {"lados": 0, "sat_cota": 0, "sat_ext": 0}
            )
            a = (
                mapa._ancho_motor({"geometry": f["geometry"]}, asf, ut).get("ancho_motor_2010_m")
                if asf is not None
                else None
            )
            b = mly.get(p["tramo"], (None, None))[0]
            filas.append(
                {
                    "via": slug,
                    "tramo": p["tramo"],
                    "sentido": p["sentido"],
                    "longitud_m": round(g.length, 1),
                    "clase_s2": p["clase"],
                    "cruce": int(cr is not None and g.distance(cr) < RADIO_CRUCE_M),
                    "A": a,
                    "B": b,
                    "C": None,
                    "cota_m": cotas.get(wid),
                    **sat,
                }
            )
            lineas.append(g)
            pre[len(filas) - 1] = f["geometry"]
        print(slug, len(filas), flush=True)
    cubo, x0, y1 = cargar_s2()
    s2 = AnchoS2(cubo, x0, y1, endmiembros(cubo, x0, y1, lineas), 10.0)  # única implementación (platinus.vias_nuevas)
    print("endmembers (B02,B03,B04,B08,B11):\n", np.round(s2.endm, 3))
    for r, g in zip(filas, lineas, strict=True):
        w = s2.ancho(g, paso_est=10.0)
        r["C"] = None if w is None else round(w["ancho_total_m"], 2)
    salida.parent.mkdir(parents=True, exist_ok=True)
    with salida.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    json.dump({k: v for k, v in pre.items()}, (salida.parent / "_geom.json").open("w"))
    return filas


def _leer(csv_path: Path) -> list[dict]:
    def f(x):
        return float(x) if x not in ("", "None", None) else float("nan")

    out = []
    for r in csv.DictReader(csv_path.open(encoding="utf-8")):
        for k in ("A", "B", "C", "longitud_m", "cota_m"):
            r[k] = f(r[k])
        for k in ("cruce", "lados", "sat_cota", "sat_ext"):
            r[k] = int(r[k])
        out.append(r)
    return out


def _fmt(q) -> str:
    return f"{q[1]:.2f} [{q[0]:.2f}, {q[2]:.2f}]"


def main() -> None:
    from platinus import config

    ap = argparse.ArgumentParser()
    ap.add_argument("--motor", default="v4")
    ap.add_argument("--recolectar", action="store_true")
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--ell", type=float, default=200.0)
    a = ap.parse_args()
    global MOTOR
    MOTOR = a.motor
    suf = "" if MOTOR == "v4" else f"_{MOTOR}"
    D = config.DATA_DIR
    cache = D / "resultados" / "fusion" / f"_fuentes_{MOTOR}.csv"
    if a.recolectar or not cache.exists():
        recolectar(D, cache)
    filas = _leer(cache)

    # --- saturación (tarea 3): tramos evaluables de todas las vías
    ev = [r for r in filas if r["lados"] > 0]
    sat = {
        "tramos_evaluables": len(ev),
        "pct_algun_lado_sat_cota": 100 * np.mean([r["sat_cota"] > 0 for r in ev]),
        "pct_mayoria_lados_sat_cota": 100 * np.mean([r["sat_cota"] >= max(1, r["lados"] / 2) for r in ev]),
        "pct_lados_sat_cota": 100 * sum(r["sat_cota"] for r in ev) / sum(r["lados"] for r in ev),
        "pct_algun_lado_sat_ext": 100 * np.mean([r["sat_ext"] > 0 for r in ev]),
        "pct_A_ge_55m_ventana60": 100 * np.nanmean([r["A"] >= 55 for r in filas if np.isfinite(r["A"])]),
    }
    print("SATURACION", json.dumps({k: round(v, 1) for k, v in sat.items()}))

    # --- triple colocación
    exc_cambio = [r for r in filas if r["clase_s2"] != "sin_cambio"]
    ok = [
        r
        for r in filas
        if r["clase_s2"] == "sin_cambio" and not r["cruce"] and all(np.isfinite(r[k]) for k in FUENTES)
    ]
    # dedupe estaciones B repetidas (mismo tramo en vías con slugs duplicados)
    vistos, uniq = set(), []
    for r in ok:
        k = r["tramo"]
        if k not in vistos:
            vistos.add(k)
            uniq.append(r)
    ok = uniq
    X = np.array([[r[k] for k in FUENTES] for r in ok])
    vias = np.array([r["via"] for r in ok])
    print(
        f"n tramos con A,B,C: {len(ok)} en {len(set(vias))} vías; excluidos por cambio S2: "
        f"{sum(1 for r in exc_cambio if np.isfinite(r['B']))} (con B); cruce: {sum(r['cruce'] for r in filas if np.isfinite(r['B']))} (con B)"
    )
    t = triple(X)
    bt = bootstrap_por_via(X, vias, a.boot)
    sg_e, sg_s = _sig(t["var_estandar"]), _sig(t["var_escala"])
    print("medias A,B,C:", np.round(X.mean(0), 2), " sd:", np.round(X.std(0, ddof=1), 2))
    print("corr:", np.round(np.corrcoef(X, rowvar=False)[np.triu_indices(3, 1)], 2), "(AB, AC, BC)")
    for i, f in enumerate(FUENTES):
        print(
            f"σ_{f} estándar {sg_e[i]:.2f} m  IC95 boot [{bt['sig_estandar'][0][i]:.2f}, {bt['sig_estandar'][2][i]:.2f}]"
            f" (var<0 en {100 * bt['frac_neg_estandar'][i]:.0f} % réplicas) | con escala {sg_s[i]:.2f} "
            f"[{bt['sig_escala'][0][i]:.2f}, {bt['sig_escala'][2][i]:.2f}] (var<0 {100 * bt['frac_neg_escala'][i]:.0f} %)"
        )
    sb = {}
    for j, k in enumerate(("B", "C")):
        be, al = escala_tc(X)[2 * j : 2 * j + 2]
        qp, qi = bt["sesgo"][:, 2 * j], bt["sesgo"][:, 2 * j + 1]
        sb[k] = sesgo_robusto((qp[0], qp[2]), (qi[0], qi[2]))
        print(
            f"{k} vs A (triple colocación): pendiente {be:.2f} IC[{qp[0]:.2f},{qp[2]:.2f}], intercepto {al:.2f} m IC[{qi[0]:.2f},{qi[2]:.2f}]"
            f" -> corrección {'SI' if sb[k] else 'NO'}; sesgo medio {np.mean(X[:, j + 1] - X[:, 0]):+.2f} m"
        )

    # --- fusión
    sigma = sg_s.copy()
    for i in range(3):  # σ de uso: con escala si es válida, si no estándar; en unidades de A
        if not np.isfinite(sigma[i]):
            sigma[i] = sg_e[i]
    W = np.array([[r[k] for k in FUENTES] for r in filas], float)
    for j, k in enumerate(("B", "C")):
        if sb[k]:
            be, al = escala_tc(X)[2 * j : 2 * j + 2]
            W[:, j + 1] = (W[:, j + 1] - al) / be
            sigma[j + 1] = sigma[j + 1] / be
    if not np.all(np.isfinite(sigma)):
        print("σ no estimable en alguna fuente: fusión no válida", sigma)
        sys.exit(1)
    valid = np.array([r["clase_s2"] == "sin_cambio" and not r["cruce"] for r in filas])
    Wf, Sf = fusionar(W, sigma)
    Wf[~valid], Sf[~valid] = np.nan, np.nan
    por_via: dict[str, list[int]] = {}
    for i, r in enumerate(filas):
        por_via.setdefault(r["via"], []).append(i)
    suav = np.full(len(filas), np.nan)
    for _v, ii in por_via.items():  # por way, ordenado por tramo
        ways: dict[str, list[int]] = {}
        for i in ii:
            ways.setdefault(filas[i]["tramo"].split(":")[0], []).append(i)
        for _, jj in ways.items():
            jj = sorted(jj, key=lambda i: int(filas[i]["tramo"].split(":")[1]))
            suav[jj] = hampel(Wf[jj], Sf[jj])
    salida_csv = EVAL / f"anchos_fusionados{suf}.csv"
    out = []
    for i, r in enumerate(filas):
        out.append(
            {
                "via": r["via"],
                "tramo": r["tramo"],
                "longitud_m": r["longitud_m"],
                "A_2010_m": r["A"],
                "B_2023_m": r["B"],
                "C_2025_m": r["C"],
                "ancho_fusionado_m": None if not np.isfinite(suav[i]) else round(suav[i], 2),
                "sigma_m": None if not np.isfinite(Sf[i]) else round(Sf[i], 2),
                "excluido": "" if valid[i] else ("cambio_s2" if r["clase_s2"] != "sin_cambio" else "cruce"),
                "n_fuentes": int(np.isfinite(W[i]).sum()),
            }
        )
    EVAL.mkdir(parents=True, exist_ok=True)
    with salida_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, list(out[0]))
        w.writeheader()
        w.writerows(out)
    # IC por vía: solo tramos con B (donde la fusión usa las 3 fuentes) vs A solo, mismo conjunto
    print("\nVÍA | n | m2_A | semiancho A (±m2, ℓ) | m2_fus | semiancho fus | ratio")
    filas_via = []
    for v, ii in sorted(por_via.items()):
        ii = [i for i in ii if valid[i] and np.isfinite(suav[i]) and np.isfinite(W[i, 0])]
        if len(ii) < 5:
            continue
        L = np.array([filas[i]["longitud_m"] for i in ii])
        s = np.array(
            [float(filas[i]["tramo"].split(":")[1]) + 1e7 * int(filas[i]["tramo"].split(":")[0]) for i in ii]
        )
        mA, mF = float((W[ii, 0] * L).sum()), float((suav[ii] * L).sum())
        res = {"via": v, "n_tramos": len(ii), "m2_A": round(mA), "m2_fusionado": round(mF)}
        for mod in ("independiente", "exp", "correlado"):
            sa = sigma_m2(L, np.full(len(ii), sigma[0]), mod, a.ell, s)
            sf = sigma_m2(L, Sf[ii], mod, a.ell, s)
            res[f"ic95_A_{mod}_m2"] = round(Z95 * sa)
            res[f"ic95_fus_{mod}_m2"] = round(Z95 * sf)
        filas_via.append(res)
    vf = EVAL / f"anchos_fusionados_por_via{suf}.csv"
    with vf.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, list(filas_via[0]))
        w.writeheader()
        w.writerows(filas_via)
    for mod in ("independiente", "exp", "correlado"):
        r = [x[f"ic95_fus_{mod}_m2"] / x[f"ic95_A_{mod}_m2"] for x in filas_via if x[f"ic95_A_{mod}_m2"] > 0]
        print(
            f"IC95 fusionado / IC95 solo-A ({mod}): mediana {np.median(r):.2f}, rango {min(r):.2f}-{max(r):.2f}, n_vías={len(r)}"
        )
    print("σ usadas (A,B,C) en unidades de A:", np.round(sigma, 2))
    # geojson por vía
    geoms = json.loads((cache.parent / "_geom.json").read_text())
    for v, ii in por_via.items() if MOTOR == "v4" else []:
        feats = [
            {
                "type": "Feature",
                "geometry": geoms[str(i)],
                "properties": {k: o for k, o in out[i].items() if k != "via"},
            }
            for i in ii
        ]
        (cache.parent / f"{v}.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8"
        )
    json.dump(
        {"n": len(ok), "sigma": sigma.tolist(), "saturacion": sat},
        (cache.parent / f"_resumen_{MOTOR}.json").open("w"),
    )


if __name__ == "__main__":
    main()
