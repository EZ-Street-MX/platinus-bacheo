# HANDOFF — última sesión

**Agente:** Codex · **Fecha:** 2026-12-01 · **Rama:** `codex/indice-local`

## Qué se realizó
- Motor y web inicial con OSM. Implementados raster y vectorización en #8/#9.
- #7 implementado. El motor usa SQLite cuando hay índice local y Overpass cuando falta. 27 pruebas específicas y Ruff limpios. PBF Sonora: 18 277 vías, construcción en 5,826 s, medianas entre 3,38 y 7,07 ms para las nueve vialidades de abajo.

## Resultados reales (OSM, 2026-12-01; anchos = supuesto NOM-004, sin validar)
| Vialidad (nombre OSM) | Corredor m | Neta asfalto m² | No confirmado m² | Concreto m² |
|---|---|---|---|---|
| Boulevard Solidaridad | 20,053 | 501,112 | 16,209 | 0 |
| Boulevard Luis Donaldo Colosio Murrieta | 9,802 | 13,666 | 10,045 | 154,132 |
| Navarrete (+ Boulevard Juan Navarrete) | 5,915 | 0 | 73,334 | 0 |
| Boulevard José María Morelos Norte | 5,415 | 59,742 | 75,222 | 0 |
| Abelardo L Rodriguez (3 variantes) | 1,856 | 34,070 | 193 | 0 |
| Boulevard Jesús García Morales | 5,951 | 0 | 109,678 | 0 |
| Agustín de Vildósola | 3,214 | 45,903 | 0 | 0 |
| Boulevard Doctor Antonio Quiroga | 15,196 | 89,176 | 172,578 | 28,365 |
| Bulevard Eusebio Kino | 1,810 (solo un sentido en OSM: incompleto) | 0 | 0 | 22,442 |
"No confirmado" = OSM sin `surface=asphalt`; requiere ortofoto o confirmación de la empresa.

## Cómo ejecutar
- `pip install -e ".[dev]"` · `python -m platinus "Bulevar Solidaridad"` · `uvicorn platinus.api:app`.
- Actualizar el índice con `python -m scripts.build_index` (Overpass en 16 teselas, con caché).
- Con un PBF de Geofabrik disponible, instalar `osmium>=4` en el entorno del constructor y ejecutar `python -m scripts.build_index --pbf <ruta>`. Repetir semanalmente con el extracto actualizado. El índice queda en `data/indice_hermosillo.sqlite`.

## Pendientes y limitaciones
- Claude revisa e integra #7, #10, #2 y #3.
- Anchos de OSM/NOM-004 sin validar. Calibrar con `docs/VALIDACION.md`; para medir áreas reales falta ortofoto con licencia (#4).
- Contratos en `docs/CONTRATOS_IA.md`. Modelos con licencia (#11), protocolo de validación (#12), despliegue e historial en servidor pendientes.
