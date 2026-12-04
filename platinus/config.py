"""Parámetros y supuestos del cálculo. Todo supuesto vive aquí y se etiqueta en la salida."""

import os
from pathlib import Path

CIUDAD = "Hermosillo"
# bbox (sur, oeste, norte, este) de la mancha urbana: bbox Nominatim de la ciudad ampliado ~2 km.
# Evita consultar el municipio completo (incluye Bahía de Kino) -> consultas mucho más ligeras.
BBOX_CIUDAD = (28.915, -111.150, 29.275, -110.790)
# Datos mutables (ortofotos, proyectos, anotaciones); en Hugging Face el disco persistente va en /data.
DATA_DIR = Path(os.getenv("PLATINUS_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")
# El índice OSM viaja en la imagen: no depende de DATA_DIR.
_INDICE_PREDETERMINADO = Path(__file__).resolve().parent.parent / "data" / "indice_hermosillo.sqlite"
RUTA_INDICE = Path(os.getenv("PLATINUS_INDICE_OSM") or _INDICE_PREDETERMINADO)
CRS_CALCULO = "EPSG:32612"  # UTM 12N
COREG_EJE_ACTIVO = os.getenv("PLATINUS_COREG_EJE", "1") != "0"  # alinear prior OSM a la imagen (coreg_eje.py)
COREG_MAX_M = 1.0  # desplazamiento máximo para combinar ortofotos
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

# --- SEGMENTACION / MEDICION POR IMAGEN (Etapa 3) ---
# Heurística, calibrar con validación (ortofoto real + verdad de terreno): TODOS los valores de esta sección.
# No son mediciones.
SEG_NODATA_RGB = 0  # todas las bandas == este valor -> fuera de imagen (clase 0)
SEG_V_SOMBRA = 0.10  # brillo V (0-1) bajo el cual es sombra/desconocido; heurística, calibrar con validación
SEG_S_MAX_PAVIMENTO = 0.25  # saturación HSV máx. de pavimento; heurística, calibrar con validación
SEG_EXG_VEGETACION = 0.08  # ExG=2g-r-b (canales normalizados); heurística, calibrar con validación
SEG_EXG_VEG_TEXTURA = 0.04  # ExG mínimo si la textura es alta; heurística, calibrar con validación
SEG_TEXTURA_ALTA = 0.08  # desv. estándar local de V = textura alta; heurística, calibrar con validación
SEG_VENTANA_TEXTURA_PX = 5  # heurística, calibrar con validación
SEG_MIN_PIXELES_AJUSTE = 200  # mín. píxeles en el prior para ajustar; heurística, calibrar con validación
SEG_K_SEPARACION = 4.0  # 2 grupos si dist. centros > K*sigma intragrupo; heurística, calibrar con validación
SEG_SEPARACION_MIN_V = 0.10  # ...y dist. absoluta mínima en V; heurística, calibrar con validación
SEG_FRACCION_MIN_GRUPO = 0.03  # ambos grupos > 3 % de píxeles; heurística, calibrar con validación
SEG_MODA_PX = 3  # ventana (impar) del filtro de moda; heurística, calibrar con validación
SEG_MEDIANA_PX = 5  # ventana impar, mediana previa anti ruido/JPEG (1 = off)
# sin 'dos grupos': bimodalidad moderada (unimodal gaussiano da ~2.7) -> referencia = grupo oscuro; heurística
SEG_K_BIMODAL_REF = 3.2
SEG_BIMODAL_REF_MIN_V = 0.05  # ...y separación mínima en V; heurística
SEG_DV_ASFALTO_REF = 0.10  # sin 2 grupos: V máx. sobre la mediana del eje (suelo V≈0.45 vs asfalto ≈0.29)
SEG_DRB_ASFALTO_REF = 0.02  # ...y r-b máx. sobre la mediana del eje (suelo r-b>0.02, asfalto <0)
SEG_MIN_SOLAPE_PRIOR_PX = 5  # mín. píxeles de componente en el prior; heurística, calibrar con validación

MARGEN_ZONA_M = 25.0  # margen alrededor de las calzadas para recortar; heurística, calibrar con validación
# contacto con el borde de zona más ancho que esto = ensanche, no calle transversal; heurística
ANCHO_CRUCE_MAX_M = 20.0
MAX_EXPANSIONES_ZONA = 3  # ampliaciones locales máximas de la zona de análisis
PRIOR_FACTOR_ANCHO = 1.3  # prior = ancho estimado * factor + holgura; heurística, calibrar con validación
PRIOR_HOLGURA_M = 3.0  # holgura total (m) del prior; heurística, calibrar con validación

# Ancho de calzada medido en imagen por transectos (v3). Heurística, calibrar con validación: todo el bloque.
ANCHO_CARRIL_MAX_M = 3.6  # carril máximo plausible para la cota superior; heurística, calibrar con validación
MARGEN_COTA_M = 8.0  # semiancho de la cota superior = ancho OSM/2 + esto; heurística, calibrar con validación
PASO_TRANSECTO_M = 2.0  # separación de transectos a lo largo del eje; heurística, calibrar con validación
HUECO_MAX_M = 0.6  
# ventana de la mediana móvil: picos < ventana/2 son contiguo; heurística, calibrar con validación
VENTANA_ANCHO_M = 80.0
# Variantes del borde lateral (docs/research/borde-saturado.md); "" = comportamiento v4/v5;
# por omisión v6 (elegido con ajuste). Combinables con "+".
#   escalon: corta el ancho en el primer escalón fuerte de brillo del perfil transversal (bordillo/banqueta)
#   escalon_cont: igual, pero solo si el escalón es continuo a lo largo del eje (mediana ±BORDE_CONT_M)
#   sat_incierto: el asfalto contiguo que supera el techo de vía (lado saturado) queda incierto, no medido
# "" desactiva (v4/v5)
BORDE_MODO = os.getenv("PLATINUS_BORDE", "escalon+sat_incierto").strip().lower()
# |Δ brillo medio| 0-1; heurística (ajuste)
BORDE_ESCALON_UMBRAL = float(os.getenv("PLATINUS_BORDE_UMBRAL", "0.08"))
# Sombra junto al bordillo (docs/research/sombra-bordillo.md): un escalón con cara exterior de firma de sombra
# tras el cual reaparece asfalto no es borde. Física, no ajustada a Mapillary/OAM: más azul relativo (luz de
# cielo) sobre ruido de cuantización, croma baja; N = sombra de un edificio de ~7 m con sol >= 30°: ~12 m.
_ON = {"1", "true", "si", "sí", "on"}
SOMBRA_BORDE_ACTIVO = os.getenv("PLATINUS_SOMBRA_BORDE", "0").strip().lower() in _ON
SOMBRA_BORDE_N_M = 12.0
SOMBRA_BORDE_AZUL_MIN = 0.005
SOMBRA_BORDE_CROMA_MAX = 0.15  # max(RGB)-min(RGB) de la cara exterior (0-1): sin color propio
BORDE_ESCALON_MIN_M = 3.0  # no buscar escalones a menos de esto del eje (marcas/carril central)
BORDE_ESCALON_VENTANA_M = 2.0  # promedio antes/después del escalón (pierde pintura y rayas de 0.1-0.3 m)
# solo se corta si el escalón queda esto (>= 1.5 px) por dentro del borde del asfalto (localización)
BORDE_ESCALON_MARGEN_M = 1.0
BORDE_CONT_M = 25.0  # semilongitud de la mediana robusta a lo largo del eje
BORDE_CONT_FRAC = 0.5  # fracción mínima de estaciones con escalón compatible (±BORDE_CONT_TOL_M)
BORDE_CONT_TOL_M = 1.5
CTX_COTA_MAX_M = 35.0  # cota extendida de semiancho para lados saturados (cota adaptativa); heurística
TOLERANCIA_ANCHO_M = 1.0  # tope = mediana local + esto; heurística, calibrar con validación

# Reconstrucción contextual (v5, platinus/contexto.py). Heurística, calibrar con validación: TODO el bloque.
GAP_MAX_M = 40.0  # distancia máx. entre estaciones fiables para interpolar un borde oculto
GAP_MAX_OCLUIDO_M = 100.0  # idem si el tramo tiene firma de oclusión (sombra/follaje tras el asfalto visible)
FRACCION_OCLUIDO_MIN = 0.6  # fracción mínima de estaciones del tramo con esa firma
BORDE_PERSISTENCIA_M = 20.0  # un borde es fiable si el mismo terminador no-vial persiste a lo largo de esto
FRACCION_PERSISTENCIA = 0.6  # fracción de estaciones con terminador no-vial en la ventana de persistencia
SONDA_BORDE_M = 0.5  # distancia tras el fin del asfalto donde se comprueba que hay no-vial
SOMBRA_REL_MAX = 0.75  # luminancia / luminancia de asfalto soleado bajo la cual hay sombra
SOMBRA_CROMA_TOL = 0.07  # distancia máx. de cromaticidad (rgb normalizado) al asfalto de referencia
SOMBRA_TEXTURA_MAX = 0.06  # desv. estándar local de luminancia máx. de sombra (el follaje es más rugoso)
SOMBRA_MIN_PX = 20  # píxeles mínimos de un parche de sombra (a GSD_REF_M; a otro GSD se escala por área)
VEH_LARGO_M = (2.5, 14.0)  # largo del rectángulo mínimo de un vehículo
VEH_ANCHO_M = (1.2, 3.6)  # ancho del rectángulo mínimo de un vehículo
VEH_ANGULO_MAX_GRADOS = 25.0  # desviación máx. respecto del eje
VEH_SOLIDEZ_MIN = 0.6  # área / área del rectángulo mínimo
VEH_ENTORNO_MIN = 0.6  # fracción del anillo (0.6 m) cubierta por asfalto o sombra
INCIERTO_MIN_M2 = 1.0  # trozos no explicados menores que esto se ignoran (ruido de borde)
# Riesgos de contexto (identidad de calzada, topología, multitemporal). Heurística, calibrar con validación.
CTX_SALTO_ANCHO_MAX_M = 2.5  # sin interpolar si ancho de entrada y salida difieren más (> 2 × tolerancia)
CTX_TOPO_DIST_M = 2.0  # un nodo de intersección/enlace a menos de esto del eje corta la interpolación
CTX_MARGEN_EXCLUSION_M = 0.3  # el transecto interpolado se acorta esto antes de comprobar islas/camellones
CTX_IDENTIDAD_CONTACTO_M = 0.3  # el área inferida debe tocar asfalto visible de su calzada a esta distancia
CTX_OTRA_VIA_MARGEN_M = 1.0  # holgura sobre el semiancho máx. de otra vía OSM; geométrica
CTX_COREG_FRAC_ANCHO = 0.1  # desplazamiento >= esta fracción del ancho local: lo recuperado queda incierto
# v11x: borde por discontinuidad de material respecto a la referencia axial local (contexto._aplicar_ref_axial;
# docs/research/medido-frontales.md). Fijados a priori (no ajustados a referencias): K = 3 como la regla del
# segmentador (3·MAD); piso de sigma = ruido JPEG/8 bits de la ortofoto; banda y ventana = 2 m / 25 m.
REF_AXIAL_ACTIVA = os.getenv("PLATINUS_REF_AXIAL", "0").strip().lower() in _ON  # apagada
REF_AXIAL_BANDA_M = 2.0  # |r| <= esto del eje = calzada segura (referencia de brillo y r-b)
REF_AXIAL_VENTANA_M = 25.0  # semilongitud a lo largo del eje de la referencia y su dispersión (mediana, MAD)
REF_AXIAL_K = 3.0  # desvío (en sigma robustas) sostenido que marca otro material
REF_AXIAL_SIGMA_MIN = 0.02  # piso de la sigma robusta (brillo y r-b, 0-1)
REF_AXIAL_SOSTEN_M = 2.0  # el desvío debe sostenerse (media) esta distancia hacia afuera
# Continuidad de calzada (continuidad.py; docs/research/continuidad-franjas.md). Heurística.
CONTINUIDAD_ACTIVA = os.getenv("PLATINUS_CONTINUIDAD", "0").strip().lower() in _ON  # v10x; apagada
CONT_LARGO_MAX_M = 40.0  # una franja incierta más larga que esto (a lo largo del eje) no se rellena
CONT_DIF_ANCHO_M = 1.5  # dif. máx. del semiancho vecino antes/después, por lado (1.5 × TOLERANCIA)
CONT_DIF_ANCHO_MAX_M = 4.0  # entre 1.5 y esto: puente con el semiancho menor; más: no se rellena
CONT_FUSION_M = 4.0  # dos franjas separadas por un tramo medido más corto que esto se tratan como una sola
CONT_VENTANA_M = 6.0  # los semianchos vecinos son la mediana de esta longitud medida junto a la franja
CONT_MANZANA_MARGEN_M = 0.5  # el puente se recorta con las manzanas MGN contraídas esto hacia la calle
CONT_MEDIANA_VENTANA_M = 150.0  # el puente no pasa de la mediana del semiancho medido de ese lado en ±esto
CONT_MEDIDO_MIN_M = 20.0  # menos medido que esto (sin saturados/inciertos) en la ventana: no se rellena
CONT_MANCHA_MAX_M2 = 15.0  # no-pavimento compacto menor que esto dentro de la franja (mancha) no la bloquea
CONT_CAMELLON_LARGO_M = 30.0  # no-pavimento paralelo al eje y alargado de al menos este largo: camellón
CONT_CAMELLON_ALARGAMIENTO = 4.0  # largo / ancho mínimo de la pieza para ser camellón
CONT_CAMELLON_ANGULO_GRADOS = 25.0  # desviación máx. respecto del eje para ser «paralelo»

# Clásico por defecto. El ONNX se habilita solo con pesos locales explícitos.
SEGMENTADOR = os.getenv("PLATINUS_SEGMENTADOR", "clasico")
RUTA_MODELO_ONNX = Path(os.getenv("PLATINUS_MODELO_ONNX", "models/segmentador.onnx"))

# Estrategia híbrida (platinus/hibrido.py). Heurística, calibrar con validación: TODO el bloque.
HIB_SEP_MAX_M = 400.0  # separación máx. entre puntos de control propuestos en tramos sin eventos
HIB_INTERP_MAX_M = 300.0  # distancia máx. entre puntos medidos para que el tramo interpolado sea "medido"
HIB_EXTRAP_M = 150.0  # más allá del último punto medido, hasta esta distancia es "inferido"; luego "estimado"
HIB_CRUCE_OFFSET_M = 20.0  # distancia del punto propuesto al centro de un cruce (fuera de la intersección)
HIB_CRUCE_DIST_M = 40.0  # distancia máx. cruce-eje de la calzada para proponer puntos en esa calzada
HIB_EXTREMO_M = 10.0  # inset de los puntos propuestos en los extremos de la calzada
HIB_CAMBIO_M = 10.0  # distancia a cada lado de un cambio de carriles / inicio-fin de enlace
HIB_FUSION_PUNTOS_M = 8.0  # propuestas a menos de esto se fusionan en una (motivos concatenados)
HIB_CURV_VENT_M = 30.0  # ventana para medir el giro del eje
HIB_CURV_GRADOS = 20.0  # giro del eje en la ventana a partir del cual hay "curva fuerte"
HIB_PASO_POLIGONO_M = 2.0  # muestreo de los bordes a lo largo del eje
HIB_PASO_IMAGEN_M = 25.0  # separación de los puntos fuente=imagen derivados de la medición v5.1
HIB_LINK_TOL_M = 3.0  # un extremo de enlace a esta distancia de otra calzada se considera conectado
HIB_RAYO_MAX_M = 40.0  # longitud máx. del transecto para leer bordes medidos en imagen

# Vigía de imágenes abiertas (platinus/vigia_imagenes.py).
VIGIA_GSD_MAX_M = 0.5  # solo imágenes con GSD <= esto se registran como medibles
# GSD mayor (p. ej. Satellogic 1 m): solo «contexto», no medición, salvo que esto sea True
VIGIA_PERMITE_CONTEXTO_COMO_MEDICION = False
# prefijos sin distinguir mayúsculas; Maxar CC BY-NC se acepta aparte (uso no comercial)
VIGIA_LICENCIAS_OK = ("CC-BY", "CC0", "ODBL", "CC BY", "INEGI")
# GSD máx. medible por fuente (validado: INEGI 1 m vs OAM 6.5 cm = +2.5 %, docs/research/inegi-ortofotos.md)
GSD_MAX_POR_FUENTE = {"inegi": 1.0}
IMAGEN_ANTIGUA_ANOS = 5  # advertir si la imagen de referencia tiene más años que esto


def gsd_max(fuente: str | None) -> float:
    return GSD_MAX_POR_FUENTE.get((fuente or "").lower(), VIGIA_GSD_MAX_M)

# INEGI (~90 MB por hoja): en CI solo se cataloga; la descarga va por `python -m platinus.fuente_inegi`
VIGIA_DESCARGA_INEGI = os.environ.get("VIGIA_DESCARGA_INEGI", "0" if os.environ.get("CI") else "1") == "1"
# unificada descarga sola las hojas INEGI que falten para la vialidad pedida (cobertura de toda la ciudad)
AUTO_INEGI = os.environ.get("PLATINUS_AUTO_INEGI", "0" if os.environ.get("CI") else "1") == "1"
# Tramos sin respaldo en imagen histórica (#118, unificada): heurística, criterio de revisión
EVID_TRAMO_M = 25.0
EVID_FRANJA_M = 3.0  # semiancho de la franja sobre el eje
EVID_DATOS_MIN = 0.9  # fracción mínima de la franja con datos de imagen
EVID_PAVIMENTO_MIN = 0.2  # bajo esto, la vía OSM no se ve pavimentada en la imagen
VIGIA_TIMEOUT_S = 60
VIGIA_REINTENTOS = 3
VIGIA_MAX_BYTES = 512 * 1024**2  # igual que el límite de la API de ortofotos

# Incertidumbre calibrada del estimado (carriles × ancho), platinus/unificada.py.
# Empírico, n=1 tramo (Periférico Sur, docs/evaluacion/hibrido.md: estimado -49.6 % vs imagen v5.1):
# imagen ≈ estimado / (1 - 0.496). Recalibrar automáticamente (unificada.calibrar_estimado) cuando
# haya más tramos con medición por imagen y estimado coexistiendo.
EST_SESGO_SEMILLA_PCT = -49.6
EST_FACTOR_SUPERIOR = 1.0 / (1.0 - 0.496)
EST_MIN_TRAMOS = 3  # por debajo de este nº de tramos medidos se mantiene EST_FACTOR_SUPERIOR como mínimo
RUTA_CALIBRACION_ESTIMADO = DATA_DIR / "calibracion_estimado.json"


# Escalado por GSD (#25 punto 3): los parámetros en px están calibrados a GSD_REF_M (6.5 cm); a otro GSD se
# conserva su tamaño en metros. Los de metros tienen piso por GSD. GSD None = valores de referencia.
GSD_REF_M = 0.065


def px_gsd(px_ref: int, gsd: float | None, minimo: int = 1) -> int:
    """Ventana impar en px con el mismo tamaño en metros que px_ref a GSD_REF_M."""
    if not gsd or px_ref <= 1:
        return int(px_ref)
    n = int(round(px_ref * GSD_REF_M / gsd))
    return max(minimo, n if n % 2 else n + 1)


def px_area_gsd(px_ref: int, gsd: float | None, minimo: int = 2) -> int:
    """Píxeles mínimos con la misma área en m² que px_ref a GSD_REF_M."""
    if not gsd:
        return int(px_ref)
    return max(minimo, int(round(px_ref * (GSD_REF_M / gsd) ** 2)))


def m_gsd(base_m: float, gsd: float | None, factor: float = 1.5) -> float:
    """Metros con piso factor*gsd (no resoluble por debajo de 1 px)."""
    return base_m if not gsd else max(base_m, factor * gsd)
# Prueba de existencia de la vía en la imagen (vision_existencia.py); conservadora: todas las señales a la vez
EXIST_ACTIVO = os.getenv("PLATINUS_EXISTENCIA", "1") != "0"
EXIST_TRAMO_M = 40.0  # longitud de tramo (25-50 m)
EXIST_LATERAL_M = 8.0  # ancho de la franja lateral de comparación
EXIST_MIN_PX = 200  # píxeles mínimos en banda y laterales
EXIST_CONTRASTE_V_MAX = 0.04  # |V banda - V lateral| bajo esto = sin contraste
EXIST_CONTRASTE_RB_MAX = 0.02  # |(r-b) banda - lateral| bajo esto = sin contraste cromático
EXIST_BORDE_MAX = 1.3  # gradiente en los límites de banda / gradiente lateral: sin bordes lineales bajo esto
EXIST_PAV_MIN = 0.35  # fracción de la banda tipo pavimento bajo la cual no parece pavimento
EXIST_VEG_MAX = 0.5  # fracción de vegetación de la banda sobre la cual no parece pavimento

# Segmentadores fundacionales opcionales (vision_fundacional.py): apagados; pesos en models/hf
FUND_ACTIVO = os.getenv("PLATINUS_VISION_FUNDACIONAL", "0") == "1"
FUND_MODELOS_DIR = os.getenv("PLATINUS_FUND_MODELOS", "models/hf")
FUND_HILOS = int(os.getenv("PLATINUS_FUND_HILOS", "2"))
FUND_SAM_REPO = "facebook/sam2.1-hiera-tiny"  # Apache-2.0
FUND_DINO_REPO = "facebook/dinov2-small"  # Apache-2.0
FUND_BUSCA_M = 14.0  # búsqueda lateral del pavimento respecto al eje (m)
FUND_ANCHO_M = 5.0  # ancho de la franja oscura buscada (m)
FUND_CONTRASTE_MIN = 6.0  # niveles 0-255: flancos - franja; menos = la vía no se ve -> incierto
FUND_SPAN_M = 8.0  # separación de los puntos positivos a lo largo del eje (m)
FUND_NEG_M = 6.0  # desplazamiento lateral de los puntos negativos (m)
FUND_VENTANA_M = 200.0  # ventana de SAM (re-escalada a 1024 px)
FUND_DESBORDE_M = 25.0  # máscara con >5 % a más de esto del eje ajustado = desbordada
FUND_IOU_MIN = 0.5  # iou predicho mínimo de SAM
FUND_DINO_ESCALA = 3  # re-escalado previo a DINOv2 (parche ~4.7 m a 1 m/px)
FUND_AUC_MIN = 0.9  # AUC de validación cruzada espacial mínima del clasificador auto-supervisado
FUND_CHI2_ASFALTO = 16.27  # chi2(3, 0.999): color Lab compatible con el núcleo ajustado (borde)


# Motor híbrido de visión por tramo (hibrido_vision.py): apagado. Ver docs/research/motor-hibrido.md
HIBV_ACTIVO = os.getenv("PLATINUS_HIBRIDO", "0") == "1"
HIBV_UPERNET = (
    os.getenv("PLATINUS_HIBV_UPERNET", "0") == "1"
)  # voto opcional UperNet OpenEarthMap (models/oss)
HIBV_UPERNET_DIR = os.getenv(
    "PLATINUS_HIBV_UPERNET_DIR", "models/oss/hf_upernet-swin-openearthmap-road-segmentation"
)
HIBV_CELDA_M = 40.0  # longitud del tramo que se clasifica como fácil/difícil (m)
HIBV_CORREDOR_M = 18.0  # semiancho del corredor que se asigna a cada tramo (m)
HIBV_PRIOR_ANCHO_M = 8.0  # ancho del prior de entrada (búfer ±4 m) para estimar la longitud de eje
HIBV_MIN_PRIOR_PX = 20  # tramos con menos píxeles de prior se dejan con el clásico (sin clasificar)
HIBV_PRESUPUESTO_S_KM2 = (
    150.0  # tiempo máx. de modelos pesados por km² de imagen; el resto de difíciles -> incierto
)
HIBV_COSTO_S_KM2 = 250.0  # costo SAM2+DINOv2 (mediana medida 226 s/km², CPU 2 hilos compartida, n=14)
HIBV_MARGEN_M = 30.0  # margen del recorte alrededor de los tramos difíciles (m)
HIBV_CROP_MIN_M = 200.0  # lado mínimo del recorte (DINOv2 necesita píxeles de eje y anillo)
HIBV_VOTOS_MIN = 2  # métodos que deben marcar asfalto para "medido"; 1 voto = incierto
HIBV_SOMBRA_REL = 0.6  # píxel en sombra si L < esta fracción de la mediana del corredor
# Umbrales de dificultad (difícil si alguno se cruza); calibrados con ventanas de ajuste (motor-hibrido.md)
HIBV_CONTRASTE_MIN = 6.0  # niveles 0-255 (franja vs flancos); menos = vía no visible (= FUND_CONTRASTE_MIN)
HIBV_SOMBRA_MAX = 0.15
HIBV_VEG_MAX = 0.15
HIBV_TECHOS_MAX = 0.05  # fracción del corredor sobre huellas de edificios (solo si el llamador las entrega)
HIBV_CAMELLON_MAX = 0.10  # fracción del corredor que el clásico marca camellón/banqueta
HIBV_ACUERDO_MIN = 0.6  # fracción del eje que el clásico marca asfalto; menos = difícil
HIBV_ANCHO_MAX_M = 24.0  # ancho de asfalto clásico (área/longitud de eje; corredor ±18 m): sobredetección
HIBV_ANCHO_MIN_M = 3.0
HIBV_DESFASE_MAX_M = (
    5.0  # desfase lateral eje-pavimento (ajustar_tramos) a partir del cual el clásico es dudoso
)

# Rechazo de techos grises marcados como asfalto (techos.py). Apagado: docs/research/techos-fp.md.
# PLATINUS_TECHOS = "" | "osm" | "geom" | "osm+geom"
TECHOS_MODO = os.getenv("PLATINUS_TECHOS", "").strip().lower()
TECHOS_HUELLAS_DB = os.getenv("PLATINUS_HUELLAS_DB", "")
TECHOS_DIST_MAX_M = 14.0  # asfalto a más de esto del borde del prior = no vial (incierto); heurística
TECHOS_NUCLEO_M = 8.0  # banda junto al prior que nunca se evalúa como techo
TECHOS_AREA_MAX_M2 = 2500.0  # lóbulo lateral compacto y rectangular menor que esto = techo/estacionamiento
TECHOS_RECTANG_MIN = 0.80  # área / área del rectángulo mínimo orientado
TECHOS_ALARGAMIENTO_MAX = 3.0  # lado mayor / menor; más alargado = ensanche de vía, no techo

# docs/research/concreto-hidraulico.md. No activar sin precision >= 0.7 en evaluacion.
# docs/research/concreto-hidraulico.md). No activar sin nueva evidencia con precision >= 0.7 en evaluacion.
CONCRETO_MODO = os.getenv("PLATINUS_CONCRETO", "").strip().lower() in ("1", "si", "true")
# Capa informativa "material dudoso" (platinus/material_indicios.py), no cambia m²; apagada (carga MDT).
MATERIAL_INDICIOS = os.getenv("PLATINUS_MATERIAL_INDICIOS", "").strip().lower() in ("1", "si", "true")
