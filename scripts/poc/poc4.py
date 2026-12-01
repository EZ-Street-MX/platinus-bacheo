import sys

import numpy as np
import pyarrow.parquet as pq
import shapely
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import LineString, Point
from shapely.ops import linemerge

sys.path.insert(0,'.')
from platinus import corridor

T=Transformer.from_crs(4326,32612,always_xy=True)
OAM='/tmp/claude-0/-home-user-platinus-bacheo/7d3d93a5-23e4-52ce-95dc-30bb6ed27fe9/scratchpad/oam_periferico_v51.json'
t=pq.read_table('data/poc/overture_buildings.parquet',columns=['geometry','height'])
print('edificios',t.num_rows)
geoms=shapely.from_wkb(t['geometry'].to_numpy(zero_copy_only=False))
res={}
def bld_utm(bounds_ll):
    x0,y0,x1,y1=bounds_ll
    sel=shapely.intersects(geoms,shapely.box(x0,y0,x1,y1))
    g=geoms[sel]
    g=shapely.transform(g,lambda a:np.column_stack(T.transform(a[:,0],a[:,1])))
    a=shapely.area(g); g=g[a>=25]   # descarta <25 m2 (cobertizos/ruido)
    return g
def centerline(c):
    fw=[];bw=[]
    for v in c.vias:
        if v.es_enlace or v.linea is None: continue
        s=c.sentidos[v.id]
        (fw if s=='A→B' else bw if s=='B→A' else fw).append(v.linea)
    return fw,bw
def estaciones(c,paso=10):
    fw,bw=centerline(c)
    A=linemerge(shapely.union_all(fw)) if fw else None
    B=shapely.union_all(bw) if bw else None
    base=A if A is not None else B
    lines=[base] if base.geom_type=='LineString' else list(base.geoms)
    out=[]
    km0=0
    for ln in sorted(lines,key=lambda l:-l.length):
        for d in np.arange(0,ln.length,paso):
            p=ln.interpolate(d); q=ln.interpolate(min(d+3,ln.length)); r=ln.interpolate(max(d-3,0))
            tx,ty=q.x-r.x,q.y-r.y; n=np.hypot(tx,ty)
            if n==0: continue
            tx,ty=tx/n,ty/n
            cx,cy=p.x,p.y; sep=np.nan
            if B is not None and A is not None:
                nb=shapely.shortest_line(p,B) 
                if nb.length<60:
                    e=shapely.get_point(nb,1); cx,cy=(p.x+e.x)/2,(p.y+e.y)/2; sep=nb.length
            out.append((cx,cy,-ty,tx,sep))
    return np.array(out)
def transectos(est,g,tree,maxd=80):
    L=np.full(len(est),np.nan);R=L.copy()
    for i,(cx,cy,nx,ny,_) in enumerate(est):
        for lado,arr in ((1,R),(-1,L)):
            ray=LineString([(cx,cy),(cx+lado*nx*maxd,cy+lado*ny*maxd)])
            idx=tree.query(ray,predicate='intersects')
            if len(idx):
                arr[i]=min(shapely.distance(Point(cx,cy),shapely.intersection(ray,g[idx]))) if False else min(Point(cx,cy).distance(g[j].intersection(ray)) for j in idx)
    return L,R
def cambios(x,w=15,umbral=5.0):
    n=len(x);pts=[]
    for i in range(w,n-w):
        a=np.nanmedian(x[i-w:i]);b=np.nanmedian(x[i:i+w])
        if abs(b-a)>=umbral: pts.append((i,float(b-a)))
    # agrupar
    out=[]
    for i,d in pts:
        if out and i-out[-1][0][-1]<=w: out[-1][0].append(i);out[-1][1].append(d)
        else: out.append(([i],[d]))
    return [(int(np.mean(a)),float(np.mean(b))) for a,b in out]
corrs={}
for nombre in ["Periférico Sur","Boulevard Solidaridad"]:
    c=corridor.identificar(nombre if 'Peri' in nombre else "Bulevar Solidaridad")
    est=estaciones(c)
    xs,ys=est[:,0],est[:,1]
    pad=300
    ll=T.transform(xs.min()-pad,ys.min()-pad,direction='INVERSE')+T.transform(xs.max()+pad,ys.max()+pad,direction='INVERSE')
    g=bld_utm(ll); tree=STRtree(g)
    L,R=transectos(est,g,tree)
    dd=L+R; amb=~np.isnan(L)&~np.isnan(R)
    corrs[nombre]=dict(est=est,L=L,R=R,dd=dd,c=c)
    print(nombre,'estaciones',len(est),'edificios_cerca',len(g),'ambos lados %.1f%%'%(100*amb.mean()),
          'un lado %.1f%%'%(100*((~np.isnan(L))^(~np.isnan(R))).mean()),'ninguno %.1f%%'%(100*(np.isnan(L)&np.isnan(R)).mean()),
          'DdV med %.1f p10 %.1f p90 %.1f'%tuple(np.nanpercentile(dd,[50,10,90])))
    np.save(f'poc4_{nombre[:4]}.npy',np.column_stack([est,L,R]))
import pickle; pickle.dump({k:{kk:vv for kk,vv in v.items() if kk!='c'} for k,v in corrs.items()},open('poc4.pkl','wb'))
