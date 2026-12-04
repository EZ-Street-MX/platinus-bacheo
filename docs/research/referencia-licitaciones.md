# Referencia independiente desde licitaciones de obra pública (issue #117) — 2026-12-03

## Acceso a fuentes (probado desde el entorno cloud, sin login ni evasión)
| Host | Resultado |
|---|---|
| www.datos.gob.mx (API CKAN `datastore_search`) | **OK**: único canal útil. Sirve filas de "Contratos y expedientes del sistema histórico de Compranet" 2010-2022 (SABG) |
| repodatos.atdt.gob.mx (CSV completos de datos.gob.mx) | permitido después: el sitio responde 403 Akamai "Access Denied" (el datastore basta) |
| comprasmx / upcp-compranet.buengobierno.gob.mx | 200 pero solo SPA; datos y anexos en upcp-cnetservicios / historico-compranet |
| upcp-cnetservicios.buengobierno.gob.mx (API `whitney/sitiopublico`, anexos `norah`) | permitido después: cada consulta exige token reCAPTCHA v3 (`grc/igrc/xgrc`); sin él 401 "Acceso no permitido" (no se evade). Además cubre ComprasMX (2025+), no el histórico 2010-2022 |
| historico-compranet.buengobierno.gob.mx (expedientes y anexos 2010-2022) | permitido después: certificado emitido por Let's Encrypt YR2 → raíz "ISRG Root YR", ausente del almacén de confianza (ni certifi 2026.11.20); TLS no verificable, no se desactiva la verificación |
| compranet.hacienda.gob.mx, *.hermosillo.gob.mx (www, obras, transparencia) | 502 (el sitio no responde al proxy; probable bloqueo geográfico) |
| boletinoficial / transparencia / sidur / www.sonora.gob.mx | 403 reto Cloudflare (no se evade) |
| consultapublicamx.plataformadetransparencia.org.mx (SIPOT) | captcha (no se evade) |
| www.transparenciapresupuestaria.gob.mx (SRFT, metas en m²) | cadena TLS incompleta del servidor (hoja Let's Encrypt YR2 servida con R10); intermedio no descargable (letsencrypt.org bloqueado) |
| implanhermosillo.gob.mx | OK; solo planes y estados financieros del IMPLAN, sin catálogos de obra |

## Qué se encontró
`scripts/licitaciones_extraer.py` (consulta 9 términos al datastore, ~5,000 contratos con "Hermosillo/Hillo/Hmo"):
84 contratos de pavimentación urbana en Hermosillo (sin carreteras/supervisión/suministros), 37 con tramo
"entre A y B" (`docs/evaluacion/licitaciones_candidatas.csv`), **solo 8 declaran m² en el texto**; ninguno trae
catálogo de conceptos (los anexos están en CompraNet, inaccesible). Bacheo descartado como área total.
Con m² + tramo + vía con resultado del motor: 4. `scripts/licitaciones_cruce.py` recorta la geometría v6/v5 entre
los cruces (vía transversal del índice OSM ∩ calzada bruta, proyectada al eje inicio→fin; difiere ≤ 70 m del km del motor).

| Vía / tramo | Año | Concepto | m² contrato | m² v6 | m² v5 | err v6 | err v5 | ¿Usable? |
|---|---|---|---|---|---|---|---|---|
| Colosio, Solidaridad–Quintero Arce (1.93 km) | 2018 | recarpeteo | 41,366 | 53,364 | 56,996 | **+29 %** | **+38 %** | Sí, con reservas |
| Quiroga, Progreso–Pueblo Grande (1.05 km) | 2018 | carpeta nueva | 28,006 | 11,001 (+12,940 incierto) | 18,265 | −61 % (−15 % con incierto) | −35 % | No: obra posterior a la imagen 2010 |
| F. Serna, Quintero Arce–Quiroga (0.80 km) | 2020 | concreto hidráulico | 18,092 | 9,990 (+10,033 incierto) | 14,586 | −45 % | −19 % | No: concreto, obra posterior |
| F. Serna, Quiroga–Héctor Espino | 2019 | concreto hidráulico | 91,557 | — | — | — | — | No: el tramo sale del corredor OSM (H. Espino a 360 m) |

Otros con m² pero sin resultado del motor: Blvd. Gustavo F. Aguilar (El Chanate), Villas del Mediterráneo–Colosio,
7,500 m² asfalto 2018 (vía creada al embovedar el canal: no existía en 2010); Navarrete 15,111 m² hidráulico sin tramo.

## Advertencias del único registro usable (Colosio)
- Es la **cantidad licitada** del contrato (no finiquito ni medición de obra); puede excluir bocacalles,
  laterales o estacionamientos, o incluir solo carriles de rodamiento. 41,366 / 1,932 m = 21.4 m/m (≈ 2 × 3 carriles
  + acotamientos), coherente con sección completa; el motor da 27.6 m/m (sobreestima o incluye intersecciones).
- Desfase temporal: imagen INEGI 2010 vs obra 2018 (sección sin cambio aparente; no verificado).
- v6 marca esa calzada como `concreto` por etiqueta OSM, pero el contrato es recarpeteo asfáltico (OSM desactualizado).

## v7
Solo `boulevard-colosio` tiene resultado v7: 53,327 m² en el tramo → **+28.9 %** (igual que v6).

## ¿Se puede estimar el error con IC?
**No.** n = 1 registro comparable; un bootstrap con n = 1 no tiene varianza. El registro sugiere sobreestimación
de v6 en bulevares con camellón (+29 %), pero no permite afirmar error del motor. Se necesitaría n ≥ 10–15
registros con catálogo de conceptos ("carpeta asfáltica m²" por tramo) para un IC útil a ±2–4 %.

## Dónde se bloqueó y cómo desbloquear
1. Catálogos de conceptos de los 37 tramos (2º intento, 2026-12-03, hosts ya permitidos): upcp-cnetservicios
   pide reCAPTCHA; historico-compranet falla TLS (raíz ISRG Root YR no confiable aquí). Opción legítima:
   `agente:claude-local` abre los expedientes en navegador (por `codigo_expediente` del CSV) y guarda los PDF.
2. CSV completo del histórico: añadir repodatos.atdt.gob.mx (hoy se usa el datastore, que basta).
3. Municipio (licitaciones_publicas.aspx, obras.hermosillo.gob.mx): 502 desde EE. UU. → tarea `agente:claude-local`
   (descarga desde México de los PDF de catálogo de los contratos listados en `licitaciones_candidatas.csv`).
4. SRFT (metas m² de obras con recursos federales): falta el intermedio TLS YR2.
