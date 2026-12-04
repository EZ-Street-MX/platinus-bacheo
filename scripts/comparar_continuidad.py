"""Compara v8 vs un motor con continuidad: m² medido/inferido/incierto por vía y total (suma por vía).
Uso: python scripts/comparar_continuidad.py v10x"""

import glob
import json
import os
import sys

motor = sys.argv[1] if len(sys.argv) > 1 else "v10x"
base = os.environ.get("PLATINUS_DATA_DIR", "data") + "/resultados/"
tot = {"inc8": 0, "inc10": 0, "inf8": 0, "inf10": 0, "med8": 0, "med10": 0}
for f in sorted(glob.glob(base + motor + "/*.json")):
    slug = os.path.basename(f)[:-5]
    try:
        a = json.load(open(base + "v8/" + slug + ".json"))["vialidades"][0]["m2_por_categoria"]
        b = json.load(open(f))["vialidades"][0]
    except OSError:
        continue
    c = b["m2_por_categoria"]
    d_inc, d_inf = a["incierto"] - c["incierto"], c["inferido"] - a["inferido"]
    print(
        f"{slug:34s} incierto {a['incierto']:8.0f}->{c['incierto']:8.0f} ({-d_inc:+7.0f})"
        f"  inferido {d_inf:+7.0f}  medido {c['medido'] - a['medido']:+6.0f}"
    )
    for k, kk in (("inc", "incierto"), ("inf", "inferido"), ("med", "medido")):
        tot[k + "8"] += a[kk]
        tot[k + "10"] += c[kk]
print({k: round(v) for k, v in tot.items()})
