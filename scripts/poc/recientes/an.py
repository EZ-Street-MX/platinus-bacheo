import sys;sys.path.insert(0,'/home/user/platinus-bacheo/data/recientes')
from lib import *
from scipy.stats import spearmanr
from scipy.ndimage import map_coordinates
from sklearn.metrics import roc_auc_score
D="/home/user/platinus-bacheo/data/recientes/"
def emb(y):
    a=np.load(D+f"aef/E_{y}.npy").astype(np.float32);m=(a==-128).any(0);v=((a/127.5)**2)*np.sign(a);v[:,m]=np.nan;return v
E={y:emb(y) for y in("2017","2019","2021","2023","2024")}
cd=lambda a,b:1-np.nansum(E[a]*E[b],0)
d={("2017","2024"):cd("2017","2024"),("2017","2019"):cd("2017","2019"),("2023","2024"):cd("2023","2024"),("2019","2021"):cd("2019","2021")}
for k,v in d.items():print(k,"dist cos mediana %.3f p90 %.3f p99 %.3f"%tuple(np.nanpercentile(v,[50,90,99])))
x0,y1,W,H=map(float,open(D+"s2/grid.txt").read().split())
g17,g25=np.load(D+"g17.npy"),np.load(D+"g25.npy")
# AEF grid: x 500000.., top y 3223000 ; S2 pixel (r,c)
r0=int((y1-3223000)/10);c0=int((500000-x0)/10)
ch=np.abs(g25-g17)/((g25+g17)/2+1)
sub=ch[r0:r0+1600,c0:c0+550];print(sub.shape)
a=d[("2017","2024")];ok=np.isfinite(a)&np.isfinite(sub)
print("Spearman dist_AEF(2017-24) vs |dS2|/S2 (n=%d): %.2f"%(ok.sum(),spearmanr(a[ok][::7],sub[ok][::7])[0]))
for thr in(.15,.25):
    yv=(sub[ok]>thr);print("cambio S2>%.2f: %.0f%% px; AUC AEF %.3f"%(thr,100*yv.mean(),roc_auc_score(yv[::5],a[ok][::5])))
# corredores OSM
tr=lambda: None
def stats(wids,nm):
    L=np.vstack([way(w) for w in wids]);R=[]
    for w in wids:
        l=way(w);dd=np.r_[0,np.cumsum(np.hypot(*np.diff(l,axis=0).T))];s=np.arange(5,dd[-1]-5,10.)
        p=np.column_stack([np.interp(s,dd,l[:,0]),np.interp(s,dd,l[:,1])]);rr=(3223000-p[:,1])/10-.5;cc=(p[:,0]-500000)/10-.5
        R.append(np.array([map_coordinates(np.nan_to_num(d[("2017","2024")]),[rr,cc],order=1),map_coordinates(np.nan_to_num(d[("2023","2024")]),[rr,cc],order=1)]).T)
    R=np.vstack(R);print(nm,len(R),"dist 2017-24 med %.3f p90 %.3f | 2023-24 med %.3f"%(np.median(R[:,0]),np.percentile(R[:,0],90),np.median(R[:,1])),"frac>p90_global(%.3f): %.0f%%"%(np.nanpercentile(d[("2017","2019")],90),100*(R[:,0]>np.nanpercentile(d[("2017","2019")],90)).mean()))
stats([28705349,85239451],"Serna");stats([28483130],"Solidaridad")
np.save(D+"aef/d1724.npy",d[("2017","2024")])
