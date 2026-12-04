# Imagen académica/archivo (≥2015, ≤1 m) sobre Hermosillo — 2026-12-04
Peticiones reales desde la nube. **Resultado: nada viable; 0 muestras descargadas** (no hay candidato; `data/recientes/` sin crear).

## Zenodo (API, `q=` Hermosillo/Sonora × orthomosaic|UAV|drone|aerial imagery)
- 1 558–30 105 aciertos por texto libre, pero los 8 primeros de cada consulta son ruido (Hermosillo = apellido de autor, nudibranquios;
  ortomosaicos de Hawái, Groenlandia, Filipinas, Argentina). Ninguno cubre Hermosillo.
- Únicos registros de Hermosillo: `Walkability Hermosillo` (14291451, 2024, CC-BY, xlsx de conteos peatonales) y encuesta de
  caminabilidad (23985191, 2026, CSV). Útiles como dato urbano, **no** imagen (0 ráster, 0 m²).
- `Sonora AND (orthomosaic|ortomosaico|UAV)`: 1 acierto irrelevante (comunidades de práctica universitarias).
## figshare (api.figshare.com/v2/articles/search)
- "Hermosillo", "Hermosillo Sonora", "Hermosillo satellite": solo biomedicina/química/cocciodioidomicosis (Sonora, 2025, sin imagen).
## Hugging Face / GitHub (API)
- HF: `aerial mexico`=0; `sonora`=2 (corpus de texto); `orthophoto`= solo ortofotos de Francia (licencia Etalab, fuera de área).
- GitHub (api.github.com): `Hermosillo` + segmentation/orthomosaic/drone dataset/road dataset = **0 repos**. No hay dataset de
  segmentación urbana de Hermosillo (por tanto tampoco se pudo verificar licencia Google/Bing/Esri).
## UNISON / Colegio de Sonora / CIAD / ITSON / UNAM
- `repositorioinstitucional.uson.mx/discover` → 404 (ruta de búsqueda distinta/no accesible anónimamente); `epistemus.unison.mx`
  no resuelve (host no permitido). Sin poder consultar tesis directas.
- Búsqueda web: solo hay referencia a *Epistemus* 2018 vol. 12 n.º 24, "Modelo digital del campus Universidad de Sonora por
  fotogrametría con drones" (artículo, ~1 campus, sin dataset enlazado, resolución/licencia no verificadas) y un ortomosaico UAV
  de El Soldado, Guaymas (B2FIND, intermareal; ≠ Hermosillo, 0 de las 51 vías).
## INEGI fototeca
- `inegi.org.mx/app/geo2/fotoaerea/` → 404. Según material oficial INEGI (Cátedra INEGI) cesó su flota aérea a finales de 2010: no hay
  fotografía aérea vertical propia posterior; el acervo es analógico y se entrega por "reproducción" (solicitud → prohibida, cond. 1).
## Conclusión
Cobertura sobre las 51 vías: 0 %. Ningún hallazgo con ≤1 m + fecha ≥2015 + licencia abierta + descarga automática.
Confirma panel-imagenes.md; base sigue INEGI 2010 con incertidumbre. Pendiente opcional: permitir `epistemus.unison.mx` y probar
el buscador DSpace de UNISON (esperado: sin datos ráster publicados).
