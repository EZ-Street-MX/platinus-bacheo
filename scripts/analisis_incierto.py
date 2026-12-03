"""m² de incierto por (causa, detalle) en data/resultados/<motor>/*.json.
Uso: python scripts/analisis_incierto.py [motor] [N]"""
import collections
import glob
import json
import os
import sys

motor = sys.argv[1] if len(sys.argv) > 1 else "nuevo"
top = int(sys.argv[2]) if len(sys.argv) > 2 else 8
base = os.environ.get("PLATINUS_DATA_DIR", "data")
tot = collections.Counter()
vias = collections.defaultdict(collections.Counter)
for f in sorted(glob.glob(os.path.join(base, "resultados", motor, "*.json"))):
    slug = os.path.basename(f)[:-5]
    d = json.load(open(f))
    for v in d.get("vialidades", []):
        for ft in (v.get("geometrias_categorias", {}).get("incierto", {}) or {}).get("features", []):
            p = ft["properties"]
            k = (p.get("causa"), p.get("detalle"))
            a = float(p.get("area_m2") or 0)
            tot[k] += a
            vias[k][slug] += a
gt = sum(tot.values()) or 1
for k, a in tot.most_common(top):
    mx = vias[k].most_common(1)[0]
    print(f"{a:9.0f} m2 {100*a/gt:4.1f}%  {k[0]} | {k[1]}  vias={len(vias[k])} max={mx}")
print("total incierto m2:", round(gt))
