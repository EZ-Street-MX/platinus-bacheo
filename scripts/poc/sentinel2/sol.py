from ev2 import *
R=run(np.load("F_A.npy"),line);print("std verdad",R[:,1].std().round(2),"rango",R[:,1].min(),R[:,1].max(),"std S2 bgmean",R[:,4].std().round(2))
F=np.load("F_A.npy")
import collections
agg=collections.defaultdict(list)
print("id lanes oneway long_m n  ancho_medio(bgmedia) integral")
for w in sorted(ways("%olidaridad%"),key=lambda w:-w["line"].length):
    if w["hw"]!="primary" or w["line"].length<300: continue
    r=run(F,w["line"],truth=False)
    r=r[(r[:,0]>40)&(r[:,0]<w["line"].length-40)]
    # excluir estaciones cerca de otras vias Solidaridad (cruces/ramales) no: se reporta crudo
    print(w["id"],w["lanes"],round(w["line"].length),len(r),r[:,4].mean().round(1),r[:,2].mean().round(1),"p10/p90",np.percentile(r[:,4],[10,90]).round(1))
    agg[w["lanes"]].append(r[:,4])
for k,v in agg.items():
    v=np.concatenate(v);print("carriles",k,"n est",len(v),"mediana ancho",np.median(v).round(1),"media",v.mean().round(1))
# por tramo continuo: lanes vs ancho a lo largo de way 5 carriles larga
