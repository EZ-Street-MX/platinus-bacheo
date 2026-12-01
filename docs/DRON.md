# Ortofotos propias con dron y OpenDroneMap

## Antes de volar

1. Identifica el peso máximo al despegue, la categoría y los requisitos de registro, piloto, seguro y
   autorización aplicables a tu operación. Para un levantamiento empresarial consulta los requisitos de uso
   comercial de la [NOM-107-SCT3-2019](https://www.dof.gob.mx/nota_detalle.php?codigo=5578813&fecha=14/11/2019)
   y confirma vigencia y permisos con [AFAC](https://www.gob.mx/afac).
2. Verifica el espacio aéreo, restricciones locales, aeródromos, helipuertos y terreno de cada tramo. La NOM
   contempla un máximo general de 122 m y, en numerales aplicables, 457 m horizontales respecto al piloto
   y límites menores en zonas especiales; consulta el numeral específico. Mantén línea de vista directa y
   confirma que puedes operar sin sobrevolar personas o tráfico y sin invadir zonas restringidas.
3. Mide la cobertura útil durante un vuelo de prueba. Para ortofoto subdecimétrica, registra la resolución
   real del TIFF y conserva puntos de control independientes. Un GSD de 5 cm por sí solo no garantiza error
   posicional ni precisión de superficie de 5 cm. Documenta fecha, operador, equipo, licencia y área cubierta.

## Generar la guía de vuelo

Se requiere el índice OSM local. Reúne distancia focal real y ancho del sensor en mm, y ancho/alto del
modo de fotografía en px. Ajusta el margen al ancho de la vialidad y el tramo a la visibilidad,
terreno, baterías y permisos. Sustituye las variables por las fichas y mediciones de tu equipo:

```sh
python -m scripts.plan_vuelo "Bulevar Solidaridad" data/plan-solidaridad \
  --focal-mm "$DRON_FOCAL_MM" --sensor-ancho-mm "$DRON_SENSOR_MM" \
  --foto-ancho-px "$DRON_PX_ANCHO" --foto-alto-px "$DRON_PX_ALTO" \
  --margen-m "$DRON_MARGEN_M" --velocidad-m-s "$DRON_VEL_M_S" --bateria-min "$DRON_BATERIA_MIN" \
  --gsd-cm 5
```

Abre `plan.kml` o `plan.geojson` como capa de referencia en una app que admita esos formatos.
Los archivos describen zonas y recorridos orientativos; no programan disparos, altura sobre terreno dinámico
ni un vuelo ejecutable. Configura el plan de captura y revisa la vista previa en la app específica de tu dron.
Usa cámara nadir y traslapes frontal 75 % y lateral 65 %. Calcula la separación máxima entre disparos y
la velocidad compatible con el intervalo mínimo real de tu cámara. Reubica al piloto entre tramos cuando sea necesario.

- Altura AGL en terreno plano: GSD (m/px) × ancho (px) × focal (mm) / ancho de sensor (mm).
- Huella de cada foto: ancho/alto de la imagen (px) × GSD. Paso frontal máximo: 25 % del largo de huella.
  Paso lateral máximo: 35 % del ancho de huella.
- Tiempo por km: 1000 × minutos planificados / longitud del corredor en m. Añade traslados,
  despegues, ascensos, aterrizajes, giros y pausas según mediciones propias. Baterías estimadas por
  tramo: techo(minutos / (0,8 × autonomía útil declarada)); el plan usa esa reserva solo como supuesto.
- Costo por km: 1000 × (horas de personal × tarifa + transporte + baterías + permisos + procesamiento)
  / longitud en m. Introduce costos locales. El software de procesamiento no exige una suscripción.

## Procesar y cargar

1. Instala Docker en la computadora que hará el procesamiento. Guarda las fotos originales con EXIF en
   `data/vuelo/images/`. Usa [OpenDroneMap](https://www.opendronemap.org/odm/) (AGPL) localmente.
   Si necesitas reproducibilidad, registra el digest de la imagen y pásalo con `--imagen-odm`.
2. Ejecuta `python -m scripts.dron_a_ortofoto data/vuelo data/vuelo-utm.tif --gsd-cm 5`.
   El script ejecuta el contenedor oficial, reproyecta el RGB a EPSG:32612 y produce un GeoTIFF COG.
   Si ODM ya terminó, `--solo-convertir` reutiliza su TIFF.
3. Carga el archivo en PLATINUS con fuente «dron propio», licencia «propia» y fecha de captura.
   Alternativamente pasa `--platinus http://127.0.0.1:8000 --fecha AAAA-MM-DD`; si hay contraseña,
   usa `PLATINUS_PASSWORD` en el entorno, fuera del repositorio. Para un servidor remoto, usa HTTPS.
   Si un TIFF excede el límite de subida, divide el mosaico y carga las teselas.
4. Revisa CRS, tamaño de píxel, huecos y control de campo antes de hacer afirmaciones de superficie.

Se comprobó reproyección y COG con un GeoTIFF sintético. El comando Docker no se ejecutó en Codex Cloud
porque el socket de Docker denegó acceso; la reconstrucción fotogramétrica queda por verificar en la computadora de vuelo.
