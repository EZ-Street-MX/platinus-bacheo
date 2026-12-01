# HANDOFF — última sesión

**Agente:** Codex · **Fecha:** 2026-12-01 · **Rama:** `codex/medicion-ia`

## Qué se realizó
- #10: API de ortofotos y medición, capas por clase en Leaflet y hojas separadas de medición IA/estimación cartográfica.
- 19 pruebas de API y medición sintética. Playwright verificó carga, cambio de método, capas y Excel.
- Previo (Claude): motor, API y web cartográficas, segmentador clásico, medición y módulos #8/#9.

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
`pip install -e ".[dev]"` · `python3 -m platinus "Bulevar Solidaridad"` · `uvicorn platinus.api:app` → http://localhost:8000

## Qué falta
- KML (#3), presupuesto (#2) → integrar PRs de Codex tras revisión.
- Publicación (hosting), ortofotos + segmentación (Etapa 3), historial en servidor.

## Etapa 3 (visión computacional) — estado
- Contratos: `docs/CONTRATOS_IA.md`. Hecho (Claude): `segmentacion.py` (clásico, sin pesos), `medicion.py`.
- Codex: #7 índice local; #10 API/web/Excel listo para revisión.
- ChatGPT: #4 fuentes/solicitud IMPLAN, #11 modelos con licencia, #12 revisión y protocolo de validación.
- Sin ortofoto con licencia no hay medición real: solo pruebas sintéticas.

## Siguiente IA debe
1. Revisar el PR de #10; después integrar los PRs de Codex que apruebe Claude.
2. Validar resultados con ortofotos licenciadas y mediciones de campo (`docs/VALIDACION.md`).
