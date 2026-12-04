"""Baja metadatos Mapillary (2023+) cerca de estaciones cada 50 m del eje OSM. Token SOLO por env MLY.
Uso: python calle_fetch.py "<vialidad>" <slug>   (ejecutar desde la raíz del repo con data/)"""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, requests
from pyproj import Transformer
from platinus import corridor

U2L = Transformer.from_crs(32612, 4326, always_xy=True)
F = "id,width,height,computed_rotation,captured_at,camera_type,camera_parameters,computed_geometry,computed_compass_angle,computed_altitude,sequence,sfm_cluster,thumb_2048_url,is_pano"
INICIO = "2023-01-01T00:00:00Z"  # fecha mínima de captura (calle_lote --todos la baja a 2011)
H = {"Authorization": "OAuth " + os.environ["MLY"]}


def estaciones(nombre, paso=50.0):
    """Estaciones cada 50 m sobre cada calzada (way OSM con sentido A→B / B→A; los 'enlace' se omiten)."""
    c = corridor.identificar(nombre)
    out = []
    for v in c.vias:
        sen = c.sentidos.get(v.id)
        if v.linea is None or sen not in ("A→B", "B→A"):
            continue
        L = v.linea.length
        for d in np.arange(paso / 2, L, paso):
            p0, p1 = v.linea.interpolate(d), v.linea.interpolate(min(d + 3, L))
            q = v.linea.interpolate(max(d - 3, 0))
            dx, dy = p1.x - q.x, p1.y - q.y
            n = float(np.hypot(dx, dy)) or 1.0
            out.append((f"{v.id}:{int(d)}", float(p0.x), float(p0.y), dx / n, dy / n, sen))
    return out


def consulta(est, r=30.0):
    s, x, y, ux, uy, sen = est
    (a, b), (c, d) = U2L.transform(x - r, y - r), U2L.transform(x + r, y + r)
    p = {"bbox": f"{a:.6f},{b:.6f},{c:.6f},{d:.6f}", "fields": F, "limit": 100, "start_captured_at": INICIO}
    for _ in range(3):
        try:
            j = requests.get("https://graph.mapillary.com/images", params=p, headers=H, timeout=40).json()
            return {"s": s, "sen": sen, "x": x, "y": y, "ux": ux, "uy": uy, "imgs": j.get("data", []), "err": j.get("error")}
        except Exception as ex:  # noqa
            err = str(ex)[:80]
    return {"s": s, "sen": sen, "x": x, "y": y, "ux": ux, "uy": uy, "imgs": [], "err": err}


if __name__ == "__main__":
    est = estaciones(sys.argv[1])
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(consulta, est))
    os.makedirs("data/recientes/calle", exist_ok=True)
    json.dump(res, open(f"data/recientes/calle/meta_{sys.argv[2]}.json", "w"))
    n = [len(r["imgs"]) for r in res]
    print(sys.argv[2], "estaciones", len(res), "con foto", sum(1 for k in n if k), "saturadas", sum(1 for k in n if k >= 100), "errores", sum(1 for r in res if r["err"]))
