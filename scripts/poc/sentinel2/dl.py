import os,numpy as np,rasterio
from rasterio.windows import from_bounds
from pyproj import Transformer
os.environ.update(GDAL_HTTP_PROXY=os.environ["HTTPS_PROXY"],CPL_CURL_CA_BUNDLE="/root/.ccr/ca-bundle.crt",GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif")
ids=["S2B_12RVT_20200504_0","S2A_12RVT_20200509_1","S2A_12RVT_20200519_1","S2B_12RVT_20200524_1","S2A_12RVT_20200529_1","S2B_12RVT_20200603_1","S2A_12RVT_20200618_2","S2B_12RVT_20200623_0","S2B_12RVT_20200703_1"]
t=Transformer.from_crs(4326,32612,always_xy=True)
x0,y0=t.transform(-111.00,29.025); x1,y1=t.transform(-110.93,29.18)
# snap to 10 m grid
x0=np.floor(x0/10)*10;y0=np.floor(y0/10)*10;x1=np.ceil(x1/10)*10;y1=np.ceil(y1/10)*10
W=int((x1-x0)/10);H=int((y1-y0)/10)
bands=["B02","B03","B04","B08","B11","B12","SCL"]
os.makedirs("poc5/s2",exist_ok=True)
for i in ids:
    y,m,d=i.split("_")[2][:4],str(int(i.split("_")[2][4:6])),None
    arr=[]
    for b in bands:
        u=f"/vsicurl/https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/12/R/VT/{y}/{m}/{i}_L2A/{b}.tif"
        with rasterio.open(u) as r:
            win=from_bounds(x0,y0,x1,y1,r.transform)
            a=r.read(1,window=win,out_shape=(H,W),resampling=rasterio.enums.Resampling.nearest if b=="SCL" else rasterio.enums.Resampling.bilinear,boundless=True)
        arr.append(a.astype("float32"))
    np.save(f"poc5/s2/{i}.npy",np.stack(arr)); print(i,W,H,flush=True)
open("poc5/s2/grid.txt","w").write(f"{x0} {y1} {W} {H}")
