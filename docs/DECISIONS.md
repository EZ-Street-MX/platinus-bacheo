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

## Conjuntos de ortofotos (#43)

El servidor arma un VRT UTM con la resolución más gruesa del conjunto y conserva las teselas originales.
Puede recibir un ZIP (máximo descomprimido configurable con `PLATINUS_MAX_MOSAICO_BYTES`) o archivos
múltiples. Un `metadatos.json` opcional en la raíz del ZIP acepta
`{"cuadrante/a.tif":{"fecha":"2026-12-01","fuente":"Vuelo norte"}}`; si falta una entrada, usa los datos
del formulario. Los huecos no aportan cobertura y la fecha mínima–máxima se exporta en Excel/PDF.
