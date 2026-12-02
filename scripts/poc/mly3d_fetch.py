"""Descarga metadatos Mapillary (2023+) a lo largo de una vía. Token SOLO de env MLY. Uso: mly3d_fetch.py <slug> <out.json>"""
import json, os, sys, time, math, urllib.request
import numpy as np
from shapely.geometry import shape, Point
from shapely.ops import unary_union
import pyproj
TOK = os.environ["MLY"]
F = "id,captured_at,computed_geometry,computed_rotation,computed_altitude,computed_compass_angle,sequence,camera_type,sfm_cluster,thumb_2048_url,height,width"
def get(url):
    for i in range(3):
        try:
            r = urllib.request.Request(url, headers={"Authorization": "OAuth " + TOK})
            return json.load(urllib.request.urlopen(r, timeout=60))
        except Exception as e:
            err = e; time.sleep(2)
    print("fallo", str(err)[:80]); return {"data": []}
def main(slug, out, desde="2023-01-01T00:00:00Z", buf=40):
    v = json.load(open(f"data/resultados/mapillary/{slug}_inegi.json"))["vialidades"][0]
    g = unary_union([shape(s["geometry"]) for s in v["segmentos"]])
    x0, y0, x1, y1 = g.bounds
    d = 0.004; res = {}
    for xa in np.arange(x0 - .001, x1 + .001, d):
        for ya in np.arange(y0 - .001, y1 + .001, d):
            u = f"https://graph.mapillary.com/images?bbox={xa:.5f},{ya:.5f},{xa+d:.5f},{ya+d:.5f}&fields={F}&limit=2000&start_captured_at={desde}"
            for im in get(u).get("data", []): res[im["id"]] = im
    # filtrar a <=buf m del corredor
    t = pyproj.Transformer.from_crs(4326, 32612, always_xy=True)
    from shapely.ops import transform
    gm = transform(t.transform, g).buffer(buf)
    keep = [im for im in res.values() if "computed_geometry" in im and gm.contains(Point(*t.transform(*im["computed_geometry"]["coordinates"])))]
    json.dump(keep, open(out, "w"))
    print(slug, "total", len(res), "cerca", len(keep), "con sfm_cluster", sum(1 for i in keep if "sfm_cluster" in i))
if __name__ == "__main__": main(sys.argv[1], sys.argv[2])
