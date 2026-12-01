import sys;sys.path.insert(0,'.')
import warnings;warnings.filterwarnings("ignore")
from lib import *
from scipy.optimize import nnls
from shapely import vectorized
med=np.load("med.npy")   # B02,B03,B04,B08,B11,B12
ndvi=(med[3]-med[2])/(med[3]+med[2]+1e-9)
d=json.load(open("../oam_periferico_v51.json"))
g=stransform(T.transform,shape(d["geometria_asfalto"]))
# pixel centres
cc,rr=np.meshgrid(np.arange(W),np.arange(H))
xs=X0+(cc+.5)*10; ys=Y1-(rr+.5)*10
# cobertura OAM sub-pixel (4x4 muestreo) solo en bbox para pixeles puros
minx,miny,maxx,maxy=g.bounds
sel=(xs>minx-20)&(xs<maxx+20)&(ys>miny-20)&(ys<maxy+20)
cov=np.zeros((H,W),"float32")
for dx in (-3.75,-1.25,1.25,3.75):
    for dy in (-3.75,-1.25,1.25,3.75):
        m=vectorized.contains(g,xs[sel]+dx,ys[sel]+dy)
        cov[sel]+=m/16.
pure=cov>=0.95
print("pixeles asfalto puros (OAM):",pure.sum())
def kmeans(X,k,it=30,seed=0):
    r=np.random.default_rng(seed);C=X[r.choice(len(X),k,replace=False)]
    for _ in range(it):
        lab=((X[:,None]-C[None])**2).sum(2).argmin(1)
        C=np.array([X[lab==i].mean(0) if (lab==i).any() else C[i] for i in range(k)])
    return C,lab
B=med.reshape(6,-1).T
nd=ndvi.ravel()
veg=np.median(B[nd>0.35],axis=0) if (nd>0.35).sum()>20 else None
print("n veg",(nd>0.35).sum(), "ndvi max",nd.max())
nonveg=(nd<0.15)
r=np.random.default_rng(1);idx=r.choice(np.where(nonveg)[0],40000,replace=False)
C,lab=kmeans(B[idx],7)
bri=C.mean(1);order=np.argsort(bri)
print("kmeans centros brillo",np.round(bri[order],3),"tam",[int((lab==i).sum()) for i in order])
def build(asph):
    # suelo: cluster de mayor tamano entre los que no estan cerca del asfalto; concreto: mas brillante
    dist=np.linalg.norm(C-asph,axis=1)
    cand=[i for i in range(7) if dist[i]>0.04]
    soil=max(cand,key=lambda i:(lab==i).sum())
    conc=max([i for i in cand if (lab==i).sum()>300],key=lambda i:C[i].mean())
    return np.stack([asph,veg,C[soil],C[conc]]),C[soil],C[conc]
asphA=np.median(B[pure.ravel()],axis=0)
# variante B: independiente (sin OAM): pixeles oscuros sobre ejes OSM Solidaridad 5 carriles, NDVI<.12
pts=[]
for w in ways("%olidaridad%"):
    if w["lanes"]=="5" and w["hw"]=="primary":
        L=w["line"]
        for s in np.arange(0,L.length,10):
            p=L.interpolate(s);c,r_=px(p.x,p.y)
            if 0<=int(r_)<H and 0<=int(c)<W: pts.append((int(r_),int(c)))
pts=np.array(pts);vals=med[:,pts[:,0],pts[:,1]].T
ok=ndvi[pts[:,0],pts[:,1]]<0.12
v=vals[ok];dk=v.mean(1)<np.percentile(v.mean(1),30)
asphB=np.median(v[dk],axis=0)
print("asfalto A",np.round(asphA,3));print("asfalto B",np.round(asphB,3),"npts",dk.sum())
res={}
for name,asph in (("A_OAM_puros",asphA),("B_independiente_OSM",asphB)):
    E_,soil,conc=build(asph)
    print(name,"endmembers\n",np.round(E_,3))
    delta=10.
    A=np.vstack([E_.T,delta*np.ones(4)])
    F=np.zeros((4,H*W),"float32");rm=np.zeros(H*W,"float32")
    # solo región de interés para velocidad: toda escena 1.1M px -> nnls por pixel lento; usar solo px dentro de corredores
    res[name]=(E_,A)
np.save("endm_A.npy",res["A_OAM_puros"][0]);np.save("endm_B.npy",res["B_independiente_OSM"][0])
np.save("cov_oam.npy",cov)
