import json,subprocess,itertools
seen={}
lons=[-111.10,-111.05,-111.0,-110.95,-110.90,-110.85]
lats=[28.95,29.0,29.05,29.1,29.15]
for lo,la in itertools.product(lons,lats):
    b={"enti":"","muni":"","loca":"","tema":"","titg":"","esca":"","edic":"","form":"","prog":"","busc":"","tipoB":2,"adv":False,"rango":"","sens":"","uedo":"","reso":"","point":f"{lo}|{la}","malla":"","poligono":"","buscAG":None,"orden":1,"desc":False,"pag":1,"tam":50}
    r=subprocess.run(['curl','-sS','-m','60','-X','POST','https://www.inegi.org.mx/app/api/productos/interna_v2/mapas/lista/resultados','-H','Content-Type: application/json','-d',json.dumps(b)],capture_output=True,text=True).stdout
    try: d=json.loads(r)
    except: print('err',lo,la,r[:100]);continue
    if not d.get('success'): print(lo,la,'-');continue
    for pg in [0]:
      for m in d['list']['mapas']:
        if 'rtofoto' in m['titulo']:
            seen[m['key']]=m
            print(lo,la,m['key'],m['titulo'][:80])
json.dump(seen,open('orto_grid.json','w'),ensure_ascii=False)
print(len(seen))
