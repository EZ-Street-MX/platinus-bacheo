exec(open("run.py").read().split("per=[w for w")[0])
per=[w for w in ways("%eriferico Sur%") if w["id"] in (322142221,322142225)]
from shapely.ops import linemerge
line=linemerge([w["line"] for w in sorted(per,key=lambda w:w["line"].coords[0][0])])
def variants(F,xs,ys,off):
    c=(xs-X0)/10.-.5;r=(Y1-ys)/10.-.5
    f=map_coordinates(F,[r,c],order=1,mode="nearest");d=off[1]-off[0]
    bg=np.concatenate([f[:8],f[-8:]]).min()  # fondo = menor de los extremos
    bgm=np.mean(np.concatenate([f[:8],f[-8:]]))
    return f.sum()*d,np.clip(f-bg,0,None).sum()*d,np.clip(f-bgm,0,None).sum()*d,(f>0.5).sum()*d
def run(F,line,truth=True,tag=""):
    rows=[]
    for s,xs,ys,off in stations(line):
        if truth:
            if not inside(xs,ys): continue
            t=truth_width(xs,ys,off)
            if t==0: continue
        else: t=np.nan
        rows.append((s,t,*variants(F,xs,ys,off)))
    return np.array(rows)
if __name__=="__main__":
    names=["integral","menos fondo(min)","menos fondo(media)","umbral>0.5"]
    for nm in "AB":
        R=run(np.load(f"F_{nm}.npy"),line);print(nm,len(R),"verdad",R[:,1].mean().round(1))
        for k in range(4):
            e=R[:,2+k]-R[:,1]
            wins=[(R[(R[:,0]>=lo)&(R[:,0]<lo+150),2+k].mean()-R[(R[:,0]>=lo)&(R[:,0]<lo+150),1].mean()) for lo in np.arange(R[0,0],R[-1,0],150) if ((R[:,0]>=lo)&(R[:,0]<lo+150)).sum()>=4]
            print(f"  {names[k]:20s} media {R[:,2+k].mean():5.1f} sesgo {e.mean():6.2f} MAE {abs(e).mean():5.2f} RMSE {np.sqrt((e**2).mean()):5.2f} r {np.corrcoef(R[:,2+k],R[:,1])[0,1]:5.2f} | ventanas150m err {np.round(wins,1).tolist()}")
