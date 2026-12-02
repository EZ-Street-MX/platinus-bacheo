import os,pyarrow.dataset as ds,pyarrow.fs as fs,pyarrow.compute as pc
f=fs.S3FileSystem(anonymous=True,region="us-west-2",proxy_options=os.environ["HTTPS_PROXY"],tls_ca_file_path="/root/.ccr/ca-bundle.crt")
d=ds.dataset("overturemaps-us-west-2/release/2026-11-18.0/theme=transportation/type=segment/",filesystem=f,format="parquet")
print(d.schema.names)
flt=(pc.field("bbox","xmin")>-111.10)&(pc.field("bbox","xmax")<-110.85)&(pc.field("bbox","ymin")>28.95)&(pc.field("bbox","ymax")<29.20)&(pc.field("subtype")=="road")
t=d.to_table(columns=["id","class","width_rules","road_surface","subclass","names"],filter=flt)
print(t.num_rows);import pandas as pd;df=t.to_pandas();df.to_pickle("ovt/seg.pkl")
print("width_rules",(df.width_rules.map(lambda x:x is not None and len(x)>0)).sum(),"road_surface",(df.road_surface.map(lambda x:x is not None and len(x)>0)).sum())
