import sys,sqlite3,json;sys.path.insert(0,'/home/user/platinus-bacheo/data/recientes')
from lib import *
import rasterio,shapely
from rasterio.features import rasterize
from rasterio.windows import from_bounds
from scipy.ndimage import uniform_filter,median_filter,gaussian_filter
from sklearn.metrics import roc_auc_score
D="/home/user/platinus-bacheo/data/"
B=(504243,3211916,504843,3212444)
# OAM 0.5 m gray/sat in UTM-ish: reproject via rasterio warp to UTM 0.5 m
from rasterio.warp import reproject,Resampling
from rasterio.transform import from_origin
src=rasterio.open(D+"oam_cmp/ortofotos/222a81bf-e3f4-4607-8de1-58e416a740f2.tif")
W=int((B[2]-B[0])/0.5);H=int((B[3]-B[1])/0.5);tr=from_origin(B[0],B[3],.5,.5)
oam=np.zeros((3,H,W),np.uint8);reproject(src.read([1,2,3]),oam,src_transform=src.transform,src_crs=src.crs,dst_transform=tr,dst_crs="EPSG:32612",resampling=Resampling.average)
valid=oam.sum(0)>0
f=oam.astype(float);mx=f.max(0);mn=f.min(0);sat=(mx-mn)/(mx+1)
asf=(mx<140)&(sat<0.18)&valid
# corredor: OSM calles (no track/path) buffer 10 m
c=sqlite3.connect(D+"indice_hermosillo.sqlite");lines=[]
for tj,gj in c.execute("select tags_json,geom_json from ways"):
    t=json.loads(tj)
    if t.get("highway") in("primary","secondary","tertiary","residential","unclassified","trunk"):
        L=np.array([TF.transform(p["lon"],p["lat"]) for p in json.loads(gj)])
        if (L[:,0]>B[0]-50).any() and (L[:,0]<B[2]+50).any() and (L[:,1]>B[1]-50).any() and (L[:,1]<B[3]+50).any(): lines.append(shapely.LineString(L))
cor=shapely.unary_union(lines).buffer(10)
cm=rasterize([cor],out_shape=(H,W),transform=tr).astype(bool)&valid
# morphological cleanup of truth: smooth fraction to 1.5 m
dsm=rasterio.open(D+"p2010/mds/conjunto_de_datos\\h12d41d3_ms.tif")
w=from_bounds(*B,dsm.transform);z=dsm.read(1,window=w,out_shape=(int(H/3),int(W/3)),resampling=Resampling.bilinear,boundless=True).astype(float)  # 1.5 m
z[z<-1e5]=np.nan
frac=asf.reshape(H//3,3,W//3,3).mean((1,3))  # 1.5 m
cm15=cm.reshape(H//3,3,W//3,3).mean((1,3))>.99
print("cuadrícula",z.shape,"corredor px",cm15.sum(),"asfalto_en_corredor_pct",round(100*(frac[cm15]>.5).mean()),"DSM nan",np.isnan(z).mean())
zf=np.where(np.isnan(z),np.nanmedian(z),z)
feats={"alt_rel_13m":zf-median_filter(zf,9),"alt_rel_31m":zf-median_filter(zf,21),"std3":np.sqrt(np.maximum(uniform_filter(zf**2,3)-uniform_filter(zf,3)**2,0)),"std5":np.sqrt(np.maximum(uniform_filter(zf**2,5)-uniform_filter(zf,5)**2,0)),"lap":np.abs(zf-gaussian_filter(zf,1.5)),"pend":np.hypot(*np.gradient(gaussian_filter(zf,1)))}
y=frac[cm15]>.5
for k,v in feats.items():
    a=roc_auc_score(y,v[cm15]);print(k,"AUC %.3f"%max(a,1-a),"(signo %s)"%("+" if a>.5 else "-"))
np.save("/home/user/platinus-bacheo/data/recientes/dsm_oam_z.npy",z)
# perfil medio transversal en calle E-W principal: rows
import PIL.Image as I
zz=np.clip((zf-np.nanpercentile(zf,2))/(np.nanpercentile(zf,98)-np.nanpercentile(zf,2)),0,1)
a=np.dstack([zz]*3);a[...,0]=np.where(frac>.5,1,a[...,0])
I.fromarray((np.hstack([np.dstack([zz]*3),a])*255).astype(np.uint8)).save("/tmp/claude-0/-home-user-platinus-bacheo/623e23a4-659c-5652-ba61-5f78c6c2f129/scratchpad/dsm_vs_oam.png")
