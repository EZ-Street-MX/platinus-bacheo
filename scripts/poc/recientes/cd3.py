import sys,sqlite3,json;sys.path.insert(0,'/home/user/platinus-bacheo/data/recientes')
from lib import *
from scipy.ndimage import map_coordinates,uniform_filter
D="/home/user/platinus-bacheo/data/recientes/"
g17,g25=np.load(D+"g17.npy"),np.load(D+"g25.npy")
x0,y1,W,H=map(float,open(D+"s2/grid.txt").read().split())
BB=(496800,3218800,498700,3222700)  # Quiroga corridor + new subdivisions
o=ortho(*BB).astype(np.float32).mean(0)  # 1 m, rows from top
oy1=BB[3]
c=sqlite3.connect(D+"../indice_hermosillo.sqlite");rows=[]
for wid,tj,gj in c.execute("select id,tags_json,geom_json from ways"):
    t=json.loads(tj)
    if t.get("highway") not in("residential","tertiary","secondary","primary","unclassified","trunk"):continue
    L=np.array([TF.transform(p["lon"],p["lat"]) for p in json.loads(gj)])
    if not((L[:,0]>BB[0]+60)&(L[:,0]<BB[2]-60)&(L[:,1]>BB[1]+60)&(L[:,1]<BB[3]-60)).all():continue
    d=np.r_[0,np.cumsum(np.hypot(*np.diff(L,axis=0).T))]
    if d[-1]<60:continue
    s=np.arange(10,d[-1]-10,20.)
    f=lambda ss:np.column_stack([np.interp(ss,d,L[:,0]),np.interp(ss,d,L[:,1])])
    p=f(s);tg=f(s+6)-f(s-6);tg/=np.hypot(*tg.T)[:,None]+1e-9;n=np.column_stack([-tg[:,1],tg[:,0]])
    def cont(img,res,gx,gy,cen,fl0,fl1):
        offs=np.arange(-fl1,fl1+1,res/2 if res>1 else 1.)
        X=p[:,0:1]+n[:,0:1]*offs;Y=p[:,1:2]+n[:,1:2]*offs
        P=map_coordinates(img,[(gy-Y)/res-.5,(X-gx)/res-.5],order=1,mode='nearest')
        cm=P[:,np.abs(offs)<=cen].mean(1);fm=P[:,(np.abs(offs)>=fl0)].mean(1);return (fm-cm)/(fm+1e-6)
    c10=cont(o,1.,BB[0],oy1,3,9,16);c25=cont(g25,10.,x0,y1,5,14,24);c17=cont(g17,10.,x0,y1,5,14,24)
    for i in range(len(s)):rows.append((wid,t["highway"],*p[i],c10[i],c17[i],c25[i]))
import pickle;pickle.dump(rows,open(D+"cd3.pkl","wb"))
R=np.array([r[2:] for r in rows]);print(len(R))
for k,nm in enumerate(("c10","c17","c25")):print(nm,np.percentile(R[:,2+k],[10,25,50,75,90]).round(2))
