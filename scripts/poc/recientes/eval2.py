import sys;sys.path.insert(0,'/home/user/platinus-bacheo/data/recientes')
import numpy as np,cv2,rasterio
from rasterio.warp import reproject,Resampling
from rasterio.transform import from_origin
from scipy.ndimage import binary_closing,binary_opening,uniform_filter
from sklearn.ensemble import HistGradientBoostingClassifier as G
from sklearn.metrics import roc_auc_score,f1_score
D="/home/user/platinus-bacheo/data/";X0,Y1=503900,3212730
lr=np.load(D+"recientes/sr/lr_2020.npy");sr=np.load(D+"recientes/sr/sr_2020_2p5m.npy")
bic=np.stack([cv2.resize(lr[i],(512,512),interpolation=cv2.INTER_CUBIC) for i in range(4)])
nn=np.stack([cv2.resize(lr[i],(512,512),interpolation=cv2.INTER_NEAREST) for i in range(4)])
src=rasterio.open(D+"oam_cmp/ortofotos/222a81bf-e3f4-4607-8de1-58e416a740f2.tif");N=2560
oam=np.zeros((3,N,N),np.uint8);reproject(src.read([1,2,3]),oam,src_transform=src.transform,src_crs=src.crs,dst_transform=from_origin(X0,Y1,.5,.5),dst_crs="EPSG:32612",resampling=Resampling.average)
valid=oam.sum(0)>0;f=oam.astype(float);mx=f.max(0);sat=(mx-f.min(0))/(mx+1)
asf=binary_opening(binary_closing((mx<140)&(sat<.18)&valid,iterations=4),iterations=3)
fr=asf.reshape(512,5,512,5).mean((1,3));vd=valid.reshape(512,5,512,5).mean((1,3))>.99
y=(fr>.5)
cols=np.where(vd.any(0))[0];mid=(cols.min()+cols.max())//2
print("asfalto%% valido %.1f"%(100*y[vd].mean()),"px validos",vd.sum())
def feats(a):
    F=[a[i] for i in range(4)];F+= [uniform_filter(a[i],5) for i in range(4)]+[uniform_filter(a[i],11) for i in range(3)]
    ndvi=(a[3]-a[0])/(a[3]+a[0]+1e-6);F+=[ndvi,uniform_filter(ndvi,5)];return np.stack(F,-1)
tr=vd.copy();tr[:,mid:]=False;te=vd.copy();te[:,:mid]=False
for nm,a in(("SEN2SR-Lite 2.5m",sr),("bicubico 2.5m",bic),("nearest (10m nativo)",nn)):
    X=feats(a);m=G(max_iter=150).fit(X[tr],y[tr]);p=m.predict_proba(X[te])[:,1]
    # tambien intercambio de mitades
    m2=G(max_iter=150).fit(X[te],y[te]);p2=m2.predict_proba(X[tr])[:,1]
    print(nm,"AUC E %.3f O %.3f"%(roc_auc_score(y[te],p),roc_auc_score(y[tr],p2)),"F1 E %.3f O %.3f"%(f1_score(y[te],p>.5),f1_score(y[tr],p2>.5)))
