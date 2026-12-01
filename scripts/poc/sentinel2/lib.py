import numpy as np,glob,json,sqlite3
from pyproj import Transformer
from shapely.geometry import shape,LineString
from shapely.ops import transform as stransform
X0,Y1,W,H=[float(v) for v in open("s2/grid.txt").read().split()]
W=int(W);H=int(H)
T=Transformer.from_crs(4326,32612,always_xy=True)
def composite():
    st=[np.load(f) for f in sorted(glob.glob("s2/*.npy"))]
    cube=np.stack([s[:6]/10000. for s in st]);scl=np.stack([s[6] for s in st])
    bad=~np.isin(scl,[4,5,6,7])
    cube=np.where(bad[:,None,:,:],np.nan,cube)
    return np.nanmedian(cube,axis=0),cube
def ways(pat,exact=None):
    c=sqlite3.connect("/home/user/platinus-bacheo/data/indice_hermosillo.sqlite")
    r=[]
    for i,n,t,g in c.execute("select id,name,tags_json,geom_json from ways where name like ?",(pat,)):
        t=json.loads(t);g=json.loads(g);co=g['coordinates'] if isinstance(g,dict) else g
        xy=[T.transform(p['lon'],p['lat']) if isinstance(p,dict) else T.transform(*p) for p in co]
        r.append(dict(id=i,name=n,hw=t.get('highway'),lanes=t.get('lanes'),line=LineString(xy)))
    return r
def px(x,y): return (x-X0)/10.,(Y1-y)/10.
