"""Parámetros y supuestos del cálculo. Todo supuesto vive aquí y se etiqueta en la salida."""

from pathlib import Path

CIUDAD = "Hermosillo"
# bbox (sur, oeste, norte, este) de la mancha urbana: bbox Nominatim de la ciudad ampliado ~2 km.
# Evita consultar el municipio completo (incluye Bahía de Kino) -> consultas mucho más ligeras.
BBOX_CIUDAD = (28.915, -111.150, 29.275, -110.790)
CRS_CALCULO = "EPSG:32612"  # UTM 12N
CRS_GEO = "EPSG:4326"

# Ancho de carril: SUPUESTO configurable (no es una medición). Rango = sensibilidad, no intervalo estadístico.
# NOM-004-SEDATU-2023 (DOF 12/04/2024), tablas 4–7, 52, 58: carriles 2.70–3.00 m
# (vías principales/bulevares),
# hasta 3.30–3.50 m en carril exclusivo de transporte.
# Fuente: issue #5 (ChatGPT), pendiente de calibración de campo.
ANCHO_CARRIL_M = 3.10
RANGO_ANCHO_CARRIL_M = (2.70, 3.50)

# Carriles por sentido por clase de highway cuando OSM no trae `lanes`: SUPUESTO.
CARRILES_POR_SENTIDO = {
    "motorway": 3,
    "trunk": 3,
    "primary": 3,
    "secondary": 2,
    "tertiary": 2,
    "unclassified": 1,
    "residential": 1,
    "living_street": 1,
    "motorway_link": 1,
    "trunk_link": 1,
    "primary_link": 1,
    "secondary_link": 1,
    "tertiary_link": 1,
}
CLASES_INCLUIDAS = frozenset(CARRILES_POR_SENTIDO)

DENSIFICACION_M = 2.0
SEGMENTO_M = 100.0
TOLERANCIA_CRUCE_M = 60.0  # distancia máx. del extremo al nodo de cruce
FUSION_CRUCES_M = 100.0  # cruces del mismo nombre más cercanos que esto se consideran uno
TOLERANCIA_FUSION_M = 30.0  # grupos de nombre equivalente a ≤ esto del corredor se fusionan
UMBRAL_ADMISIBLE = 90  # puntaje mínimo para fusionar variantes de nombre
UMBRAL_COINCIDENCIA = 80  # token_set_ratio mínimo sin advertencia
UMBRAL_EXCLUSION_PCT = 5.0  # advertir si las exclusiones OSM superan este % del bruto
MARGEN_EXCLUSIONES_M = 50.0  # margen del bbox de la consulta de exclusiones
DIF_SENTIDOS_PCT = 10.0  # advertir si las longitudes por sentido difieren más que esto

ESPEJOS_OVERPASS = [
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]
USER_AGENT = "platinus-bacheo/0.1"
TIMEOUT_S = 100
LIMITE_TOTAL_S = 420  # tope total por consulta (todos los espejos/reintentos)
TIMEOUT_EXCLUSIONES_S = 60
LIMITE_EXCLUSIONES_S = 120
INTENTOS_POR_ESPEJO = 1  # rotar espejos rápido; RONDAS_ESPEJOS vueltas completas
RONDAS_ESPEJOS = 2
BACKOFF_S = 1.0
CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "overpass"
CACHE_TTL_S = 7 * 24 * 3600


def supuestos(ancho_carril_m: float | None = None) -> dict:
    """Supuestos vigentes, para etiquetarlos en toda salida."""
    nominal = ANCHO_CARRIL_M if ancho_carril_m is None else ancho_carril_m
    return {
        "ancho_carril_m": nominal,
        "rango_ancho_carril_m": list(RANGO_ANCHO_CARRIL_M),
        "carriles_por_sentido_por_clase": dict(CARRILES_POR_SENTIDO),
        "crs_calculo": CRS_CALCULO,
        "densificacion_m": DENSIFICACION_M,
        "naturaleza": "supuestos configurables, no mediciones; el rango es sensibilidad, no estadístico",
    }
