"""PoC: en la escena OAM 2020 (Periferico Sur, ~0.3 km2) compara asfalto OAM (motor) vs asfalto INEGI 2010 vs DdV de manzanas MGN 2020.
Uso: python -I scripts/poc/cmp_oam_ddv.py <oam_geojson> <cache_2010> <hmo_26m.gpkg> <hmo_26e.gpkg> <oam_json_huella>"""
import glob, json, sys
import geopandas as gpd
from shapely import from_wkb
from shapely.geometry import box, shape
from shapely.ops import unary_union

oam_f, cache, mz, ej, hj = sys.argv[1:6]
h = json.load(open(hj))["huella_wgs84"]
H = gpd.GeoSeries([box(*h)], crs=4326).to_crs(32612)[0]
d = json.load(open(oam_f))
oam = gpd.GeoSeries([unary_union([shape(d["medido"]), shape(d["inferido"])])], crs=4326).to_crs(32612)[0]
a10 = unary_union([from_wkb(bytes.fromhex(json.load(open(f))["_poligonos_utm"]["1"]))
                   for f in glob.glob(f"{cache}/*.json")
                   if json.load(open(f)).get("nombre_osm") == "Periferico Sur" and "_poligonos_utm" in json.load(open(f))])
e = gpd.read_file(ej); e = e[e.NOMVIAL == "Periférico Sur"]
z = unary_union(e.geometry).buffer(40).intersection(H)       # corredor +-40 m dentro de la escena
m = gpd.read_file(mz); m = unary_union(m[m.intersects(H)].geometry)
ddv = z.difference(m)                                          # corredor sin manzanas = DdV
print("corredor_m2", round(z.area), "ddv_m2(corredor sin manzanas)", round(ddv.area))
print("asfalto_OAM_2020_m2", round(oam.intersection(z).area), "asfalto_INEGI2010_m2", round(a10.intersection(z).area))
print("IoU OAM-INEGI2010", round(oam.intersection(a10).intersection(z).area / oam.union(a10).intersection(z).area, 3))
print("OAM dentro de DdV %", round(100 * oam.intersection(z).intersection(ddv).area / oam.intersection(z).area, 1))
