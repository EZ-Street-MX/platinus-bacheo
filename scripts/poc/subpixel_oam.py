"""PoC: área subpíxel por desmezcla lineal en píxeles de borde (efecto de área parcial) en la ventana OAM.

Referencia: fracción continua de asfalto a 1 m del segmentador clásico sobre OAM 6.5 cm (2020, remuestreado a
0.325 m). NO es independiente del método clásico y difiere 10 años de INEGI 2010: mide consistencia, no verdad (n=1).
Además descompone el exceso de superficie del clásico en "borde" (FP a ≤ 2 m del borde de la referencia) y "manchas".

f_px = clip(((x − b)·(a − b)) / |a − b|², 0, 1) con x = RGB del píxel de borde, a = mediana local RGB del asfalto
interior (erosionado 2 px), b = media local del no-asfalto exterior (2-6 px del borde), ventana 15 px.
Uso: PLATINUS_DATA_DIR=<repo>/data PLATINUS_INDICE_OSM=<repo>/data/indice_hermosillo.sqlite \
     python -m scripts.poc.subpixel_oam
"""

from __future__ import annotations

import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject
from scipy import ndimage as ndi

from scripts import banco_comun as bc

LOCAL_PX = 15


def ref_fraccion(v, gsd=0.325):
    """Fracción continua (0-1) de asfalto OAM a 1 m y máscara válida (corredor ∩ datos)."""
    from platinus.segmentacion import SegmentadorClasico

    tif = sorted((bc._data() / "oam_cmp" / "ortofotos").glob("*.tif"))[0]
    n = round(v.lado_m / gsd)
    tr = from_origin(v.x0, v.y0 + v.lado_m, gsd, gsd)
    rgb = np.zeros((3, n, n), np.uint8)
    with rasterio.open(tif) as r:
        for b in range(3):
            reproject(
                rasterio.band(r, b + 1),
                rgb[b],
                dst_transform=tr,
                dst_crs="EPSG:32612",
                resampling=Resampling.average,
            )
    rgb = np.moveaxis(rgb, 0, -1)
    lin = bc._lineas(v.caja, None)
    prior = rasterize([ln.buffer(bc.PRIOR_M) for ln in lin], out_shape=(n, n), transform=tr).astype(bool)
    s = SegmentadorClasico()
    s.gsd_m = gsd
    c = s.clasificar(rgb, prior)[0]
    z = lambda m: ndi.zoom(m.astype(np.float32), v.lado_m / n, order=1)[: v.lado_m, : v.lado_m]  # noqa: E731
    return np.clip(z(c == bc._ASF), 0, 1), z(~(rgb == 0).all(-1)) >= 0.99


def _mediana_local(rgb, m, k=LOCAL_PX):
    """Media local por banda de los píxeles de m; NaN donde no hay."""
    w = ndi.uniform_filter(m.astype(np.float32), k)
    out = np.stack([ndi.uniform_filter(rgb[..., i] * m, k) for i in range(3)], -1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return out / w[..., None]


def fraccion_subpixel(rgb, asf):
    """Área fraccional: 1 en interior, desmezcla en la franja de borde (±1 px), 0 fuera."""
    x = rgb.astype(np.float32)
    dent, fuera = ndi.distance_transform_edt(asf), ndi.distance_transform_edt(~asf)
    a = _mediana_local(x, dent > 2)
    b = _mediana_local(x, (fuera > 2) & (fuera <= 6))
    banda = (dent <= 1.5) & asf | (fuera <= 1.5) & ~asf
    d = a - b
    with np.errstate(invalid="ignore", divide="ignore"):
        f = ((x - b) * d).sum(-1) / (d * d).sum(-1)
    ok = banda & np.isfinite(f) & ((d * d).sum(-1) > 100)  # contraste ≥ ~10 niveles
    out = asf.astype(np.float32)
    out[ok] = np.clip(f[ok], 0, 1)
    return out, ok


def main() -> int:
    v = next(w for w in bc.cargar_particion() if w.grupo == "oam")
    rgb, prior, cor, _ = bc.leer_ventana(v)
    asf = bc.metodo_clasico()(rgb, prior) == bc._ASF
    fref, ok = ref_fraccion(v)
    val = ok & cor
    a_ref = fref[val].sum()
    sub, banda = fraccion_subpixel(rgb, asf)
    ref_b = fref >= 0.5
    perim = (ref_b & ~ndi.binary_erosion(ref_b))[val].sum()
    fp = asf & ~ref_b & val
    cerca = ndi.distance_transform_edt(~ref_b) <= 2
    print(
        f"ventana {v.id}: corredor válido {val.sum()} m²; ref (fracción OAM) {a_ref:.0f} m²; borde ref {perim} m"
    )
    for nom, a in (("clásico binario", asf[val].sum()), ("subpíxel desmezcla", sub[val].sum())):
        print(f"  {nom:20s}: {a:8.0f} m²  error {100 * (a - a_ref) / a_ref:+6.1f} %")
    print(
        f"  px de borde desmezclados: {int((banda & val).sum())}; FP binario {fp.sum()} m²: "
        f"a ≤2 m del borde ref {int((fp & cerca).sum())} m², manchas {int((fp & ~cerca).sum())} m²"
    )
    print(f"  desplazamiento firmado equivalente (exceso/borde): {(asf[val].sum() - a_ref) / perim:+.2f} m")
    print("  NOTA: OAM no es independiente (mismo segmentador, 2020 vs 2010); n=1; no es error real.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
