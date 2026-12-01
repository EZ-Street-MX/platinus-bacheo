---
name: diseno-interfaces
description: Diseño de interfaces profesionales para PLATINUS (búsqueda de vialidad, mapa, tabla de resultados, reporte). Usar al crear o modificar UI web, mapas o reportes. Para dirección estética detallada cargar también frontend-design.
---

# Diseño de interfaces — PLATINUS

- Flujo principal: campo de búsqueda (nombre de vialidad, autocompletado con candidatos) → mapa con tramos coloreados por tipo de superficie → tabla de resultados → exportar (CSV/XLSX/PDF).
- Mapa: Leaflet o MapLibre con capas: eje, polígono asfáltico, exclusiones (camellón, banqueta, concreto) con leyenda clara.
- Mostrar siempre fuente y fecha de cada dato y banderas de incertidumbre; nunca cifras sin origen.
- Unidades explícitas (m, m²), separador de miles, 2 decimales.
- Accesible: contraste AA, navegación con teclado, responsive (≥ 360 px).
- Sin frameworks pesados si no se necesitan; componentes reutilizables.
- Verificar visualmente con Playwright (skill `webapp-testing`), capturas a `deviceScaleFactor: 1` para revisión interna.
