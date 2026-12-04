# Niveles gratuitos/prueba de imagen VHR comercial (2026-12-04)
V = verificado (petición real o página de términos/registro); I = inferido (sin acceso a la fuente; hosts bloqueados en la sesión).
Criterios: ≤1 m · Hermosillo · 2018+ · descarga gratis · licencia con medición y derivados educativos · API.

| Proveedor | ≤1 m Hermosillo 2018+ | Descarga gratis | Licencia derivados edu. | API |
|---|---|---|---|---|
| Satellogic EarthView (AWS Open Data) | NO (V): STAC 2022-07→12, 1 m, ~5.8 M teselas; 0 en caja 200×130 km de Hermosillo (UTM 12N) | sí, S3 anónimo (V) | CC BY 4.0 (V, registro AWS) | STAC/S3 (V) |
| Vantor Open Data (ex-Maxar) | NO (V): 12 eventos Vantor + 55 Maxar en STAC; 0 intersectan Hermosillo (Huracán Simon oct-2026 = Jalisco/Colima) | sí, S3 (V) | CC BY-NC 4.0 (V): sirve, pero solo por evento | STAC/S3 (V) |
| EOS LandViewer | I: catálogo comercial VHR existe, sin verificar Hermosillo | solo Sentinel/Landsat; VHR = vista previa (V, búsqueda web) | ToS = licencia restringida (V parcial, texto sin leer) | de pago |
| SkyWatch EarthCache | I: agregador, sí hay VHR | I: sin nivel gratis (solo prueba de API/pago por uso) | I: licencia del proveedor original | REST (I) |
| Soar.earth | I: mapas subidos por usuarios, cobertura azarosa | I: depende de cada autor | I: licencia por mapa (muchos CC-BY-NC), sin garantía | I: sin API abierta útil |
| Apollo Mapping | I: muestras de otras zonas | I: muestras puntuales, no Hermosillo | I: muestra = evaluación, no derivados | no |
| SkyFi | I: archivo VHR comercial | I: sin muestras abiertas por AOI; pago por pedido | I: licencia de uso del comprador | REST/MCP (I), de pago |
| Arlula | I: agrega VHR | I: sin nivel gratis para VHR (muestras previas) | I: según proveedor | REST (I), de pago |
| Head Aerospace (Jilin-1) / 21AT (ZY-3) | I: sí hay archivo 0.5–0.75 m / 0.8 m | I: solo catálogo/preview o contacto comercial | I: no educativa abierta | no abierta |

## Conclusión
- Ninguno cumple los 4 criterios a la vez. Los únicos verificados con datos reales (Satellogic, Vantor) están sin cobertura de Hermosillo.
- Satellogic: re-sondear si publican nuevos años (script: ver listado STAC por día, regex zone=12N/region=E_N). Vantor: re-sondear eventos (hoy 0).
- Los 8 restantes son de pago/contacto comercial por AOI o preview; pedir muestra = trámite (prohibido, condición 1).
## Candidato viable / paso del usuario
- Ninguno viable. Único paso opcional de bajo costo: crear cuenta gratuita en EOS LandViewer y comprobar (1 min, sin descargar) si el visor ofrece VHR de Hermosillo ≥2018 con descarga gratis; esperado: solo vista previa. No hacerlo si no hay tiempo.
