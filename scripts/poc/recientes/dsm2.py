import sys,sqlite3,json;sys.path.insert(0,'/home/user/platinus-bacheo/data/recientes')
from lib import *
import rasterio
from scipy.ndimage import map_coordinates
D="/home/user/platinus-bacheo/data/"
dsm=rasterio.open(D+"p2010/mds/conjunto_de_datos\\h12d41d3_ms.tif");Z=dsm.read(1).astype(float);Z[Z<-1e5]=np.nan
c=sqlite3.connect(D+"indice_hermosillo.sqlite");best=None
B=(504243,3211916,504843,3212444)
for wid,tj,gj in c.execute("select id,tags_json,geom_json from ways"):
    t=json.loads(tj)
    if t.get("highway") in("primary","secondary","trunk"):
        L=np.array([TF.transform(p["lon"],p["lat"]) for p in json.loads(gj)])
        m=(L[:,0]>B[0])&(L[:,0]<B[2])&(L[:,1]>B[1])&(L[:,1]<B[3])
        if m.sum()>=2: print(wid,t.get("name"),t.get("lanes"),L[m].min(0).round(),L[m].max(0).round()); best=L
for nm,L in [("avenida OAM",best)]:
    d=np.r_[0,np.cumsum(np.hypot(*np.diff(L,axis=0).T))];s=np.arange(0,d[-1],3.)
    p=np.column_stack([np.interp(s,d,L[:,0]),np.interp(s,d,L[:,1])]);ok=(p[:,0]>B[0]-100)&(p[:,0]<B[2]+100)
    p=p[ok];tg=np.gradient(p,axis=0);tg/=np.hypot(*tg.T)[:,None];n=np.column_stack([-tg[:,1],tg[:,0]])
    offs=np.arange(-30,30.1,1.5)
    X=p[:,0:1]+n[:,0:1]*offs;Y=p[:,1:2]+n[:,1:2]*offs
    P=map_coordinates(np.nan_to_num(Z),[(dsm.bounds.top-Y)/1.5-.5,(X-dsm.bounds.left)/1.5-.5],order=1)
    P=P-np.median(P,1,keepdims=True);med=np.median(P,0);iq=np.percentile(P,75,0)-np.percentile(P,25,0)
    print(len(p),"perfil mediano rel (m) offsets -30..30 cada 6 m:",med[::4].round(2));print("IQR:",iq[::4].round(2))
