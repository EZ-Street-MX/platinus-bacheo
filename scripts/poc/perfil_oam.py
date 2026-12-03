"""PoC métodos 3+6: ancho por perfil transversal (borde subpíxel por gradiente) + mediana móvil, ventana OAM.

Transectos cada 2 m perpendiculares a TODOS los ejes OSM de la ventana (±18 m, paso 0.25 m, bilineal).
- ref: primer cruce de 0.5 desde el eje (subpíxel lineal) en la fracción OAM a 1 m (scripts.poc.subpixel_oam).
- clásico: igual sobre la máscara binaria del clásico 1 m.
- gradiente: máximo |∂I/∂s| por lado (|s| ≥ 2 m) sobre gris INEGI suavizado σ=0.8 px, refinado con parábola.
Luego mediana móvil de 11 transectos (22 m) por eje. Solo transectos con eje sobre asfalto en la referencia.
OAM NO es independiente del clásico (mismo segmentador, 2020 vs 2010) y n = 1 ventana: consistencia, no verdad.
Uso: PLATINUS_DATA_DIR=... PLATINUS_INDICE_OSM=... python -m scripts.poc.perfil_oam
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi
from shapely.geometry import box

from scripts import banco_comun as bc
from scripts.poc.subpixel_oam import ref_fraccion

OFF = np.arange(-18, 18.01, 0.25)
C0 = len(OFF) // 2
PASO_M, MEDIANA_N, BORDE_MIN_M = 2.0, 11, 2.0


def cruce(p, thr=0.5):
    """Distancias (m) al primer cruce bajo thr a cada lado del centro; None si el centro no supera thr o no cruza."""
    if p[C0] < thr:
        return None
    res = []
    for idx in (range(C0, len(p)), range(C0, -1, -1)):
        prev, found = None, None
        for i in idx:
            if p[i] < thr:
                t = (p[prev] - thr) / (p[prev] - p[i])
                found = abs(OFF[prev] + (OFF[i] - OFF[prev]) * t)
                break
            prev = i
        if found is None:
            return None
        res.append(found)
    return res


def bordes_gradiente(p, paso=0.25, frac_primero=None):
    """Borde por lado = máximo |gradiente| (|s| ≥ BORDE_MIN_M), o el primer máximo local ≥ frac_primero·máx
    contando desde el eje; refinamiento parabólico subpíxel."""
    g = np.abs(np.gradient(p, paso))
    out = []
    for sgn in (1, -1):
        gi = g * ((np.sign(OFF) == sgn) & (np.abs(OFF) >= BORDE_MIN_M))
        i = int(np.argmax(gi))
        if frac_primero is not None:
            orden = range(C0, len(p) - 1) if sgn > 0 else range(C0, 0, -1)
            thr = frac_primero * gi[i]
            i = next((k for k in orden if gi[k] >= thr and gi[k] >= gi[k - 1] and gi[k] >= gi[k + 1]), i)
        d = 0.0
        if 0 < i < len(p) - 1:
            a, b, c = gi[i - 1], gi[i], gi[i + 1]
            den = a - 2 * b + c
            d = 0.5 * (a - c) / den if den != 0 else 0.0
        out.append(abs(OFF[i] + d * paso))
    return out


def mediana_movil(x, ids, k=MEDIANA_N):
    out = x.copy()
    for u in np.unique(ids):
        m = ids == u
        out[m] = ndi.median_filter(x[m], size=k, mode="nearest")
    return out


def main() -> int:
    v = next(w for w in bc.cargar_particion() if w.grupo == "oam")
    rgb, prior, _, _ = bc.leer_ventana(v)
    asf = (bc.metodo_clasico()(rgb, prior) == bc._ASF).astype(np.float32)
    fref, _ = ref_fraccion(v)
    gris = ndi.gaussian_filter(rgb.astype(np.float32).mean(-1), 0.8)
    lado = v.lado_m
    caja = box(v.x0 + 20, v.y0 + 20, v.x0 + lado - 20, v.y0 + lado - 20)

    def muestra(img, xs, ys):
        return ndi.map_coordinates(
            img, [(v.y0 + lado - ys) - 0.5, (xs - v.x0) - 0.5], order=1, mode="nearest"
        )

    filas, ids = [], []
    for k, ln in enumerate(bc._lineas(v.caja, None)):
        g = ln.intersection(caja)
        for j, parte in enumerate(getattr(g, "geoms", [g])):
            if parte.is_empty or parte.length < 40:
                continue
            for d in np.arange(10, parte.length - 10, PASO_M):
                p0, p1, pc = parte.interpolate(d - 1), parte.interpolate(d + 1), parte.interpolate(d)
                tx, ty = p1.x - p0.x, p1.y - p0.y
                n = np.hypot(tx, ty)
                xs, ys = pc.x - OFF * ty / n, pc.y + OFF * tx / n
                r = cruce(muestra(fref, xs, ys))
                if r is None:
                    continue
                c = cruce(muestra(asf, xs, ys))
                pg = muestra(gris, xs, ys)
                filas.append(
                    (
                        sum(r),
                        sum(c) if c else np.nan,
                        sum(bordes_gradiente(pg)),
                        sum(bordes_gradiente(pg, frac_primero=0.5)),
                    )
                )
                ids.append(k * 1000 + j)
    r_ = np.array(filas)
    ids = np.array(ids)
    ref = r_[:, 0]
    print(f"ventana {v.id}: {len(r_)} transectos ({PASO_M} m); ancho ref mediano {np.median(ref):.1f} m")
    for nom, col in (("clásico", 1), ("grad máx", 2), ("grad 1º", 3)):
        w = r_[:, col]
        ok = np.isfinite(w)
        e = (w - ref)[ok]
        ws = mediana_movil(np.where(ok, w, np.nanmedian(w)), ids)
        es = ws - ref
        print(
            f"  {nom:9s} n={ok.sum()}: Σancho {100 * (w[ok].sum() - ref[ok].sum()) / ref[ok].sum():+.1f} %, "
            f"MAE {np.abs(e).mean():.2f} m, mediana {np.median(e):+.2f} m | mediana móvil: "
            f"Σ {100 * (ws.sum() - ref.sum()) / ref.sum():+.1f} %, MAE {np.abs(es).mean():.2f} m"
        )
    print(
        "  NOTA: referencia OAM no independiente del clásico, otra fecha, n=1. Σancho·2 m ≈ área por transectos."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
