import json
from pystac_client import Client
c=Client.open("https://earth-search.aws.element84.com/v1")
s=c.search(collections=["sentinel-2-l2a"],bbox=[-110.95,29.035,-110.945,29.036],datetime="2019-10-01/2020-07-31",query={"eo:cloud_cover":{"lt":5}},max_items=100)
out=[]
for i in s.items():
    out.append((i.datetime.date().isoformat(),round(i.properties["eo:cloud_cover"],2),i.id,i.properties.get("s2:nodata_pixel_percentage"),i.properties.get("grid:code")))
for o in sorted(out): print(o)
