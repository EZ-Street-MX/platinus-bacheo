import sys;sys.path.insert(0,'.')
import warnings;warnings.filterwarnings("ignore")
from lib import *
from scipy.optimize import nnls
from scipy.ndimage import map_coordinates
import rasterio
med=np.load("med.npy")
d=json.load(open("../oam_periferico_v51.json"))
g=stransform(T.transform,shape(d["geometria_asfalto"]))
from shapely import prepared
gp=prepared.prep(g)
def unmix(E_,mask):
    A=np.vstack([E_.T,10.*np.ones(E_.shape[0])])
    F=np.zeros((E_.shape[0],H,W),"float32")
    ii=np.argwhere(mask)
    for r,c in ii:
        b=np.append(med[:,r,c],10.)
        F[:,r,c]=nnls(A,b)[0]
    return F
def stations(line,step=20,half=40,n=81):
    out=[]
    for s in np.arange(step/2,line.length,step):
        p=line.interpolate(s);q=line.interpolate(min(s+2,line.length));o=line.interpolate(max(s-2,0))
        t=np.array([q.x-o.x,q.y-o.y]);t/=np.linalg.norm(t);nrm=np.array([-t[1],t[0]])
        off=np.linspace(-half,half,n)
        out.append((s,p.x+off*nrm[0],p.y+off*nrm[1],off))
    return out
def frac_width(F,xs,ys,off):
    c=(xs-X0)/10.-.5;r=(Y1-ys)/10.-.5
    f=map_coordinates(F,[r,c],order=1,mode="nearest")
    return f.sum()*(off[1]-off[0]),f
def truth_width(xs,ys,off):
    from shapely.geometry import Point
    return sum(gp.contains(Point(x,y)) for x,y in zip(xs,ys))*(off[1]-off[0])
# footprint OAM
with rasterio.open("../../../../../../../home/user/platinus-bacheo/data/oam/akiwik.tif" if False else "/home/user/platinus-bacheo/data/oam/akiwik.tif") as src:
    T2=Transformer.from_crs(32612,3857,always_xy=True)
    def inside(xs,ys):
        X,Y=T2.transform(xs,ys)
        for x,y in ((X[0],Y[0]),(X[-1],Y[-1]),(X[40],Y[40])):
            if not(src.bounds.left<x<src.bounds.right and src.bounds.bottom<y<src.bounds.top): return False
        return True
per=[w for w in ways("%eriferico Sur%") if w["id"] in (322142221,322142225)]
from shapely.ops import linemerge
line=linemerge([w["line"] for w in sorted(per,key=lambda w:w["line"].coords[0][0])])
print("eje",line.length)
mask=np.zeros((H,W),bool)
def corridor(l,rad=60):
    from shapely.geometry import box
    b=l.buffer(rad);minx,miny,maxx,maxy=b.bounds
    c0,r0=px(minx,maxy);c1,r1=px(maxx,miny)
    m=np.zeros((H,W),bool);m[max(int(r0),0):int(r1)+2,max(int(c0),0):int(c1)+2]=True;return m
sol=[w for w in ways("%olidaridad%") if w["hw"]=="primary"]
mask|=corridor(line)
for w in sol: mask|=corridor(w["line"],60)
print("px a desmezclar",mask.sum())
import pickle
out={}
for name,f in (("A","endm_A.npy"),("B","endm_B.npy")):
    F=unmix(np.load(f),mask);np.save(f"F_{name}.npy",F[0]);np.save(f"Fall_{name}.npy",F)
print("listo")
