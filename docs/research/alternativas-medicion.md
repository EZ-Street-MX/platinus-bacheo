# Alternativas para medir el ancho real de calzada en Hermosillo (sin ortofotos oficiales)

Fecha: 2026-12-01 · Claude (investigación/arquitectura). Uso personal no comercial. Estado de cada PoC al final.

## Descomposición del problema
| Componente | Estado |
|---|---|
| Geometría del eje (trazo, curvas, sentidos, cruces) | Resuelto con OSM (índice local) |
| **Ancho real por tramo y por lado** | **Cuello de botella**: 0 de 1,982 vías principales tienen `width` en OSM; el estimado por carriles dio −49.6 % en Periférico Sur |
| Material (asfalto vs concreto) | Parcial: OSM `surface` 33 %; imagen; Mapillary (opcional) |
| Exclusiones (camellón, banqueta) | Resuelto si hay calzadas separadas en OSM; si no, depende del ancho |
| Validación | Falta referencia independiente |

## Alternativas para el ancho (técnicamente distintas)
| # | Alternativa | Industria de origen | Precisión esperada* | Costo | Velocidad / escala | Automatización | Legalidad | Veredicto |
|---|---|---|---|---|---|---|---|---|
| 1 | **Cartografía móvil con video de celular/dashcam** (calibración de cámara + perspectiva inversa; marcas de carril y guarniciones) | Inventario vial / gestión de pavimentos (pavement management) | dm por estación si la cámara está calibrada (POR VERIFICAR con PoC) | ~0 (celular + soporte) | Toda la red en días conduciendo; **el mismo video sirve para detectar baches** | Alta tras grabar | Propio | **Prioritaria**: datos propios, escalable, alineada al programa de bacheo |
| 2 | Puntos de control en OSM con editor iD (imágenes Esri/Bing autorizadas para OSM) | Cartografía colaborativa | ~0.5–1 m (resolución de imagen) | 0 | ~minutos por vialidad | Manual guiado | Permitido para OSM (ODbL público) | Implementada en modo híbrido (#93) |
| 3 | Medición en campo con distanciómetro láser en puntos propuestos | Topografía | cm | Bajo | Lenta | Manual | Propio | Validación de referencia |
| 4 | **Huellas de edificios** (Overture/Microsoft/Google Open Buildings) → derecho de vía entre fachadas; ancho = DdV − banquetas típicas | Planeación urbana | Cota superior; ±varios m para calzada | 0 | Ciudad completa en minutos | Total | Abiertas (ODbL/CC BY) | **PoC**: útil para detectar cambios de ancho y acotar |
| 5 | **Desmezcla espectral sub-píxel en Sentinel-2 (10 m)** a lo largo de tramos largos | Teledetección (superficie impermeable) | ±2–3 m en bulevares anchos (POR VERIFICAR) | 0 | Ciudad completa | Total | Copernicus abierto | **PoC**: posible estimación base automática |
| 6 | Fotogrametría (OpenSfM) sobre fotos a nivel de calle Mapillary existentes | Mapeo colaborativo / SfM | dm–m según cobertura | 0 (token gratuito) | Depende de cobertura | Media | CC BY-SA | Investigar cobertura (#94) |
| 7 | Modelo estadístico de ancho (clase, carriles, DdV, Sentinel-2, zona) entrenado con tramos medidos + **aprendizaje activo** para elegir dónde medir | Inventario vial predictivo | Depende de muestras | 0 | Ciudad completa | Total | Propio | Integrador de 1–6: elegir puntos de control por máxima incertidumbre |
| 8 | Dron propio (OpenDroneMap) | Fotogrametría | cm | Medio (equipo) | Media | Alta tras volar | Propio + AFAC | Implementado (#82), opcional |
| 9 | LiDAR INEGI / MDE | Topografía aérea | Según densidad (POR VERIFICAR) | 0 | Ciudad | Alta | INEGI | Investigación (#95) |
*Sin validación de campo, ninguna precisión se afirma.

## Propuesta de arquitectura (cambia el énfasis, no tira lo existente)
**Estimación base automática** (4 + 5 + 7) para toda la ciudad → **refinamiento** donde más incertidumbre haya, con
**video propio (1)** o puntos iD/campo (2, 3) → modo híbrido existente interpola y etiqueta. Ortofoto/dron (automático) donde exista.
Ventaja clave de (1): las cuadrillas ya recorren las vialidades; el mismo video da ancho y **daños para el programa de bacheo**.

## Pruebas de concepto
| PoC | Estado |
|---|---|
| 4 Huellas de edificios (Overture) | **Negativo**: fachada a ambos lados en 36–41 % de estaciones; DdV supera calzada ~26 m (σ 23 m); correlación de cambios −0.05 → solo contexto (`poc-huellas-edificios.md`) |
| 5 Desmezcla Sentinel-2 | **Negativo para medir**: MAE 5–6 m en anchos de ~30 m (mejor variante, en parte post hoc), r≈0.3; solo indicador grueso (`poc-sentinel2.md`) |
| 1 Video de celular | Descartado por condición de automatización completa |
| 10 INEGI WMS «Ortofotos 1:10 000» (público, automático) | **Negativo**: sobre Hermosillo la resolución efectiva servida es ≈6–7 m/px |
| 11 Satellogic EarthView (CC BY 4.0, 1 m, AWS) | **Sin cobertura**: muestras más cercanas a ~160 km al sur (≈27.6°N) |
| 12 Esri World Imagery | **Descartado (legal)**: Esri indica que no puede usarse como entrada directa de extracción automatizada; derivados solo dentro de ArcGIS, no comercial |
| 13 Google Earth/Maps | **Descartado (legal)**: términos prohíben extracción automatizada y derivados; solo visor de KML |
