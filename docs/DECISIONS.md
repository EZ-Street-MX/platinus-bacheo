# Registro de decisiones (ADR breve)

| # | Fecha | Decisión | Motivo | Agente |
|---|-------|----------|--------|--------|
| 1 | 2026-12-01 | RTK edición OSS (Apache-2.0), compilada desde tag fijado vía cargo | Descargas de GitHub Releases bloqueadas en la red cloud; evitar motor BUSL | claude |
| 2 | 2026-12-01 | Context7 vía CLI `ctx7` + caché (`scripts/docs.sh`), sin MCP | Cero tokens de definiciones de herramientas, caché local, usable por Codex/ChatGPT | claude |
| 3 | 2026-12-01 | Context Mode no instalado | Requiere Node ≥24.15 (entorno: 22), redundante con RTK, licencia Elastic-2.0 | claude |
| 4 | 2026-12-01 | Superpowers: solo 3 skills copiadas (debugging, TDD, verificación), sin plugin | El plugin inyecta contexto en cada sesión y promueve subagentes | claude |
| 5 | 2026-12-01 | Anthropic Skills: solo `frontend-design` y `webapp-testing` copiadas | El resto ya está disponible o no aplica | claude |
| 6 | 2026-12-01 | CRS de cálculo EPSG:32612 | Hermosillo está en UTM zona 12N | claude |
| 7 | 2026-12-01 | Arquitectura: motor Python (`platinus/`: shapely 2 + pyproj, sin GeoPandas) + API FastAPI + frontend estático Leaflet sin build; despliegue en 1 contenedor Docker | Precisión geométrica en Python, mínimo de dependencias, sin costo, móvil-compatible, fácil de publicar | claude |
| 8 | 2026-12-01 | Overpass con espejos (private.coffee, kumi, mail.ru, overpass-api.de) + caché en disco | overpass-api.de rechaza conexiones desde la nube | claude |
| 9 | 2026-12-01 | Ancho v1 = width OSM ó lanes×ancho_carril (supuesto 3.25 m, rango 3.00–3.50) con confianza categórica | OSM Hermosillo tiene `lanes` pero no `width`; sin inventar precisión | claude |
| 10 | 2026-12-01 | Enrutamiento de modelos: sesión principal Sonnet; subagentes explorador(Haiku)/desarrollador(Sonnet)/revisor(Sonnet)/arquitecto(Opus) | Política de costo del usuario | claude |
| 11 | 2026-12-01 | Exclusiones OSM opcionales (por defecto apagadas); consulta acotada a bbox urbano; lote tolerante a fallos | Overpass lento/timeout; en Solidaridad las exclusiones OSM aportaron 81 m² (camellón ya excluido por geometría) | claude |
| 12 | 2026-12-01 | Índice SQLite local con reemplazo atómico y fallback a Overpass cuando falta | Permite búsquedas offline y conserva el índice anterior si falla la actualización | codex |
## Medición por ortofoto (#10)
La API recibe GeoTIFF y metadatos mediante multipart y genera un identificador independiente del nombre
del archivo. Solo publica ortofotos que el módulo de ráster valida. El Excel de comparación conserva
hojas separadas para la medición por imagen y la estimación cartográfica.
## Presupuesto de bacheo (#2)
El plazo total se redondea una vez sobre el área total. Las cuadrillas pueden continuar en otra vialidad el mismo día. Las tarifas por tonelada y por metro cuadrado dan dos costos alternativos.

## Proyectos y reporte (#25)

SQLite conserva una instantánea por guardado y registra la restauración como una versión nueva. Los cambios se
comparan por modalidad y por vialidad, sin sumar medición y estimación. ReportLab (BSD) genera tablas paginadas
en PDF directamente en Python. pypdf se usa solo en pruebas para verificar el contenido.

## Segmentación ONNX (#27)

El modelo exporta logits con forma dinámica NCHW. El manifiesto ONNX identifica el esquema de etiquetas.
OpenEarthMap aporta clases de cobertura y vialidad, con separación experimental de pavimentos por el método clásico.
## Anotación de ortofotos (#28)
Las teselas se generan al vuelo desde los GeoTIFF ya cargados. Las anotaciones se guardan como GeoJSON WGS84
con la clase del contrato; Leaflet.draw (MIT) permite editar los polígonos.
## Exclusiones OSM locales (#29)
El constructor guarda polígonos UTM como WKB y usa un R-tree para filtrar por extensión. Los índices previos
siguen resolviendo nombres y se reconstruyen para activar exclusiones en modo local.

## Lotes en proceso (#30)

La preparación por vialidad corre en procesos. La asignación de áreas se finaliza en orden de entrada.
Los trabajos son temporales y la cancelación descarta las tareas pendientes y los resultados tardíos.
## Transferencia de aprendizaje para vialidades (#34)

Se añade un codificador ResNet-18 con pesos ImageNet locales, congelado durante el ajuste del decodificador.
La evaluación reserva ciudades completas. El clásico sigue como predeterminado hasta validar la medición
con etiquetas locales y superficies diferenciadas.

## Correcciones de superficie (#42)

Las operaciones se aplican en orden sobre una instantánea automática. Las áreas se recalculan en UTM
y los solapes se asignan por orden de vialidad. La comparación reporta pavimento total; el presupuesto
sigue usando la superficie de asfalto, hasta que se confirme un cambio de base.

## Caché de mediciones y acceso móvil (#46)

El caché guarda los resultados y sus polígonos UTM bajo `PLATINUS_DATA_DIR/cache-mediciones`.
La clave incluye vialidad, firma de archivos de imagen (incluidos GeoTIFF y VRT de `{id}_teselas/`) e índice, modelo, versión, `CACHE_VERSION`
y hash de las constantes de `config` (SEG_*, ANCHO_*, PRIOR_*, etc.).
Las exclusiones OSM en vivo (`fetch=None`) quedan congeladas hasta el TTL de 7 días (decisión consciente).
Las correcciones se calculan y cachean aparte, con la secuencia completa de operaciones en la clave.
Las entradas caducan a los siete días y se limita el espacio por tipo de resultado.

## Decisiones 2026-12-01 (cierre de sesión)
| # | Fecha | Decisión | Motivo | Agente |
|---|---|---|---|---|
| 20 | 2026-12-01 | Condición de automatización completa: núcleo = medición por imagen abierta + estimado con intervalo empírico; modo híbrido (puntos de control) solo opcional | Decisión del usuario; PoC de fuentes automáticas | claude |
| 21 | 2026-12-01 | Inferencia bajo oclusiones solo con evidencia bilateral de la misma calzada; sin interpolar a través de cruces/islas/cambios de carriles | Revisión de ChatGPT (#109): FP inferido 23→0 m² en el banco | claude |
| 22 | 2026-12-01 | Intervalo del estimado: factor superior ≥ 1.98 mientras haya < 3 tramos medidos | n=1 tramo con verdad de imagen (−49.6 %) | claude |
| 23 | 2026-12-01 | Fuente prioritaria siguiente: ortofotos INEGI 1:10 000 (1 m, ≈2010), descarga automática y legal | +2.5 % vs OAM 6.5 cm en Periférico Sur (IoU 0.74) | claude |
| 24 | 2026-12-01 | Descartados: video/captura manual (usuario), Esri/Google (términos), SAR/EarthView/KartaView (sin cobertura), Sentinel-2/huellas/GPS (precisión insuficiente) | Pruebas de concepto en `docs/research/` | claude |
| 25 | 2026-12-01 | Auditoría INEGI 1 m (Periférico Sur, 62 235 m² medidos): ~30 % del polígono no es asfalto (color: suelo 13.7 %, claro 14.6 % incl. ~5 % vehículos, veg. 2.3 %); 37/56 lados de transecto (cada 50 m) saturan la cota `ancho OSM/2+MARGEN_COTA_M` (bordes rectos). Causa: con `concreto_no_separable` el segmentador marca como asfalto todo píxel con S<0.25 (99 % del suelo pasa) y solo la cota lo limita. Especificación para `desarrollador` abajo | Transectos y clasificación por color reproducibles (scripts de auditoría, sin verdad de campo) | claude (arquitecto) |

### Especificación #25 (para `desarrollador`; orden de prioridad)
1. `segmentacion.py` (rama `concreto_no_separable`): no usar `pav_oscuro = candidato`. Asfalto = candidato ∩ (V ≤ mediana_V(prior) + k·MAD) ∩ (rn−bn ≤ ref_prior + `SEG_CROMA_RB_TOL`); el resto → OTRO. Referencia en el núcleo del prior (±ancho nominal/2 del eje). En INEGI 2010: asfalto V≈0.29 y r−b<0; suelo V≈0.45 y r−b>0.02. Impacto estimado en Periférico Sur: −10 000 a −16 000 m² (a ≈46–52 k).
2. `contexto.reconstruir`: lados con `w_vis ≥ cota−0.1` (saturados) no son "medido": su franja va a `incierto` + bandera `cota_saturada` con % de estaciones. Hoy cuentan como directo aunque su estado sea 1/2.
3. Parámetros en píxeles → metros con `px = max(min_px, impar(round(m/gsd)))`: `SEG_MEDIANA_PX`(5→0.3 m), `SEG_MODA_PX`(3→0.2 m), `SEG_VENTANA_TEXTURA_PX`(5→0.35 m, mín. 3), `SOMBRA_MIN_PX`(20→1 m², mín. 2 px); en metros con piso por GSD: `SONDA_BORDE_M`=max(0.5,1.5·gsd), `TOLERANCIA_ANCHO_M`=max(1.0,1.5·gsd), apertura `buffer(∓0.15)`→max(0.15,0.5·gsd), `CTX_MARGEN_EXCLUSION_M`/`CTX_IDENTIDAD_CONTACTO_M`=max(0.3,gsd). A 1 m un camellón < ~3 m no es resoluble: marcar incierto, no asfalto. Probar con test de GSD 1 m sintético + rerun Periférico Sur (comparar con OAM en zona común).


| 26 | 2026-12-01 | #118: Detectar tramos sin respaldo de imagen histórica por cobertura y fracción visible en franjas de 25 × 6 m. Indicar posible cambio sin fechar la obra. | criterio de revisión (heurística) | codex |

## Decisiones 2026-12-03 (panel y cadena v3→v7)
- Resultado oficial = rango entre motores (inferior v7, superior v5) + incierto aparte: `docs/research/panel-decision.md`.
- No ajustar umbrales del motor contra Mapillary/OAM (sobreajuste; MAE en piso de ruido de la referencia).
- `vias_nuevas` (#148, Codex): tramo `sin_evidencia_calzada` si ancho < 2.5 m o máx < 3 m; `muy_baja` si (máx−mín)/est > 1.5.
  Heurísticas de presentación (no calibradas): solo controlan qué se muestra como estimado reciente, nunca el medido.
- UperNet/SAM2 fuera del motor mientras sean la única referencia independiente (ref OAM).

## Decisiones 2026-12-03 (tarde)
- v8: asfalto saturado dentro del semiancho (+1 m) de otra vía OSM → excluido (es de la otra vía); nunca promueve a medido.
- Total oficial de las 51 vías = unión geométrica (sin doble conteo en cruces y calzadas compartidas), no la suma por vía.
- Ciudad completa en pausa por instrucción del usuario: prioridad a las 51 vías.
- v9 (límite de manzana MGN, X=5 m sin fuente) queda EXPERIMENTAL como `v9x` (carpeta y rango_m2_v9x.csv): precisión 2/2 (IC95 34–100 %),
  recall 6 % de frontales; −1.3 % del medido. El motor oficial sigue siendo v8. Bandera PLATINUS_LIMITE_MANZANA apagada.
- SWIR S2 (B11/B12, 20 m) contra incierto saturado: prueba indeterminada (1 px puro de suelo); v10x NO implementado. docs/research/swir-incierto.md.
- v10x (continuidad, `PLATINUS_CONTINUIDAD`, apagada): las franjas transversales grises son `cota_saturada` (98 %), no `interrupcion_artificial`;
  franja <= 40 m entre medidos de la misma calzada con semianchos +-1.5 m, sin cruce/otra vía/camellón/concreto -> `inferido` (puente lineal).
  51 vías: +22,267 m² incierto->inferido (-2.0 % del incierto). Resultados en `v10x`; v8 sigue oficial. `docs/research/continuidad-franjas.md`.
- v10x2 (continuidad por lado, ancho menor si dif. 1.5-4 m, cadena saturada <= 40 m, borde de imagen fiable): +97,219 m² incierto->inferido en 51 vías (-8.9 % del incierto); riesgo de sobre-relleno heredado de vecinos v8 (Mazatán). v8 sigue oficial.
- v10x3 (puente recortado por manzana MGN, margen 0.5 m): +77,583 m² incierto->inferido en 51 vías (v10x2 +97,219); sobre-relleno en Mazatán reducido, no eliminado (la manzana queda más allá de la calzada). v8 oficial.
- v10x4 (puente <= mediana del semiancho medido ±150 m, min 20 m medidos): +69,450 m² a inferido en 51 vías (v10x3 +77,583). Mazatán sin cambio: el exceso es del medido v8, no del puente. v8 oficial.
- v11x (`PLATINUS_REF_AXIAL`, apagada; v10x4 + borde por cambio de material vs referencia axial local, K=3 fijado a priori): 51 vías 4,071,850 m² medido+inferido (v10x4 4,288,687; v8 4,220,486), incierto 698,715 (−31 %). Mapillary eval MAE 4.66→4.42 m, ajuste 6.75→6.87; PRUEBA licitaciones MAE 46.6→44.3 %; Mazatán sigue ≈12.7 m vs ≈8 m visibles. Mejora marginal, no consistente; v8 oficial. `docs/research/medido-frontales.md`.
