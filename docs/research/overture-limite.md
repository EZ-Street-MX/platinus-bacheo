# Overture Maps buildings como límite físico (prueba prefijada)

Fecha de definición: 2026-12-03, antes de ejecutar. Hipótesis: las huellas Overture (OSM + Microsoft + Google, release más
reciente 2026-11-18.0, tema `buildings`, S3 anónimo `overturemaps-us-west-2`) detectan construcción posterior a 2019 que el
MDS INEGI 2017-19 no ve.

## Prueba
- Universo: las 51 vías de `data/resultados/v8/*.json` (geometrías `medido` e `inferido`, WGS84 a EPSG:32612).
- Métrica: m² de medido+inferido v8 dentro de una huella o a menos de 1.0 m de ella (`limite_mds.MARGEN_M`), por vía y total.
  Se separan huellas previas (ya usadas por el motor: OSM `techos` + MS `ms_hermosillo.geojson`) de nuevas
  (huella Overture que no intersecta ninguna previa). Solo lo atribuible a nuevas cuenta para el umbral.
- Umbral: m² en nuevas / m² medido+inferido total < 0.5 % cierra la línea (resultado negativo). >= 0.5 %: proponer límite
  opcional `PLATINUS_OVERTURE_LIMITE` (apagado por defecto) con prueba unitaria.
- Nunca se promueve nada a `medido`. Sin LLMs; datos fuera de git. Script: `scripts/overture_limite.py`;
  CSV: `docs/evaluacion/overture_limite_v8.csv`.

## Resultados
Ejecutado 2026-12-03, release 2026-11-18.0 (350,136 huellas en el bbox de las 51 vías: Google 210,667; Microsoft 134,050;
OSM 5,419). Previas del motor: 207,679; nuevas Overture: 146,397.

| Concepto | m² | % de medido+inferido (4,309,001) |
|---|---|---|
| En huella previa (OSM/MS) +1.0 m | 32,456 | 0.75 |
| En cualquier huella Overture +1.0 m | 53,782 | 1.25 |
| **Solo en huellas nuevas** | **15,441** | **0.358** (0.361 % del medido solo, 4,274,511) |

Máximos por vía (nuevas): General Reyes 1,119; Mendoza 1,077; Garmendia 1,003; Solidaridad 956; General Piña 879. Detalle: CSV.

**Conclusión: 0.36 % < 0.5 %. Línea cerrada (resultado negativo); no se integra `PLATINUS_OVERTURE_LIMITE`.**
Salvedades: huellas Google/MS son ML sobre imagen (pueden incluir falsos positivos en techos/sombras), y los 32,456 m² en
previas muestran que v8 aún tiene solape con huellas ya conocidas (vale revisar aparte, no es de esta prueba).
