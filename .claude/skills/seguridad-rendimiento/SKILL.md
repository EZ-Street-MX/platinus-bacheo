---
name: seguridad-rendimiento
description: Seguridad (credenciales, entradas, dependencias, licencias de datos) y rendimiento (perfilado, memoria, caché, índices espaciales). Usar al manejar secretos, APIs externas, entradas de usuario, dependencias o cuando algo sea lento.
---

# Seguridad y rendimiento

## Seguridad
- Secretos solo en variables de entorno / secretos del entorno; nunca en git ni en logs. `.env` está ignorado.
- Validar y normalizar el nombre de vialidad (longitud, caracteres) antes de construir consultas Overpass; escapar regex.
- Timeouts y reintentos con backoff en toda llamada de red; límites de tasa de cada API.
- Dependencias: fijar versiones, revisar licencia y mantenimiento antes de añadir; `pip-audit` periódico.
- Leer archivos descargados con `python -I`; no ejecutar código de terceros sin revisarlo.
- Respetar licencias de datos (ODbL para OSM: atribución "© OpenStreetMap contributors").

## Rendimiento
- Medir antes de optimizar: `python -m cProfile -s cumtime`, `time`.
- Índices espaciales, recorte temprano, lectura por ventanas de rásters, procesamiento por tramos.
- Caché en disco de consultas y resultados intermedios (clave = hash de parámetros).
- Evitar copiar GeoDataFrames grandes; usar Parquet para intermedios.
