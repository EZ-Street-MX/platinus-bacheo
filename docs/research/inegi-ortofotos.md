# Ortofotos INEGI Hermosillo — informe

**Veredicto: SÍ existen y se descargan automáticamente, sin login.** Ortofoto digital 1:10 000, 1 m/px, color, sobre Hermosillo (cartas H12D41 y H12D51). No hizo falta el WMS (no explorado).

## API interna (replicable con curl)
- Ficha: `GET https://www.inegi.org.mx/app/api/productos/interna_v2/ficha/datos?upc=<UPC>&lang=false` (JSON; `generales.formatos[0].url.valor` = ruta del ZIP; prefijo https://www.inegi.org.mx).
- Catálogo espacial (el que usa /app/mapas/): `POST https://www.inegi.org.mx/app/api/productos/interna_v2/mapas/lista/resultados` con JSON `{"enti":"","muni":"","loca":"","tema":"","titg":"","esca":"","edic":"","form":"","prog":"","busc":"","tipoB":2,"adv":false,"rango":"","sens":"","uedo":"","reso":"","point":"-110.953|29.038","malla":"","poligono":"","buscAG":null,"orden":1,"desc":false,"pag":1,"tam":50}` (point = "lon|lat"; con point NO usar busc, devuelve vacío; filtrar por título "Ortofoto"). Otras rutas: /mapas/total, /mapas/combos. Código en /app/mapas/js/funciones_bt5.min.js.
- Buscador de texto (`POST /app/api/buscadorcore/v1/busquedaMapas/`, campos filtrobusqueda="cbusqueda", orderby="ranking") NO sirve: su índice solo trae ~38 ortofotos (Tamaulipas, Campeche, Puebla…), ninguna de Hermosillo. Claves tipo "H12D41" solo devuelven topografía/MDE.
- Scripts: scratchpad/agente-orto/m.sh, grid.py (barrido de puntos), resultados en orto_grid.json (34 productos).

## Productos que cubren Hermosillo (UPC | hoja | escala | vuelo | tamaño ZIP)
- 889463331155 | H12D41d3 | 1:10 000, 1 m, COLOR | ago-2010 (fotos 1:50 000) | 87.5 MB (BIL) <- punto Periférico Sur cae aquí
- 889463331148 | H12D41d3 | 1:10 000, 1 m, B/N | sep-2004 | 30.6 MB
- 889463475545 | H12D41d | 1:20 000, 2 m, B/N | oct-1995 | 30.8 MB
- Color 1 m vecinas: H12D41d4 889463331179, d2 889463331131, e1 889463331193, e3 889463331230, a4 889463330936, b3 889463330998; H12D51: a2 889463331599 y b1 889463331629 (estas dos listadas como B/N; verificar); 1:20 000: H12D41a 889463475514, b 889463475521, e 889463475552, H12D51a 889463396840, b 889463396857 (1.5 m).
- Barrido grueso de 30 puntos (rejilla 0.05°); faltan por verificar hojas intermedias (H12D41 c/f, d1, e2/e4, H12D31, H12D42). H12C49/H12C59 (oeste) también existen.
- Descarga: `curl -o x.zip https://www.inegi.org.mx/contenidos/productos/prod_serv/contenidos/espanol/bvinegi/productos/geografia/ortofoto_1_10/889463331155_b.zip` (HTTP 200, 91.7 MB, ~2 min; patrón `ortofoto_1_10/<UPC>_b.zip`; 1:20 000 en `ortofoto_1_20/`). Sin captcha ni auth.

## Verificación (hoja descargada: scratchpad/agente-orto/dl/x/h12d41d3.*)
- ZIP: .bil + .hdr + .blw + .prj + .txt + metadatos XML. BIL sin firmar CRS en GDAL: **rasterio lo abre mal** (driver PAux, 1 banda, EPSG:6367 por el .aux). Leer con numpy: `np.memmap(bil,'uint8',shape=(6975,3,5461))` (BIL: fila, banda, columna), o forzar con VRT/`-oo`.
- 5461 x 6975 px, 3 bandas uint8, 1.0 m/px exacto, UTM 12N, datum ITRF92 (equivale a EPSG:32612 a efectos prácticos, <1 m). Extensión E 499975–505436, N 3207961–3214936. El punto (-110.953, 29.038) = E 504576, N 3212197, dentro (fila 2739, col 4601).
- Fecha: txt dice "fotografías 1:50 000 de agosto 2010" (la ficha: Ago-2010; el XML de metadatos cita insumos 1994, inconsistente: tomar con cautela). Nota INEGI: pelusa, rayones y defectos; generada con modelo de superficie y mosaico (edificios con desplazamiento).
- Miniatura 800x600 m: scratchpad/agente-orto/periferico_sur_1m.png (se ven calles, carriles del Periférico y lotes con claridad; ancho de calzada ≈ 10–25 px). Vista general: hoja_d3_overview.png.
- Advertencia de uso: imagen de 2010 (16 años); vialidades nuevas/repavimentadas posteriores no aparecerán. Licencia: datos INEGI de libre uso con atribución (verificar términos en el metadato XML antes de redistribuir).

## Comparación con OAM (Claude, 2026-12-01)
Periférico Sur, zona con datos en ambas imágenes: asfalto (directo+inferido, v5.1) INEGI 1 m (H12D41d3, 2010) **13,278 m²**
vs OAM 6.5 cm (2020) **12,954 m²** → **+2.5 %**, IoU 0.737; desfase de georreferencia entre imágenes ≈ dx 0.5 m, dy 2 m.
Conversión: `.blw` da el centro del píxel superior izquierdo → origen = ULX−0.5, ULY+0.5; leer `.bil` con
`np.memmap(bil,'uint8',shape=(NROWS,3,NCOLS))` (rasterio lo abre mal por el `.aux`). Scripts: `scripts/poc/inegi/`.

## Implementación (Claude, 2026-12-01)
`platinus/fuente_inegi.py`: barrido automático (rejilla 0.04°, 100 puntos, caché `data/inegi_catalogo.json`) →
**99 productos, 41 hojas color 1 m (vuelo jul/ago-2010) cubren todo el bbox urbano**: H12C39 e4,f3,f4; H12C49 b2,b4,c1–c4,
e2,e4,f1–f4; H12C59 b2,b4,c1–c4; H12D31 d3,d4,e3,e4; H12D41 a1–a4,b1–b4,d1–d4,e1–e4. B/N 2004 y 1:20 000 → contexto.
CLI por vialidad: `python -m platinus.fuente_inegi "<vialidad>"` (puntos cada 1 km sobre ejes OSM → hojas → descarga → registro).
