import json
import sys

import numpy as np

sys.path.insert(0,'wt-poc4'); exec(open('poc4.py').read().split("corrs={}")[0].split("t=pq.read_table")[0])
from shapely.geometry import shape

exec("def cambios"+open('poc4.py').read().split("def cambios")[1].split("corrs={}")[0])
d=json.load(open(OAM))
ed=[(f['properties'],shape(f['geometry'])) for f in d['bordes_calzada']['features']]
ed=[(p,shapely.transform(g,lambda a:np.column_stack(T.transform(a[:,0],a[:,1])))) for p,g in ed]
for nombre,f in (("Periférico Sur","Peri"),("Solidaridad","Boul")):
    a=np.load(f'poc4_{f}.npy'); est=a[:,:5]; L=a[:,5]; R=a[:,6]; dd=L+R
    km=np.arange(len(a))*0.01
    print('==',nombre,'n',len(a))
    both=~np.isnan(dd)
    # por tramo de 2 km (o completo)
    paso=200 if len(a)>500 else len(a)
    for i in range(0,len(a),paso):
        s=slice(i,i+paso); x=dd[s]
        print(' tramo km %.1f-%.1f: n=%d ambos=%.0f%% DdV med=%.1f (p25 %.1f p75 %.1f)'%(i*.01,min(i+paso,len(a))*.01,len(x),100*np.mean(~np.isnan(x)),np.nanmedian(x),*np.nanpercentile(x,[25,75])))
    # suavizado: mediana movil 5 ; cambios
    ch=cambios(np.where(both,dd,np.nan))
    print(' cambios persistentes (>=5 m, 150 m vs 150 m):',len(ch),'=> %.2f por km'%(len(ch)/(len(a)*.01)))
    if nombre=="Periférico Sur":
        cal=np.full(len(a),np.nan); ncal=np.zeros(len(a))
        for i,(cx,cy,nx,ny,_) in enumerate(est):
            ray=LineString([(cx-nx*60,cy-ny*60),(cx+nx*60,cy+ny*60)])
            ts=[]
            for p,g in ed:
                if p['via_id'] in (28714830,322142226,914015693): continue  # enlaces
                x=ray.intersection(g)
                if x.is_empty: continue
                for q in ([x] if x.geom_type=='Point' else list(getattr(x,'geoms',[]))):
                    if q.geom_type=='Point': ts.append((q.x-cx)*nx+(q.y-cy)*ny)
            if len(ts)>=2: cal[i]=max(ts)-min(ts); ncal[i]=len(ts)
        ok=~np.isnan(cal)
        print(' OAM estaciones con calzada medida:',ok.sum(),'de',len(a))
        sel=ok&both
        print(' n comparables',sel.sum(),'calzada med %.1f DdV med %.1f'%(np.median(cal[sel]),np.median(dd[sel])))
        r=cal[sel]/dd[sel]; print(' calzada/DdV med %.2f p10 %.2f p90 %.2f'%(np.median(r),*np.percentile(r,[10,90])))
        print(' DdV-calzada med %.1f m, desv %.1f'%(np.median(dd[sel]-cal[sel]),np.std(dd[sel]-cal[sel])))
        print(' corr niveles %.2f'%np.corrcoef(cal[sel],dd[sel])[0,1])
        # cambios: diferencias a 100m
        k=10; idx=np.where(sel)[0]; idx=idx[idx+k<len(a)]; idx=[i for i in idx if sel[i+k]]
        dc=np.array([cal[i+k]-cal[i] for i in idx]); dv=np.array([dd[i+k]-dd[i] for i in idx])
        print(' corr cambios (100 m) %.2f n=%d'%(np.corrcoef(dc,dv)[0,1],len(idx)))
        print(' calzada rango %.1f-%.1f ; DdV rango %.1f-%.1f'%(np.nanmin(cal[sel]),np.nanmax(cal[sel]),dd[sel].min(),dd[sel].max()))
        print(' cambios calzada >=4m:',len(cambios(cal,w=8,umbral=4.0)), 'cambios DdV>=5:',len(cambios(np.where(both,dd,np.nan),w=8,umbral=5.0)))
        print(' ancho por via (OAM json):',[(x['via_id'],round(x['mediana_m'],1)) for x in d['ancho_calzada_m']])
        np.save('cal.npy',cal)
