#!/bin/bash
# uso: m.sh endpoint 'json-parcial-python-dict-update'
python3 - "$@" <<'P'
import sys,json,subprocess
ep=sys.argv[1]; upd=json.loads(sys.argv[2]) if len(sys.argv)>2 else {}
b={"enti":"","muni":"","loca":"","tema":"","titg":"","esca":"","edic":"","form":"","prog":"","busc":"","tipoB":2,"adv":False,"rango":"","sens":"","uedo":"","reso":"","point":"","malla":"","poligono":"","buscAG":None,"orden":1,"desc":False,"pag":1,"tam":50}
b.update(upd)
r=subprocess.run(['curl','-sS','-m','60','-X','POST','https://www.inegi.org.mx/app/api/productos/interna_v2/mapas'+ep,'-H','Content-Type: application/json','-d',json.dumps(b)],capture_output=True,text=True).stdout
print(r)
P
