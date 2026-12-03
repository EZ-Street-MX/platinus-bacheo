"""Recortes PNG de casos de violación del límite MDS: ortofoto 2010 + alturas MDS + polígonos del motor.
Uso: python scripts/mds_casos.py "<vía>" <d_m> <izq|der> [motor=v6] -> docs/evaluacion/casos_mds/"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import rasterio  # noqa: E402
import shapely  # noqa: E402
from shapely.geometry import LineString  # noqa: E402

from platinus import config, corridor, fuente_mds, limite_mds  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mds_refutacion import poligono_motor  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
VENT_M = 45.0


def ortofoto(x, y):
    for j in sorted((config.DATA_DIR / "ortofotos").glob("*.json")):
        m = json.loads(j.read_text())
        if m.get("fuente") != "inegi":
            continue
        t = j.with_suffix(".tif")
        if not t.exists():
            continue
        ds = rasterio.open(t)
        b = ds.bounds
        if b.left + VENT_M < x < b.right - VENT_M and b.bottom + VENT_M < y < b.top - VENT_M:
            return ds
    return None


def main() -> None:
    nombre, d_m, lado = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    motor = sys.argv[4] if len(sys.argv) > 4 else "v6"
    sup = fuente_mds.Superficie.local()
    corr = corridor.identificar(nombre)
    huel = limite_mds.huellas_utm()
    elegido = None
    for via in corr.vias:
        ln = LineString(via.xy)
        for k in range(int(np.ceil(ln.length / 50.0))):
            dc = (k * 50.0 + min((k + 1) * 50.0, ln.length)) / 2
            if round(dc) == round(d_m) and sup.cubre(*ln.interpolate(dc).coords[0]):
                elegido = (ln, dc)
                break
        if elegido:
            break
    ln, dc = elegido
    pt = ln.interpolate(dc)
    x0, y0 = pt.x, pt.y
    ds = ortofoto(x0, y0)
    ven = rasterio.windows.from_bounds(x0 - VENT_M, y0 - VENT_M, x0 + VENT_M, y0 + VENT_M, ds.transform)
    r = ds.read(window=ven)
    rgb = np.moveaxis(r[:3], 0, -1)
    xs = np.linspace(x0 - VENT_M, x0 + VENT_M, 181)
    ys = np.linspace(y0 + VENT_M, y0 - VENT_M, 181)
    gx, gy = np.meshgrid(xs, ys)
    zs, zt = sup.mds_en(gx, gy), sup.mdt_en(gx, gy)
    h = np.where(np.isnan(zt), np.nan, zs - zt)
    fig, ax = plt.subplots(figsize=(7, 7), dpi=80)
    ext = (x0 - VENT_M, x0 + VENT_M, y0 - VENT_M, y0 + VENT_M)
    ax.imshow(rgb, extent=ext)
    ax.contourf(gx, gy, h, levels=[2.5, 100], colors=["red"], alpha=0.35)
    caja = shapely.box(*ext[::2], *ext[1::2])
    for g in huel[1] if huel else []:
        if g.intersects(caja):
            for q in getattr(g, "geoms", [g]):
                ax.plot(*q.exterior.xy, color="yellow", lw=1)
    ruta_j = config.DATA_DIR / "resultados" / motor / f"{corr_stem(nombre)}.json"
    v = json.loads(ruta_j.read_text())["vialidades"][0]
    pol = poligono_motor(v)
    for g in getattr(pol, "geoms", [pol]) if pol is not None else []:
        if g.intersects(caja):
            ax.plot(*g.exterior.xy, color="cyan", lw=1.5)
    ax.plot(*ln.xy, color="white", lw=1, ls="--")
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_title(f"{nombre} d={dc:.0f} m {lado} | {motor} cian; MDS>2.5 m rojo; huellas amarillo",
                 fontsize=8)
    ax.axis("off")
    out = RAIZ / "docs" / "evaluacion" / "casos_mds"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"{corr_stem(nombre)}_{int(dc)}.png"
    fig.savefig(f, bbox_inches="tight")
    print(f)


def corr_stem(nombre: str) -> str:
    from platinus import mapa

    return mapa._etiqueta(nombre)


if __name__ == "__main__":
    main()
