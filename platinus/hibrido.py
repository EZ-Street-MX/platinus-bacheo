"""Estrategia híbrida: puntos de control de ancho + interpolación sobre el eje curvo.

Ver docs/ESTRATEGIA_HIBRIDA.md.

Un solo motor de bordes por calzada: L(s) y R(s) son distancias perpendiculares del eje OSM al borde
izquierdo y
derecho (mirando en el sentido de abscisa creciente, que es siempre A→B del corredor). Todo parámetro vive en
config.py (bloque HIB_*, heurístico, calibrar). No usa IA: geometría y aritmética deterministas.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import linemerge, substring, unary_union

from . import area, config, corridor, geo, names, overpass, pipeline

FUENTES = ("campo", "kml", "osm", "imagen", "lanes", "video")
PRIORIDAD = {"campo": 0, "kml": 0, "imagen": 1, "osm": 2, "video": 2, "lanes": 3}  # menor = más confiable
MEDIDAS = frozenset({"campo", "kml", "imagen", "osm", "video"})
CATEGORIAS = ("medido", "estimado", "inferido", "incierto")
MODOS = ("automatico", "hibrido", "estimado")
AVISO_HIBRIDO = (
    "Modo híbrido: anchos medidos solo en los puntos de control, interpolados linealmente sobre el eje; "
    "tramos sin control = estimado (supuesto de carriles). Sin validación de campo (ver docs/VALIDACION.md)"
)
_ETIQUETA_SENTIDO = {
    corridor.SENT_AB: "AB",
    corridor.SENT_BA: "BA",
    corridor.SENT_AMBOS: "AMBOS",
    corridor.SENT_ENLACE: "ENL",
    corridor.SENT_OTRO: "OTRO",
}


# --- puntos de control ---
@dataclass
class PuntoControl:
    """Ancho medido (o propuesto) en una estación de una calzada.

    ancho_izq_m / ancho_der_m: distancia perpendicular del eje OSM al borde izquierdo / derecho (m),
    mirando en el
    sentido de s creciente. `motivo`, `lon` y `lat` son opcionales (lon/lat dan la geometría del GeoJSON).
    """

    vialidad: str
    calzada_id: str
    s_m: float
    ancho_izq_m: float
    ancho_der_m: float
    fuente: str
    fecha: str = ""
    autor: str = ""
    propuesto: bool = False
    motivo: str = ""
    lon: float | None = None
    lat: float | None = None

    def __post_init__(self) -> None:
        if self.fuente not in FUENTES:
            raise ValueError(f"fuente inválida {self.fuente!r}; use una de {FUENTES}")
        if not (self.ancho_izq_m > 0 and self.ancho_der_m > 0):
            raise ValueError("los anchos del punto de control deben ser > 0")
        if self.s_m < 0:
            raise ValueError("s_m debe ser >= 0")

    @property
    def medido(self) -> bool:
        return self.fuente in MEDIDAS

    def a_geojson(self) -> dict:
        """Feature Point WGS84 (geometry null si no hay lon/lat)."""
        geometria = (
            None
            if self.lon is None or self.lat is None
            else {
                "type": "Point",
                "coordinates": [round(self.lon, 7), round(self.lat, 7)],
            }
        )
        props = {
            "vialidad": self.vialidad,
            "calzada_id": self.calzada_id,
            "s_m": round(self.s_m, 2),
            "ancho_izq_m": round(self.ancho_izq_m, 3),
            "ancho_der_m": round(self.ancho_der_m, 3),
            "fuente": self.fuente,
            "fecha": self.fecha,
            "autor": self.autor,
            "propuesto": self.propuesto,
            "motivo": self.motivo,
        }
        return {"type": "Feature", "geometry": geometria, "properties": props}

    @classmethod
    def desde_geojson(cls, feature: dict) -> PuntoControl:
        p = feature["properties"]
        coords = (feature.get("geometry") or {}).get("coordinates") or (None, None)
        return cls(
            vialidad=p["vialidad"],
            calzada_id=p["calzada_id"],
            s_m=float(p["s_m"]),
            ancho_izq_m=float(p["ancho_izq_m"]),
            ancho_der_m=float(p["ancho_der_m"]),
            fuente=p["fuente"],
            fecha=p.get("fecha", ""),
            autor=p.get("autor", ""),
            propuesto=bool(p.get("propuesto", False)),
            motivo=p.get("motivo", ""),
            lon=coords[0],
            lat=coords[1],
        )


def puntos_a_geojson(puntos: list[PuntoControl]) -> dict:
    return {"type": "FeatureCollection", "features": [p.a_geojson() for p in puntos]}


def puntos_desde_geojson(data: dict) -> list[PuntoControl]:
    return [PuntoControl.desde_geojson(f) for f in data.get("features", [])]


# --- calzadas ---
@dataclass
class TramoVia:
    via: corridor.Via
    s0: float
    s1: float


@dataclass
class Calzada:
    id: str
    sentido: str
    linea: LineString  # UTM, orientada con el eje del corredor (s creciente = A→B)
    vias: list[TramoVia]

    @property
    def longitud_m(self) -> float:
        return self.linea.length


def construir_calzadas(corr: corridor.Corredor) -> list[Calzada]:
    """Cadenas de ways conectados con el mismo sentido (una calzada física por cadena), ids estables."""
    grupos: dict[str, list[corridor.Via]] = defaultdict(list)
    for v in corr.vias:
        if v.linea is not None and v.linea.length > 0:
            grupos[corr.sentidos[v.id]].append(v)
    eje = corr.eje
    crudas = []
    for sentido, vias in grupos.items():
        fusion = linemerge([v.linea for v in vias])
        for linea in getattr(fusion, "geoms", [fusion]):
            if linea.length <= 0:
                continue
            if eje.t(*linea.coords[-1]) < eje.t(*linea.coords[0]):
                linea = LineString(list(linea.coords)[::-1])
            x, y = linea.coords[0]
            lateral = -(x - eje.cx) * eje.uy + (y - eje.cy) * eje.ux
            crudas.append((sentido, eje.t(x, y), lateral, linea, vias))
    crudas.sort(key=lambda c: (c[0], round(c[1], 1), c[2]))
    cuenta: dict[str, int] = defaultdict(int)
    salida = []
    for sentido, _, _, linea, vias in crudas:
        cuenta[sentido] += 1
        tramos = []
        for v in vias:
            medio = v.linea.interpolate(0.5, normalized=True)
            if linea.distance(medio) > 0.05:
                continue
            a, b = (linea.project(Point(v.linea.coords[0])), linea.project(Point(v.linea.coords[-1])))
            tramos.append(TramoVia(v, min(a, b), max(a, b)))
        if tramos:
            tramos.sort(key=lambda t: t.s0)
            salida.append(Calzada(f"{_ETIQUETA_SENTIDO[sentido]}{cuenta[sentido]}", sentido, linea, tramos))
    return salida


def _marco(linea: LineString, s: np.ndarray):
    """(P, T, N): posición, tangente unitaria y normal izquierda en cada abscisa s."""
    largo = linea.length
    s = np.clip(np.asarray(s, dtype=float), 0.0, largo)
    pos = shapely.get_coordinates(shapely.line_interpolate_point(linea, s))
    a = shapely.get_coordinates(shapely.line_interpolate_point(linea, np.clip(s - 1.0, 0.0, largo)))
    b = shapely.get_coordinates(shapely.line_interpolate_point(linea, np.clip(s + 1.0, 0.0, largo)))
    t = b - a
    t = t / np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
    return pos, t, np.column_stack([-t[:, 1], t[:, 0]])


def _info_base(
    cal: Calzada, corr: corridor.Corredor, ancho_carril_m: float
) -> list[tuple[float, float, area.Ancho]]:
    lmin, lmax = config.RANGO_ANCHO_CARRIL_M
    rango = (min(lmin, ancho_carril_m), max(lmax, ancho_carril_m))
    return [
        (
            t.s0,
            t.s1,
            area.ancho_via(t.via.tags, corr.sentidos[t.via.id] == corridor.SENT_AMBOS, ancho_carril_m, rango),
        )
        for t in cal.vias
    ]


def ubicar(corr: corridor.Corredor, lon: float, lat: float) -> tuple[str, float, float]:
    """(calzada_id, s_m, distancia_m) de la calzada más cercana a un punto WGS84 (p. ej. de un KML)."""
    ((x, y),) = geo.a_utm([lon], [lat])
    p = Point(x, y)
    mejor = min(construir_calzadas(corr), key=lambda c: c.linea.distance(p))
    return mejor.id, mejor.linea.project(p), mejor.linea.distance(p)


# --- propuesta de puntos ---
def _eventos_curva(cal: Calzada) -> list[tuple[float, str]]:
    paso = 5.0
    k = max(1, round(config.HIB_CURV_VENT_M / paso))
    s = np.arange(0.0, cal.longitud_m, paso)
    if len(s) <= k:
        return []
    _, t, _ = _marco(cal.linea, s)
    th = np.unwrap(np.arctan2(t[:, 1], t[:, 0]))
    fuerte = np.degrees(np.abs(th[k:] - th[:-k])) >= config.HIB_CURV_GRADOS
    eventos, i = [], 0
    while i < len(fuerte):
        if not fuerte[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(fuerte) and fuerte[j + 1]:
            j += 1
        eventos += [
            (s[i], "curva (inicio)"),
            (min(s[j] + config.HIB_CURV_VENT_M, cal.longitud_m), "curva (fin)"),
        ]
        i = j + 1
    return eventos


def _eventos(corr: corridor.Corredor, cal: Calzada, cals: list[Calzada]) -> list[tuple[float, str]]:
    largo = cal.longitud_m
    ev: list[tuple[float, str]] = []
    ext = min(config.HIB_EXTREMO_M, largo * 0.25)
    ev += [(ext, "extremo inicial"), (largo - ext, "extremo final")]
    for a, b in zip(cal.vias, cal.vias[1:], strict=False):  # cambios de carriles OSM entre ways consecutivos
        na, nb = (area._numero(t.via.tags.get("lanes")) for t in (a, b))
        if na and nb and round(na) != round(nb):
            sb = (a.s1 + b.s0) / 2
            da = min(config.HIB_CAMBIO_M, (a.s1 - a.s0) / 2)
            db = min(config.HIB_CAMBIO_M, (b.s1 - b.s0) / 2)
            ev += [
                (sb - da, f"cambio de carriles {round(na)}→{round(nb)}"),
                (sb + db, f"cambio de carriles {round(na)}→{round(nb)}"),
            ]
    if cal.sentido != corridor.SENT_ENLACE:  # inicio/fin de *_link que se conecta a esta calzada
        for otra in cals:
            if otra.sentido != corridor.SENT_ENLACE:
                continue
            for extremo in (otra.linea.coords[0], otra.linea.coords[-1]):
                p = Point(extremo)
                if cal.linea.distance(p) <= config.HIB_LINK_TOL_M:
                    s = cal.linea.project(p)
                    ev += [
                        (s - config.HIB_CAMBIO_M, f"enlace {otra.id}"),
                        (s + config.HIB_CAMBIO_M, f"enlace {otra.id}"),
                    ]
    for c in corr.cruces:  # a ambos lados del cruce, fuera de la intersección
        p = Point(c.xy)
        if cal.linea.distance(p) <= config.HIB_CRUCE_DIST_M:
            s = cal.linea.project(p)
            ev += [
                (s - config.HIB_CRUCE_OFFSET_M, f"cruce {c.nombre} (antes)"),
                (s + config.HIB_CRUCE_OFFSET_M, f"cruce {c.nombre} (después)"),
            ]
    ev += _eventos_curva(cal)
    return [(s, m) for s, m in ev if 0.0 <= s <= largo]


def _fusionar(ev: list[tuple[float, str]]) -> list[tuple[float, str]]:
    fusion: list[list] = []
    for s, m in sorted(ev):
        if fusion and s - fusion[-1][0] < config.HIB_FUSION_PUNTOS_M:
            if m not in fusion[-1][1]:
                fusion[-1][1] += "; " + m
        else:
            fusion.append([s, m])
    return [(s, m) for s, m in fusion]


def _rellenar(ev: list[tuple[float, str]], max_sep_m: float) -> list[tuple[float, str]]:
    salida = list(ev)
    for (a, _), (b, _) in zip(ev, ev[1:], strict=False):
        n = math.ceil((b - a) / max_sep_m - 1e-9) - 1
        salida += [(a + (b - a) * i / (n + 1), "relleno") for i in range(1, n + 1)]
    return sorted(salida)


def proponer_puntos(
    corr: corridor.Corredor,
    *,
    max_sep_m: float = config.HIB_SEP_MAX_M,
    ancho_carril_m: float | None = None,
    fecha: str | None = None,
) -> list[PuntoControl]:
    """Puntos mínimos a medir, por calzada y ordenados por s (ancho supuesto: fuente lanes, propuesto)."""
    carril = config.ANCHO_CARRIL_M if ancho_carril_m is None else ancho_carril_m
    cals = construir_calzadas(corr)
    hoy = fecha or date.today().isoformat()
    salida = []
    for cal in cals:
        base = _info_base(cal, corr, carril)
        eventos = _rellenar(_fusionar(_eventos(corr, cal, cals)), max_sep_m)
        pos, _, _ = _marco(cal.linea, np.array([s for s, _ in eventos]))
        for (s, motivo), (x, y) in zip(eventos, pos, strict=True):
            ancho = next((a for a0, a1, a in base if a0 <= s <= a1), base[-1][2])
            lon, lat = geo.punto_a_wgs84(float(x), float(y))
            salida.append(
                PuntoControl(
                    corr.nombre_osm,
                    cal.id,
                    float(s),
                    ancho.nom_m / 2,
                    ancho.nom_m / 2,
                    "lanes",
                    hoy,
                    "platinus",
                    True,
                    motivo,
                    lon,
                    lat,
                )
            )
    return sorted(salida, key=lambda p: (p.calzada_id, p.s_m))


# --- modelo de bordes ---
@dataclass
class Pieza:
    """Tramo de calzada con ancho, material y categoría homogéneos en origen (way × tramo entre puntos)."""

    calzada_id: str
    s0: float
    s1: float
    categoria: str
    fuente: str
    via: corridor.Via
    material: str
    base_semiancho_m: float | None  # solo sin puntos: semiancho constante del way


def _mas_debil(a: str, b: str) -> str:
    return a if PRIORIDAD[a] >= PRIORIDAD[b] else b


@dataclass
class ModeloCalzada:
    calzada: Calzada
    base: list[tuple[float, float, area.Ancho]]
    puntos: list[PuntoControl] = field(default_factory=list)  # usados, ordenados por s, sin duplicados
    escala_estimado: dict[str, float] = field(default_factory=lambda: {"nom": 1.0})

    def __post_init__(self) -> None:
        self.ks = np.array([p.s_m for p in self.puntos], dtype=float)
        self.kl = np.array([p.ancho_izq_m for p in self.puntos], dtype=float)
        self.kr = np.array([p.ancho_der_m for p in self.puntos], dtype=float)
        self._piezas: list[Pieza] | None = None

    def semianchos(self, s, pieza: Pieza | None = None, escala: float = 1.0):
        """(L, R) en las abscisas s. Con puntos: interpolación lineal, constante fuera del rango."""
        s = np.asarray(s, dtype=float)
        if len(self.ks):
            ai, ad = np.interp(s, self.ks, self.kl), np.interp(s, self.ks, self.kr)
            cat = None if pieza is None else pieza.categoria
        elif pieza is not None and pieza.base_semiancho_m is not None:
            ai = ad = np.full_like(s, pieza.base_semiancho_m)
            cat = pieza.categoria
        else:
            inicios = np.array([a for a, _, _ in self.base])
            w = np.array([a.nom_m / 2 for _, _, a in self.base])
            ai = ad = w[np.clip(np.searchsorted(inicios, s, side="right") - 1, 0, len(w) - 1)]
            cat = None
        if escala != 1.0 and cat in ("estimado", "inferido"):
            return ai * escala, ad * escala
        return ai, ad

    # tramos (s0, s1, categoría, fuente) entre puntos; None si no hay puntos (la categoría la da cada way)
    def tramos(self) -> list[tuple[float, float, str, str]] | None:
        if not len(self.ks):
            return None
        largo = self.calzada.longitud_m
        fuentes = [p.fuente for p in self.puntos]
        out: list[tuple[float, float, str, str]] = []
        for a, b, lado in ((0.0, self.ks[0], 0), (self.ks[-1], largo, -1)):
            if b - a <= 1e-6:
                continue
            f = fuentes[lado]
            if f not in MEDIDAS:
                out.append((a, b, "estimado", f))
                continue
            corte = min(config.HIB_EXTRAP_M, b - a)
            if lado == 0:
                out += [(b - corte, b, "inferido", f), (a, b - corte, "estimado", f)]
            else:
                out += [(a, a + corte, "inferido", f), (a + corte, b, "estimado", f)]
        for i in range(len(self.ks) - 1):
            a, b = float(self.ks[i]), float(self.ks[i + 1])
            fa, fb = fuentes[i], fuentes[i + 1]
            f = _mas_debil(fa, fb)
            if fa not in MEDIDAS or fb not in MEDIDAS:
                out.append((a, b, "estimado", f))
            elif b - a <= config.HIB_INTERP_MAX_M:
                out.append((a, b, "medido", f))
            else:
                d = b - a
                out += [
                    (a, a + d / 4, "medido", f),
                    (a + d / 4, b - d / 4, "estimado", f),
                    (b - d / 4, b, "medido", f),
                ]
        return sorted((t for t in out if t[1] - t[0] > 1e-6), key=lambda t: t[0])

    def piezas(self) -> list[Pieza]:
        if self._piezas is not None:
            return self._piezas
        largo = self.calzada.longitud_m
        tramos = self.tramos()
        cortes = {0.0, largo}
        for t in self.calzada.vias:
            cortes |= {min(max(t.s0, 0.0), largo), min(max(t.s1, 0.0), largo)}
        for t in tramos or []:
            cortes |= {t[0], t[1]}
        cortes_ord = sorted(cortes)
        piezas = []
        for a, b in zip(cortes_ord, cortes_ord[1:], strict=False):
            if b - a <= 1e-6:
                continue
            medio = (a + b) / 2
            ti = min(
                self.calzada.vias,
                key=lambda t: 0.0 if t.s0 <= medio <= t.s1 else min(abs(medio - t.s0), abs(medio - t.s1)),
            )
            ancho = next(an for (a0, _, an), tv in zip(self.base, self.calzada.vias, strict=True) if tv is ti)
            material = area.material_via(ti.via.tags)
            if tramos is None:
                medida = ancho.fuente == area.FUENTE_WIDTH
                piezas.append(
                    Pieza(
                        self.calzada.id,
                        a,
                        b,
                        "medido" if medida else "estimado",
                        "osm" if medida else "lanes",
                        ti.via,
                        material,
                        ancho.nom_m / 2,
                    )
                )
            else:
                _, _, cat, fuente = next(t for t in tramos if t[0] - 1e-6 <= medio <= t[1] + 1e-6)
                piezas.append(Pieza(self.calzada.id, a, b, cat, fuente, ti.via, material, None))
        self._piezas = piezas
        return piezas


@dataclass
class ModeloBordes:
    corredor: corridor.Corredor
    calzadas: dict[str, ModeloCalzada]
    usados: list[PuntoControl]
    descartados: list[tuple[PuntoControl, str]]

    def piezas(self) -> list[Pieza]:
        return [p for m in self.calzadas.values() for p in m.piezas()]


def _nombres_validos(corr: corridor.Corredor) -> set[str]:
    return {names.normalize(n) for n in [corr.nombre_consultado, corr.nombre_osm, *corr.nombres_fusionados]}


def modelo_bordes(
    corr: corridor.Corredor, puntos: list[PuntoControl] | None = None, *, ancho_carril_m: float | None = None
) -> ModeloBordes:
    """L(s), R(s) por calzada. Prioridad: campo/kml > imagen > osm > lanes. Los propuestos no se usan."""
    carril = config.ANCHO_CARRIL_M if ancho_carril_m is None else ancho_carril_m
    cals = {c.id: c for c in construir_calzadas(corr)}
    validos = _nombres_validos(corr)
    por_calzada: dict[str, list[PuntoControl]] = defaultdict(list)
    descartados = []
    for p in puntos or []:
        if p.propuesto:
            continue
        if names.normalize(p.vialidad) not in validos:
            descartados.append((p, "vialidad distinta del corredor"))
        elif p.calzada_id not in cals:
            descartados.append((p, "calzada_id inexistente"))
        elif p.s_m > cals[p.calzada_id].longitud_m + 1.0:
            descartados.append((p, "s_m fuera de la calzada"))
        else:
            por_calzada[p.calzada_id].append(p)
    usados, modelos = [], {}
    for cid, cal in cals.items():
        unicos: list[PuntoControl] = []
        for p in sorted(por_calzada.get(cid, []), key=lambda q: q.s_m):
            if unicos and abs(p.s_m - unicos[-1].s_m) < 0.5:  # misma estación: manda la fuente más confiable
                if PRIORIDAD[p.fuente] <= PRIORIDAD[unicos[-1].fuente]:
                    descartados.append((unicos[-1], "reemplazado por fuente de mayor prioridad"))
                    unicos[-1] = p
                else:
                    descartados.append((p, "duplicado de fuente de menor prioridad"))
            else:
                unicos.append(p)
        usados += unicos
        modelos[cid] = ModeloCalzada(cal, _info_base(cal, corr, carril), unicos)
    return ModeloBordes(corr, modelos, usados, descartados)


# --- polígonos ---
@dataclass
class _Mat:
    material: str


def _muestras(mod: ModeloCalzada, pieza: Pieza, escala: float):
    cal = mod.calzada
    n = max(1, math.ceil((pieza.s1 - pieza.s0) / config.HIB_PASO_POLIGONO_M - 1e-9))
    s = np.linspace(pieza.s0, pieza.s1, n + 1)
    pos, _, nor = _marco(cal.linea, s)
    ai, ad = mod.semianchos(s, pieza, escala)
    return pos + nor * ai[:, None], pos - nor * ad[:, None]


def _poligono(mod: ModeloCalzada, pieza: Pieza, escala: float):
    izq, der = _muestras(mod, pieza, escala)
    anillo = np.vstack([izq, der[::-1]])
    poli = Polygon(anillo)
    if poli.is_empty or poli.area <= 0:
        return Polygon()
    return geo.solo_poligonos(shapely.make_valid(poli))


def _escala(variante: str) -> float:
    lmin, lmax = config.RANGO_ANCHO_CARRIL_M
    return {"nom": 1.0, "min": lmin / config.ANCHO_CARRIL_M, "max": lmax / config.ANCHO_CARRIL_M}[variante]


def _poligonos_piezas(modelo: ModeloBordes, variante: str) -> list[tuple[Pieza, Polygon]]:
    escala = _escala(variante)
    return [(pz, _poligono(m, pz, escala)) for m in modelo.calzadas.values() for pz in m.piezas()]


def _superficie_y_categorias(piezas_poli, exclusion, ocupado):
    sup = area.calcular_superficie(
        [_Mat(pz.material) for pz, _ in piezas_poli], [g for _, g in piezas_poli], exclusion, ocupado
    )
    resto, por_cat = sup.asfalto, {}
    for cat in ("medido", "inferido", "estimado"):
        g = unary_union([p for pz, p in piezas_poli if pz.categoria == cat] or [Polygon()])
        por_cat[cat] = geo.solo_poligonos(resto.intersection(g))
        resto = resto.difference(g)
    por_cat["incierto"] = sup.no_confirmado
    return sup, por_cat


def poligonos(
    modelo: ModeloBordes,
    *,
    exclusion=None,
    ocupado=None,
    variante: str = "nom",
) -> dict:
    """Superficie sin doble conteo (calzadas del mismo sentido y cruces) y por categoría.

    Cada sentido es una calzada propia (dual carriageway OSM): el camellón queda fuera por construcción.
    Devuelve {superficie: area.Superficie, por_categoria: {cat: geom}, por_calzada: {id: geom}, piezas}.
    """
    piezas_poli = _poligonos_piezas(modelo, variante)
    sup, por_cat = _superficie_y_categorias(piezas_poli, exclusion, ocupado)
    por_calzada: dict[str, list] = defaultdict(list)
    for pz, g in piezas_poli:
        por_calzada[pz.calzada_id].append(g)
    return {
        "superficie": sup,
        "por_categoria": por_cat,
        "por_calzada": {k: unary_union(v) for k, v in por_calzada.items()},
        "piezas": piezas_poli,
    }


def bordes_geojson(modelo: ModeloBordes) -> dict:
    """FeatureCollection de bordes izq/der por pieza, con la fuente y categoría del tramo."""
    feats = []
    for m in modelo.calzadas.values():
        for pz in m.piezas():
            for lado, linea in zip(("izq", "der"), _muestras(m, pz, 1.0), strict=True):
                if len(linea) < 2:
                    continue
                feats.append(
                    {
                        "type": "Feature",
                        "geometry": geo.a_geojson(LineString(linea)),
                        "properties": {
                            "calzada_id": pz.calzada_id,
                            "via_id": pz.via.id,
                            "lado": lado,
                            "s0_m": round(pz.s0, 1),
                            "s1_m": round(pz.s1, 1),
                            "categoria": pz.categoria,
                            "fuente": pz.fuente,
                        },
                    }
                )
    return {"type": "FeatureCollection", "features": feats}


# --- puntos desde la imagen ---
def _utm_linea(geometria: dict) -> list[LineString]:
    partes = (
        geometria["coordinates"] if geometria["type"] == "MultiLineString" else [geometria["coordinates"]]
    )
    return [LineString(geo.a_utm([c[0] for c in p], [c[1] for c in p])) for p in partes if len(p) >= 2]


def puntos_desde_imagen(
    corr: corridor.Corredor,
    medicion_res: dict,
    *,
    paso_m: float = config.HIB_PASO_IMAGEN_M,
    fecha: str | None = None,
    estados: tuple[str, ...] = ("fiable",),
) -> list[PuntoControl]:
    """Puntos fuente=imagen donde ambos bordes de v5.1 tienen un estado de `estados`.

    Por defecto solo 'fiable' (borde visto); 'interpolado' = borde oculto interpolado (<= GAP_MAX_M).
    """
    fecha = fecha or medicion_res.get("fecha_imagen") or date.today().isoformat()
    bordes: dict[tuple[int, str], list[LineString]] = defaultdict(list)
    for f in (medicion_res.get("bordes_calzada") or {}).get("features", []):
        p = f["properties"]
        if p.get("estado") in estados and f.get("geometry"):
            bordes[(p["via_id"], p["lado"])] += _utm_linea(f["geometry"])
    puntos = []
    for cal in construir_calzadas(corr):
        lados: dict[str, list[LineString]] = {"izq": [], "der": []}
        for t in cal.vias:
            a, b = (
                cal.linea.project(Point(t.via.linea.coords[0])),
                cal.linea.project(Point(t.via.linea.coords[-1])),
            )
            invertida = b < a
            for lado in ("izq", "der"):
                destino = ("der" if lado == "izq" else "izq") if invertida else lado
                lados[destino] += bordes.get((t.via.id, lado), [])
        if not lados["izq"] or not lados["der"]:
            continue
        union = {k: unary_union(v) for k, v in lados.items()}
        s = np.arange(paso_m / 2, cal.longitud_m, paso_m)
        pos, _, nor = _marco(cal.linea, s)
        for si, p, n in zip(s, pos, nor, strict=True):
            d = {}
            for lado, signo in (("izq", 1.0), ("der", -1.0)):
                rayo = LineString([tuple(p), tuple(p + signo * n * config.HIB_RAYO_MAX_M)])
                cruce = rayo.intersection(union[lado])
                if not cruce.is_empty:
                    d[lado] = Point(*p).distance(cruce)
            if len(d) == 2 and d["izq"] > 0.2 and d["der"] > 0.2:
                lon, lat = geo.punto_a_wgs84(float(p[0]), float(p[1]))
                puntos.append(
                    PuntoControl(
                        corr.nombre_osm,
                        cal.id,
                        float(si),
                        d["izq"],
                        d["der"],
                        "imagen",
                        fecha,
                        "platinus-v5.1",
                        False,
                        "medición en imagen",
                        lon,
                        lat,
                    )
                )
    return puntos


# --- salida ---
def _r(v: float, nd: int = 2) -> float:
    return round(float(v), nd)


def _pendientes(propuestos: list[PuntoControl], usados: list[PuntoControl]) -> list[PuntoControl]:
    """Propuestos sin punto usado cerca (misma calzada, a menos de HIB_FUSION_PUNTOS_M·2)."""
    cerca = 2 * config.HIB_FUSION_PUNTOS_M
    return [
        p
        for p in propuestos
        if not any(u.calzada_id == p.calzada_id and abs(u.s_m - p.s_m) < cerca for u in usados)
    ]


def _segmentos(modelo: ModeloBordes, bufs: dict[str, list]) -> list[area.Segmento]:
    corr = modelo.corredor
    segs = []
    for i, (pz, _) in enumerate(bufs["nom"]):
        mod = modelo.calzadas[pz.calzada_id]
        largo = pz.s1 - pz.s0
        ancho = {v: (b[i][1].area / largo if largo > 0 else 0.0) for v, b in bufs.items()}
        km = sorted(corr.km(*mod.calzada.linea.interpolate(s).coords[0]) for s in (pz.s0, pz.s1))
        nl = area._numero(pz.via.tags.get("lanes"))
        segs.append(
            area.Segmento(
                id=f"{pz.calzada_id}:{pz.s0:.0f}-{pz.s1:.0f}",
                via_id=pz.via.id,
                sentido=corr.sentidos[pz.via.id],
                km_ini=km[0],
                km_fin=km[1],
                longitud_m=largo,
                carriles=round(nl) if nl else None,
                ancho_m=ancho["nom"],
                ancho_min_m=ancho["min"],
                ancho_max_m=ancho["max"],
                fuente_ancho=f"hibrido:{pz.categoria}:{pz.fuente}",
                confianza="media" if pz.categoria == "medido" else "baja",
                material=area.material_via(pz.via.tags),
                linea=substring(mod.calzada.linea, pz.s0, pz.s1),
            )
        )
    return segs


def medir_hibrido(
    nombre: str,
    puntos: list[PuntoControl] | None = None,
    *,
    orto=None,
    fetch: Callable[[str], dict] | None = None,
    consultar_exclusiones: bool | None = None,
    ancho_carril_m: float | None = None,
    max_sep_m: float = config.HIB_SEP_MAX_M,
    ocupado: dict | None = None,
) -> dict:
    """Forma de `pipeline.analyze` (una vialidad) más modo, m2_por_categoria, puntos_control, bordes."""
    carril = config.ANCHO_CARRIL_M if ancho_carril_m is None else ancho_carril_m
    corr = corridor.identificar(nombre, fetch=fetch) if fetch else corridor.identificar(nombre)
    puntos = list(puntos or [])
    extra_avisos, referencia = [], None
    if orto is not None:
        from . import medicion

        referencia = medicion.medir(nombre, orto, fetch=fetch) if fetch else medicion.medir(nombre, orto)
        imagen = puntos_desde_imagen(corr, referencia)
        if not imagen:
            extra_avisos.append("sin estaciones fiables en la imagen: no se generaron puntos fuente=imagen")
        puntos += imagen
    modelo = modelo_bordes(corr, puntos, ancho_carril_m=carril)
    for p, motivo in modelo.descartados:
        if motivo in ("vialidad distinta del corredor", "calzada_id inexistente", "s_m fuera de la calzada"):
            extra_avisos.append(f"punto de control descartado ({motivo}): {p.calzada_id} s={p.s_m:.0f} m")
    if not modelo.usados:
        extra_avisos.append("sin puntos de control: todo el corredor es 'estimado' (supuesto de carriles)")
    bufs = {v: _poligonos_piezas(modelo, v) for v in area.VARIANTES}
    fetch_ef = fetch or overpass.fetch
    avisos = list(corr.advertencias) + [AVISO_HIBRIDO] + extra_avisos
    bruto = unary_union([g for _, g in bufs["nom"]])
    por_tipo = pipeline._exclusiones(bruto, consultar_exclusiones, fetch_ef, avisos)
    excl = unary_union(list(por_tipo.values())) if por_tipo else None
    ocupado = ocupado if ocupado is not None else {v: Polygon() for v in area.VARIANTES}
    _, por_cat = _superficie_y_categorias(bufs["nom"], excl, ocupado["nom"])
    segmentos = _segmentos(modelo, bufs)
    preparada = (
        corr,
        carril,
        segmentos,
        {v: [g for _, g in b] for v, b in bufs.items()},
        avisos,
        por_tipo,
        excl,
    )
    v = pipeline.finalizar_vialidad(preparada, ocupado)
    v["fuentes"].append(
        "Anchos: puntos de control (campo/KML/imagen/OSM) interpolados; sin control: supuesto de carriles"
    )
    propuestos = proponer_puntos(corr, max_sep_m=max_sep_m, ancho_carril_m=carril)
    m2 = {c: _r(por_cat[c].area) for c in CATEGORIAS}
    extra = {
        "modo": "hibrido",
        "m2_por_categoria": m2,
        "puntos_control": {
            "usados": [p.a_geojson() for p in modelo.usados],
            "propuestos_pendientes": [p.a_geojson() for p in _pendientes(propuestos, modelo.usados)],
        },
        "bordes_calzada": bordes_geojson(modelo),
        "calzadas": {c: _r(m.calzada.longitud_m, 1) for c, m in modelo.calzadas.items()},
    }
    if referencia is not None:
        extra["referencia_imagen"] = {
            k: referencia.get(k) for k in ("asfalto_total_m2", "incierto_m2", "fuente_imagen", "fecha_imagen")
        }
    v.update(extra)
    return {
        "vialidades": [v],
        "totales": pipeline._totales([v]),
        "supuestos": config.supuestos(carril),
        "segmentacion_m": None,
        **extra,
    }


def medir(nombre: str, modo: str = "hibrido", **kw) -> dict:
    """Punto de entrada unificado: automatico (imagen, requiere `orto`), hibrido o estimado."""
    if modo == "automatico":
        from . import medicion

        orto = kw.pop("orto", None)
        if orto is None:
            raise ValueError("el modo automático requiere `orto` (ortofoto)")
        return {**medicion.medir(nombre, orto, **kw), "modo": "automatico"}
    if modo == "hibrido":
        return medir_hibrido(nombre, **kw)
    if modo == "estimado":
        return {**pipeline.analyze([nombre], **kw), "modo": "estimado"}
    raise ValueError(f"modo inválido {modo!r}; use uno de {MODOS}")
