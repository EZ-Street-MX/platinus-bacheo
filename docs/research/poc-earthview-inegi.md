# PoC: Satellogic EarthView e INEGI WMS (2026-12-01)
- **EarthView** (s3://satellogic-earthview, CC BY 4.0, 1 m): listado de `data/tif/zone=12N/region=49*,50*,51*` → 4,735 regiones;
  ninguna con northing entre 3.15 M y 3.30 M salvo grupos en ≈3.057–3.059 M (≈27.6°N, ~160 km al sur de Hermosillo, 29.07°N).
  Sin cobertura de Hermosillo en esta versión.
- **INEGI WMS** `gaia.inegi.org.mx/NLB/tunnel/wms/wms61`, capa `Ortofotos` («Ortofotos 1:10 000»): GetMap del tramo OAM a
  0.5 m/px devolvió bloques de ≈13 px en 1,200 px para ~600 m → resolución efectiva ≈6–7 m/px sobre Hermosillo. No sirve para anchos.
