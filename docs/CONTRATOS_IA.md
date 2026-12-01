# Contratos — Medición por visión computacional (Etapa 3)

Objetivo: la superficie reportada como **medida** proviene de píxeles de una ortofoto georreferenciada con licencia
documentada. El modelo por carriles × ancho queda solo como **estimación cartográfica**, separada y etiquetada.

## Flujo
```
nombre ─► corredor (OSM: índice local)          platinus/indice.py      [Codex #7]
        ─► zona de análisis = ejes ⊕ buffer       platinus/corridor.py    [existente]
        ─► ráster recortado UTM 12N + teselas     platinus/raster.py      [Codex #8]
        ─► máscara multiclase por tesela          platinus/segmentacion.py[Claude]
        ─► mosaico de probabilidades → polígonos  platinus/vectorizar.py  [Codex #9]
        ─► áreas por clase, sin duplicados        platinus/medicion.py    [Claude]
        ─► API / mapa / Excel                     api.py, web/, export.py [Codex #10 + Claude]
```

## Clases (uint8)
`0 desconocido` (sombra, vehículo, fuera de imagen) · `1 asfalto` · `2 concreto` · `3 banqueta/peatonal` ·
`4 camellón/isleta no pavimentada` · `5 vegetación` · `6 otro (suelo, techo, terreno)`.
Asfalto medido = clase 1 únicamente. Desconocido nunca se reporta como 0 ni como asfalto: se reporta aparte.

## Interfaces (Python, firmas estables)
```python
# platinus/indice.py  (#7)
def construir(bbox: tuple[float,float,float,float], destino: Path) -> dict  # metadatos: fecha snapshot, n vías
def buscar(nombre: str, *, ruta: Path | None = None) -> dict
#   -> mismo formato que overpass.fetch(corridor.consulta(...)): {"elements":[...], "_platinus": {...}}
#   para que corridor.identificar(nombre, fetch=...) funcione sin cambios.

# platinus/raster.py  (#8)
@dataclass
class Ortofoto: ruta: Path; crs: str; gsd_m: float; fecha: str | None; fuente: str; licencia: str
def abrir(ruta: Path, *, fuente: str, licencia: str, fecha: str | None = None) -> Ortofoto   # valida georreferencia
def recortar(orto: Ortofoto, zona_utm: BaseGeometry, destino: Path) -> Path   # GeoTIFF EPSG:32612, nodata fuera
def teselas(ruta: Path, tam_px: int = 512, solape_px: int = 64) -> Iterator[Tesela]  # Tesela: ventana, transform, array (H,W,C)
def mosaico(probs: Iterable[tuple[Tesela, np.ndarray]], ruta_ref: Path, destino: Path) -> Path  # (K,H,W) float32, promedio en solapes

# platinus/segmentacion.py  (Claude)
class Segmentador(Protocol):
    nombre: str; version: str
    def predecir(self, rgb: np.ndarray, prior: np.ndarray | None) -> np.ndarray  # (K,H,W) probabilidades, K=7
# prior = máscara (H,W) uint8 rasterizada del corredor OSM (1 dentro de calzada probable)

# platinus/vectorizar.py  (#9)
def a_poligonos(clases: np.ndarray, transform, *, gsd_m: float, area_min_m2: float = 2.0) -> dict[int, BaseGeometry]
#   UTM; simplify ≤ gsd_m; sin astillas; make_valid
def deduplicar(por_vialidad: list[dict[int, BaseGeometry]]) -> tuple[list[dict[int, BaseGeometry]], list[float]]
#   asigna área compartida a la primera vialidad; devuelve (geometrías, compartida_m2 cedida por cada vialidad)

# platinus/medicion.py  (Claude)
def medir(nombre: str, orto: Ortofoto, segmentador: Segmentador) -> dict
#   -> {asfalto_m2, concreto_m2, desconocido_m2, excluidas_m2{banqueta,camellon,vegetacion,otro},
#       cobertura_imagen_pct, geometria_asfalto (GeoJSON WGS84), fuente_imagen, fecha_imagen, gsd_m, modelo, version}
```

## Detalles fijados por la implementación de Claude (segmentacion.py / medicion.py)
- `Tesela` expone `.array` (H,W,C uint8 RGB) y `.transform` (Affine de la ventana); `recortar` usa **nodata = 0** en RGB.
- `medir` agrega `fuera_de_imagen_m2`, `licencia_imagen`, `banderas`, `advertencias`, `tipo: "medicion_imagen"`.
- Prueba de integración lista: `tests/test_medicion.py` (se activa sola cuando existan `raster` y `vectorizar`).

## Reglas
- Todo en EPSG:32612 para medir; GeoJSON WGS84 solo para salida.
- Sin descargas de imágenes cuya licencia no permita procesamiento automatizado (ver issue #4).
- Pruebas con **ráster sintético georreferenciado** de geometría conocida (área exacta calculable).
- Metadatos obligatorios en cada resultado: fuente, licencia, fecha, GSD, modelo y versión.
