import json,glob,sqlite3,numpy as np,rasterio
from rasterio.windows import from_bounds
from rasterio.merge import merge
from pyproj import Transformer
D="/home/user/platinus-bacheo/data/"
TF=Transformer.from_crs(4326,32612,always_xy=True)
TILES=[(rasterio.open(f).bounds,f) for f in sorted(glob.glob(D+"ortofotos/*.tif"))]
def ortho(x0,y0,x1,y1):
    """RGB 2010 INEGI 1 m, bounds UTM. returns (3,H,W) uint8 o None"""
    srcs=[]
    for m,f in TILES:
        if m.left<x1 and m.right>x0 and m.bottom<y1 and m.top>y0: srcs.append(rasterio.open(f))
    if not srcs: return None
    H=int(y1-y0);W=int(x1-x0)
    out=np.zeros((3,H,W),np.uint8)
    for s in srcs:
        try: w=from_bounds(x0,y0,x1,y1,s.transform)
        except: continue
        a=s.read([1,2,3],window=w,out_shape=(3,H,W),boundless=True,fill_value=0,resampling=rasterio.enums.Resampling.bilinear)
        out=np.where(out==0,a,out)
    return out
def way(wid):
    c=sqlite3.connect(D+"indice_hermosillo.sqlite")
    g=json.loads(c.execute("select geom_json from ways where id=?",(wid,)).fetchone()[0])
    return np.array([TF.transform(p["lon"],p["lat"]) for p in g])
def s2(anio):
    x0,y1,W,H=map(float,open(D+"recientes/s2/grid.txt").read().split());W=int(W);H=int(H)
    fs=sorted(glob.glob(D+f"recientes/s2/*_{anio}*.npy"));st=[]
    for f in fs:
        a=np.load(f);bad=np.isin(a[4],[0,1,3,8,9,10,11]);b=a[:4].copy();b[:,bad]=np.nan;st.append(b)
    return np.nanmedian(np.stack(st),0),(x0,y1,10.0)
