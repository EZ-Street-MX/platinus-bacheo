# Alternativas: visores alternativos (A) y datos vectoriales recientes (B)

Fecha: 2026-12-02 · Claude · rama `claude/alt-vectorial`. Código: `scripts/poc/ddv_manzanas.py`, `scripts/poc/cmp_oam_ddv.py`.
Datos (fuera de git): `data/recientes/vector/` (MGN 2020 Sonora, recortes Hermosillo, `ddv_resultados.json`).
Limitación: la sesión bloquea casi todos los hosts de visores; A se resolvió por términos publicados, sin petición real de teselas.

## Frente A: visores alternativos (veredicto legal)
No se probó resolución/fecha sobre Hermosillo en ninguno (host no resuelve). Cita = texto localizado por búsqueda, no por lectura de la página.
| Visor | Términos sobre captura automatizada | Veredicto |
|---|---|---|
| Apple Maps / MapKit | «attempts to copy, extract, scrape or reutilize any portions of the data» ; prohíbe descargas masivas; caché solo temporal | **Ilegal** |
| HERE | Plataforma: no almacenar salidas con contenido HERE > 30 días; sin exención NC hallada | **No usar** (sin permiso expreso) |
| Yandex Maps | Datos «only for personal non-commercial use»; prohíbe copiar/republicar sin permiso del titular; sin cobertura/resolución documentada para MX | **No usar** (ambiguo, resolución desconocida) |
| MapTiler Satellite (API) | Términos de datos: prohíbe «batch or bulk downloading» de teselas y «trace, derive or extract» | **Ilegal por API**; vía legal = extractos regionales con suscripción (dic-2025), imagen «1–2 m globales, local hasta 8 cm» (no verificado en Hermosillo; plan gratis solo capa baja 2016) |
| Stadia, Naver, Baidu, 2GIS | Sin términos ni cobertura MX verificados (hosts bloqueados) | Pendiente; probable sin VHR MX |
| Copernicus Browser/CDSE | Sentinel-2 10 m libre. VHR (CCM) restringido a categorías (servicios Copernicus, instituciones UE), cobertura Europa | Legal pero sin VHR para MX |
| EOS LandViewer | Venta de imagen sujeta a EULA del proveedor; no se halló cláusula anti-script, pero salida VHR es de pago | Pago → excluido |
| UP42 | Plan gratis solo Sentinel-2/Landsat 8; VHR con créditos de pago | Excluido (pago) |
| Soar.earth, SkyWatch, Apollo Mapping | Sin términos localizados; modelo comercial | Excluido (pago) |
| OpenAerialMap | CC BY 4.0, API pública; Hermosillo: solo escena 2020 de 0.3 km² (ya usada) | Legal, cobertura nula |
Computer Use: cada medición costaría tokens LLM por captura (viola «sin LLM en operación normal») y, sobre visores con términos que
prohíben copiar/extraer, no cambia la ilegalidad (la captura de pantalla es copia). Solo defendible como paso único sobre
fuentes legales (p. ej. OAM) donde ya existe descarga directa → no aporta. **Conclusión A: ningún visor alternativo VHR es a la
vez legal, gratuito y automatizable para Hermosillo.** Hosts a permitir si se quiere cerrar A: `www.apple.com`, `legal.here.com`,
`yandex.com`, `www.maptiler.com`, `docs.maptiler.com`, `stadiamaps.com`, `eos.com`, `docs.up42.com`, `soar.earth`.

## Frente B: vectores
### Hechos nuevos (verificados con descarga real)
- **INEGI MGN Censo 2020 (corte feb-2020), descarga automática sin registro:**
  `https://www.inegi.org.mx/contenidos/productos/prod_serv/contenidos/espanol/bvinegi/productos/geografia/marcogeo/889463807469/26_sonora.zip`
  (70 MB, shapefiles). Hermosillo (mun 030): **19,126 manzanas** (`26m`), **47,415 ejes de vialidad con nombre, tipo y sentido**
  (`26e`: `SENTIDO` = «Dos sentidos / Un sentido»), **86,416 frentes de manzana con NOMVIAL** (`26fm`). Sin CRS en `26m`: ITRF2008 LCC (EPSG:6372).
  No hallé URL de una edición 2022–2024 (las rutas probadas devuelven HTML).
- **Censo 2020 por AGEB/manzana** (`.../ccpv/2020/datosabiertos/ageb_manzana/ageb_mza_urbana_26_cpv2020_csv.zip`): descargable pero
  **sin variables de entorno urbano** (230 columnas, ninguna de recubrimiento/banqueta).
- **Entorno urbano / Inventario Nacional de Viviendas 2020** (recubrimiento de calle por frente de manzana): solo visor
  (`/app/mapa/inv/`); el catálogo RNM 941 ofrece PDFs, el microdato no es descarga directa (no hallado). Además la categoría
  hallada en el cuestionario es «pavimento o concreto» (2014; 2020 por confirmar) → **no separa asfalto de concreto**; sirve solo
  para excluir terracería/adoquín. Estado: no utilizable hoy.
- **OSM local (snapshot 2026-11-19), 18,277 vías:** `width` 9, `sidewalk` 15, `lanes` 712 (3.9 %), `surface` 1,871 (10 %), `oneway` 4,375.
  Camellones/isletas: 7 (`isleta`) + 6 `area:highway`. Completitud insuficiente para restar banquetas/camellones. Overpass: host bloqueado (`overpass-api.de`).
- Catastro/predios y Microsoft Global ML Roads: no verificados (hosts). ML Roads son ejes, sin ancho. Overture: sin hechos nuevos.

### Prueba real (`ddv_manzanas.py`, estaciones cada 10 m, rayos ⟂ al eje ≤ 60 m a cada lado)
DdV = distancia al primer polígono de manzana de cada lado. Referencia = asfalto INEGI 2010 de la caché del motor
(`cache-mediciones/medicion-v5`, clase 1) medido sobre el mismo transecto. **No es verdad de campo**; ambas son estimaciones.
| Vía | Estaciones con manzana a ambos lados | DdV P10/P50/P90 (m) | Asfalto 2010 P50 (m) | DdV − asfalto P10/P50/P90 (m) | ΣDdV / Σasfalto 2010 |
|---|---|---|---|---|---|
| Blvd Solidaridad (17.1 km) | 79.6 % | 28.7 / 33.6 / 48.1 | 31.5 | 0 / 1.6 / 14.0 | 1.145 |
| Blvd Navarrete (6.3 km) | 92.0 % | 25.5 / 32.7 / 38.0 | 29.0 | 0.4 / 4.3 / 17.0 | 1.25 |
| Blvd Morelos Norte (9.0 km) | 79.1 % | 10.9 / 38.4 / 42.6 | 38.4 | 0 / 2.0 / 7.9 | 1.095 |
| Periférico Sur (1.9 km) | 83.9 % | 25.6 / 29.9 / 44.8 | 24.5 | 2.1 / 6.5 / 15.3 | 1.33 |
| Blvd Colosio (15.0 km) | 57.4 % | 8.3 / 29.3 / 53.6 | sin polígonos en caché (CSV 2010: 34.6–36.6 m²/m) | n/d | DdV media 29.7 < 2010 → **no concuerda**, eje duplicado/desfase sin resolver |
Lectura:
1. **El hueco entre manzanas es una cota superior estrecha del asfalto**: la mediana de DdV − asfalto es 1.6–6.5 m, menor que 2 banquetas
   + camellón. Hipótesis: el polígono de manzana del MGN llega cerca del borde de calzada/guarnición (banquetas ya no
   cuentan en el hueco o son angostas). Hay que confirmar con imagen/OAM antes de usarlo.
2. En conjunto el DdV sobrestima el asfalto 2010 entre 9.5 % y 33 %; la dispersión (P90 de 8–17 m) viene de cruces (el rayo entra a
   la calle transversal), glorietas y camellones. Con una constante fija el MAE por estación fue 3.2–5.0 m → **no sirve como medición
   final** (equivale a ancho supuesto); sí sirve como **tope** y para localizar tramos donde otros métodos fallan.
3. **Cambios 2010→2020 no aislados**: MGN 2020 vs imagen 2010 mezcla ambos efectos; no se identificó ningún tramo «estable» verificado.
4. **Referencia OAM 6.5 cm** (`cmp_oam_ddv.py`, escena Akiwiki, Periférico Sur, 0.3 km²): el motor solo cubre 37 % de la zona (10,086 m²
   asfalto OAM vs 16,558 m² INEGI 2010, IoU 0.61); 90.9 % del asfalto OAM cae dentro del hueco entre manzanas. Es una sola escena:
   **no valida** la precisión (< 5 % no afirmable). `comparar_inegi_oam.py` no se pudo ejecutar con más vías (OAM = 1 escena).

### Propuesta de combinación (con incertidumbre explícita)
`calzada(s) = DdV(s) − camellón(s) − banquetas(s)`, por estación y lado:
- DdV(s) de MGN (medido, automático, 2020). Cota superior; estaciones sin manzana en un lado → «sin dato» (no se rellena).
- Camellón: distancia entre ejes de calzadas separadas (`oneway` OSM ya presente en 4,375 vías) menos ancho de carril; si no hay
  calzadas separadas, camellón = 0 con banda de error.
- Banquetas: **no hay dato por tramo** (OSM sidewalk 15); se acotaría con el residuo DdV − asfalto observado en tramos con imagen
  (aquí 0–17 m) y se reporta como intervalo, no como constante.
- Salida: m² ∈ [cota inferior, DdV total]; el motor de imagen (INEGI 2010/OAM) cierra el intervalo donde existe. Uso inmediato: **restricción**
  superior para el segmentador (recortar asfalto fuera del DdV) y detección de cambio de ancho entre DdV 2020 y 2010 (sin imagen reciente).
Siguiente paso concreto: integrar `26e`+`26m` como capa de DdV en el motor y medir cuánto baja el error del banco común al recortar
con ella; probar MGN dic-2023/2024 si se halla su URL (ver INEGI «Marco geoestadístico, versión integrada»).
