import os,sys,numpy as np,rasterio,torch,safetensors.torch as st
from rasterio.windows import from_bounds
torch.set_num_threads(2)
os.environ.update(GDAL_HTTP_PROXY=os.environ["HTTPS_PROXY"],CPL_CURL_CA_BUNDLE="/root/.ccr/ca-bundle.crt",GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif")
X0,Y0,X1,Y1=503900,3211450,505180,3212730
ids=["S2B_12RVT_20200105_1","S2A_12RVT_20200110_1","S2B_12RVT_20200125_1","S2A_12RVT_20200130_1"]
W=int((X1-X0)/10);H=int((Y1-Y0)/10);st_=[]
for i in ids:
    d=i.split("_")[2];a=[]
    for b in ["B04","B03","B02","B08","SCL"]:
        u=f"/vsicurl/https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/12/R/VT/{d[:4]}/{int(d[4:6])}/{i}_L2A/{b}.tif"
        with rasterio.open(u) as r: a.append(r.read(1,window=from_bounds(X0,Y0,X1,Y1,r.transform),out_shape=(H,W),resampling=rasterio.enums.Resampling.bilinear).astype("float32"))
    a=np.stack(a);bad=np.isin(a[4],[0,1,3,8,9,10,11]);b=a[:4]/10000;b[:,bad]=np.nan;st_.append(b)
lr=np.nanmedian(np.stack(st_),0);np.save("sr/lr_2020.npy",lr);print(lr.shape,np.isnan(lr).mean())
from sen2sr.models.opensr_baseline.cnn import CNNSR
from sen2sr.models.tricks import HardConstraint
from sen2sr.nonreference import srmodel
p="sr/";m=CNNSR(4,4,24,4,True,False,6);m.load_state_dict(st.load_file(p+"model.safetensor"))
hc=HardConstraint(low_pass_mask=st.load_file(p+"hard_constraint.safetensor")["weights"],device="cpu")
net=srmodel(m,hc,"cpu").eval()
x=torch.from_numpy(np.nan_to_num(lr,nan=float(np.nanmedian(lr)))).float()[None]
out=np.zeros((4,H*4,W*4),np.float32)
with torch.no_grad():
    # tiles 128 con solape 16
    for r0 in range(0,H,96):
        for c0 in range(0,W,96):
            r1,c1=min(r0+128,H),min(c0+128,W);r0_,c0_=max(r1-128,0),max(c1-128,0)
            y=net(x[:,:,r0_:r1,c0_:c1])[0].numpy()
            out[:,r0_*4:r1*4,c0_*4:c1*4]=y
np.save("sr/sr_2020_2p5m.npy",out);print(out.shape,out.mean((1,2)).round(3))
