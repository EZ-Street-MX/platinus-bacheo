"""PNG de verificación: ortofoto INEGI 1 m, v8 incierto (rojo) y lo que v10x pasa a inferido (cian).

Uso: python scripts/overlay_continuidad.py <slug> <lon> <lat> <semilado_m> <salida.png> [motor_nuevo=v10x]"""

import glob
import json
import sys

import matplotlib
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.windows import from_bounds
from shapely.geometry import shape
from shapely.ops import transform, unary_union

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

slug, lon, lat, semi, salida = sys.argv[1], *map(float, sys.argv[2:4]), float(sys.argv[4]), sys.argv[5]
nuevo = sys.argv[6] if len(sys.argv) > 6 else "v10x"
tr = Transformer.from_crs(4326, 32612, always_xy=True).transform
x0, y0 = tr(lon, lat)
caja = (x0 - semi, y0 - semi, x0 + semi, y0 + semi)


def geoms(motor, cat):
    v = json.load(open(f"data/resultados/{motor}/{slug}.json"))["vialidades"][0]["geometrias_categorias"][cat]
    if not v:
        return None
    if "features" in v:
        return unary_union([transform(tr, shape(f["geometry"])) for f in v["features"]])
    return transform(tr, shape(v))


nuevo_inf = geoms(nuevo, "inferido").difference(geoms("v8", "inferido").buffer(0.05))
inc8 = geoms("v8", "incierto")
img = None
for f in glob.glob("data/ortofotos/*.tif"):
    with rasterio.open(f) as r:
        b = r.bounds
        if b.left <= caja[0] and b.right >= caja[2] and b.bottom <= caja[1] and b.top >= caja[3]:
            img = r.read(window=from_bounds(*caja, r.transform)).transpose(1, 2, 0)
            break
fig, ax = plt.subplots(figsize=(5, 5), dpi=80)
if img is not None:
    ax.imshow(np.clip(img, 0, 255).astype("uint8"), extent=(caja[0], caja[2], caja[1], caja[3]))
for g, c, lw in ((inc8, "red", 0.8), (nuevo_inf, "cyan", 1.2)):
    for p in getattr(g, "geoms", [g]):
        if p.geom_type == "Polygon" and not p.is_empty:
            ax.plot(*p.exterior.xy, color=c, lw=lw)
ax.set_xlim(caja[0], caja[2])
ax.set_ylim(caja[1], caja[3])
ax.set_title(f"{slug}: rojo=incierto v8, cian=nuevo inferido ({nuevo}); INEGI 2010", fontsize=6)
ax.axis("off")
plt.savefig(salida, bbox_inches="tight")
print("ortofoto" if img is not None else "SIN ortofoto", round(nuevo_inf.area), "m2 nuevos (vía)")
