"""Identificación del corredor: ways OSM, eje principal, sentidos, inicio/fin y cruces (METODOLOGIA §1-2)."""

import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from shapely.geometry import LineString
from shapely.ops import unary_union

from . import alias as alias_mod
from . import config, geo, indice, names, overpass

SENT_AB = "A→B"
SENT_BA = "B→A"
SENT_AMBOS = "ambos"
SENT_ENLACE = "enlace"
SENT_OTRO = "otro"  # oneway cerrado (p. ej. glorieta): no suma a sentidos
_ONEWAY_SI = {"yes", "true", "1"}
_ONEWAY_INV = {"-1", "reverse"}


class ViaNoEncontrada(LookupError):
    """Overpass no devolvió vialidades vehiculares con ese nombre."""


@dataclass
class Via:
    """Un way OSM proyectado a UTM."""

    id: int
    tags: dict
    nodos: list[int]
    xy: list[tuple[float, float]]
    linea: LineString | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        if len(self.xy) >= 2:
            self.linea = LineString(self.xy)

    @property
    def nombre(self) -> str:
        return self.tags.get("name", "")

    @property
    def clase(self) -> str:
        return self.tags.get("highway", "")

    @property
    def es_enlace(self) -> bool:
        return self.clase.endswith("_link")

    @property
    def longitud_m(self) -> float:
        return self.linea.length if self.linea else 0.0


@dataclass(frozen=True)
class Eje:
    cx: float
    cy: float
    ux: float
    uy: float

    def t(self, x: float, y: float) -> float:
        """Coordenada (m) sobre el eje."""
        return (x - self.cx) * self.ux + (y - self.cy) * self.uy


@dataclass
class Candidato:
    nombre: str
    puntaje: float
    longitud_m: float
    vias: list[Via]
    fusionados: list[str] = field(default_factory=list)


@dataclass
class Cruce:
    nombre: str
    clase: str
    xy: tuple[float, float]
    t_m: float


@dataclass
class Corredor:
    nombre_consultado: str
    nombre_osm: str
    puntaje: float
    alternativas: list[dict]
    vias: list[Via]
    sentidos: dict[int, str]
    eje: Eje
    t_min_m: float
    inicio_xy: tuple[float, float]
    fin_xy: tuple[float, float]
    cruce_inicial: str
    cruce_final: str
    cruces: list[Cruce]
    longitud_por_sentido_m: dict[str, float]
    longitud_corredor_m: float
    meta: dict
    advertencias: list[str] = field(default_factory=list)
    nombres_fusionados: list[str] = field(default_factory=list)

    def km(self, x: float, y: float) -> float:
        """Distancia (km) desde el extremo A, proyectada sobre el eje."""
        return (self.eje.t(x, y) - self.t_min_m) / 1000.0


def consulta(regex: str, ciudad: str = config.CIUDAD) -> str:
    bbox = ",".join(f"{v:.3f}" for v in config.BBOX_CIUDAD)  # mancha urbana de Hermosillo
    return (
        "[out:json][timeout:180];"
        f'way["highway"]["name"~"{regex}",i]({bbox})->.t;'
        ".t out body geom;"
        "node(w.t)->.n;"
        'way(bn.n)["highway"]["name"]->.x;'
        "(.x; - .t;)->.x;"
        ".x out body;"
    )


def parsear(data: dict) -> tuple[list[Via], list[Via]]:
    """(ways objetivo con geometría, ways con nombre que comparten nodos)."""
    objetivos, otros = [], []
    for el in data.get("elements", []):
        if el.get("type") != "way":
            continue
        tags, nodos = el.get("tags", {}), el.get("nodes", [])
        if el.get("geometry"):
            xy = geo.a_utm([p["lon"] for p in el["geometry"]], [p["lat"] for p in el["geometry"]])
            objetivos.append(Via(el["id"], tags, nodos, xy))
        else:
            otros.append(Via(el["id"], tags, nodos, []))
    return objetivos, otros


def _candidato_alias(vias: list[Via], alias: alias_mod.Alias) -> Candidato | None:
    """Corredor explícito de un alias: vías con esos nombres o way_ids (sin heurística de proximidad)."""
    propios = {names.normalize(n) for n in alias.nombres_osm}
    sel = [
        v
        for v in vias
        if v.linea is not None
        and v.clase in config.CLASES_INCLUIDAS
        and (v.id in alias.way_ids or (v.nombre and names.normalize(v.nombre) in propios))
    ]
    if not sel:
        return None
    sel = [Via(v.id, {**v.tags, "name": v.nombre or alias.nombre_osm}, v.nodos, v.xy) for v in sel]
    fusionados = sorted({v.nombre for v in sel})
    return Candidato(alias.nombre_osm, 100.0, sum(v.longitud_m for v in sel), sel, fusionados)


def candidatos(
    vias: list[Via], consulta_nombre: str, alias: alias_mod.Alias | None = None
) -> list[Candidato]:
    """Agrupa por `name` exacto y ordena por puntaje, coincidencia exacta normalizada y longitud."""
    normal = _candidatos(vias, consulta_nombre)
    forzado = _candidato_alias(vias, alias) if alias else None
    if forzado is None:
        return normal
    ids = {v.id for v in forzado.vias}
    resto = [c for c in normal if not {v.id for v in c.vias} <= ids]
    return [forzado] + resto


def _candidatos(vias: list[Via], consulta_nombre: str) -> list[Candidato]:
    grupos: dict[str, list[Via]] = defaultdict(list)
    for v in vias:
        if v.nombre and v.clase in config.CLASES_INCLUIDAS and v.linea is not None:
            grupos[v.nombre].append(v)
    objetivo = names.normalize(consulta_nombre)
    lista = [
        Candidato(n, names.puntaje(consulta_nombre, n), sum(v.longitud_m for v in vs), vs)
        for n, vs in grupos.items()
    ]
    lista.sort(key=lambda c: (-c.puntaje, names.normalize(c.nombre) != objetivo, -c.longitud_m))
    admisibles = [
        c
        for c in lista
        if c.puntaje >= config.UMBRAL_ADMISIBLE and names.tipo_compatible(consulta_nombre, c.nombre)
    ]
    if not admisibles:
        return lista
    semilla = max(admisibles, key=lambda c: c.longitud_m)
    usados = [semilla]
    geom = unary_union([v.linea for v in semilla.vias])
    pendientes = [c for c in admisibles if c is not semilla]
    añadido = True
    while añadido:
        añadido = False
        for c in list(pendientes):
            if any(geom.distance(v.linea) <= config.TOLERANCIA_FUSION_M for v in c.vias):
                usados.append(c)
                pendientes.remove(c)
                geom = unary_union([geom, *[v.linea for v in c.vias]])
                añadido = True
    fusion = Candidato(
        semilla.nombre,
        semilla.puntaje,
        sum(c.longitud_m for c in usados),
        [v for c in usados for v in c.vias],
        [c.nombre for c in usados],
    )
    return [fusion] + [c for c in lista if c not in usados]


def eje_principal(puntos: list[tuple[float, float]]) -> Eje:
    """PCA 2D. Signo: componente dominante positiva (A = oeste/sur, B = este/norte)."""
    n = len(puntos)
    cx = sum(p[0] for p in puntos) / n
    cy = sum(p[1] for p in puntos) / n
    sxx = sum((p[0] - cx) ** 2 for p in puntos)
    syy = sum((p[1] - cy) ** 2 for p in puntos)
    sxy = sum((p[0] - cx) * (p[1] - cy) for p in puntos)
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)
    ux, uy = math.cos(theta), math.sin(theta)
    dominante = ux if abs(ux) >= abs(uy) else uy
    if dominante < 0:
        ux, uy = -ux, -uy
    return Eje(cx, cy, ux, uy)


def asignar_sentido(via: Via, eje: Eje) -> str:
    """Sentido de circulación respecto del eje (METODOLOGIA §2)."""
    if via.es_enlace:
        return SENT_ENLACE
    oneway = via.tags.get("oneway", "")
    if via.tags.get("junction") in {"roundabout", "circular"} and not oneway:
        oneway = "yes"
    if oneway not in _ONEWAY_SI | _ONEWAY_INV:
        return SENT_AMBOS
    (x0, y0), (x1, y1) = via.xy[0], via.xy[-1]
    if oneway in _ONEWAY_INV:
        x0, y0, x1, y1 = x1, y1, x0, y0
    if math.hypot(x1 - x0, y1 - y0) < 1.0:
        return SENT_OTRO
    return SENT_AB if (x1 - x0) * eje.ux + (y1 - y0) * eje.uy >= 0 else SENT_BA


def longitudes_por_sentido(vias: list[Via], sentidos: dict[int, str]) -> dict[str, float]:
    """Σ longitudes por sentido; doble sentido cuenta en ambos; enlaces y 'otro' no suman."""
    largo = {SENT_AB: 0.0, SENT_BA: 0.0}
    for v in vias:
        s = sentidos[v.id]
        if s in largo:
            largo[s] += v.longitud_m
        elif s == SENT_AMBOS:
            largo[SENT_AB] += v.longitud_m
            largo[SENT_BA] += v.longitud_m
    return largo


def longitud_corredor(por_sentido: dict[str, float]) -> float:
    """Promedio de los sentidos con longitud > 0."""
    activos = [m for m in por_sentido.values() if m > 0]
    return sum(activos) / len(activos) if activos else 0.0


def cruces_crudos(vias: list[Via], otras: list[Via], nombre_osm: str | set[str], eje: Eje) -> list[Cruce]:
    """Un cruce por (nodo compartido, vía con otro nombre)."""
    propios = {nombre_osm} if isinstance(nombre_osm, str) else nombre_osm
    nodo_xy = {n: xy for v in vias for n, xy in zip(v.nodos, v.xy, strict=False)}
    salida = []
    for o in otras:
        if o.clase not in config.CLASES_INCLUIDAS or not o.nombre or o.nombre in propios:
            continue
        for n in sorted(set(o.nodos) & nodo_xy.keys()):
            xy = nodo_xy[n]
            salida.append(Cruce(o.nombre, o.clase, xy, eje.t(*xy)))
    return sorted(salida, key=lambda c: (c.t_m, c.nombre))


def fusionar_cruces(crudos: list[Cruce]) -> list[Cruce]:
    """Cruces del mismo nombre a < FUSION_CRUCES_M se consideran uno (calzadas paralelas)."""
    fusion: list[Cruce] = []
    for c in crudos:
        previo = next(
            (f for f in reversed(fusion) if f.nombre == c.nombre and c.t_m - f.t_m < config.FUSION_CRUCES_M),
            None,
        )
        if previo is None:
            fusion.append(c)
    return fusion


def cruce_cercano(crudos: list[Cruce], extremo_xy: tuple[float, float]) -> str:
    """Nombre de la vía cuyo nodo está más cerca del extremo (≤ TOLERANCIA_CRUCE_M)."""
    mejor, dist_min = None, config.TOLERANCIA_CRUCE_M
    for c in crudos:
        d = math.hypot(c.xy[0] - extremo_xy[0], c.xy[1] - extremo_xy[1])
        if d <= dist_min:
            mejor, dist_min = c, d
    return mejor.nombre if mejor else "sin cruce identificado"


def extremos(vias: list[Via], eje: Eje) -> tuple[tuple[float, float], tuple[float, float]]:
    base = [v for v in vias if not v.es_enlace] or vias
    pts = [p for v in base for p in v.xy]
    return min(pts, key=lambda p: eje.t(*p)), max(pts, key=lambda p: eje.t(*p))


def _componentes(vias: list[Via], tolerancia_m: float = 40.0) -> int:
    """Tramos separados por más de `tolerancia_m` (calzadas paralelas con camellón no comparten nodos)."""
    lineas = [v.linea for v in vias if v.linea is not None]
    if not lineas:
        return 0
    union = unary_union(lineas).buffer(tolerancia_m)
    return len(getattr(union, "geoms", [union]))


def _advertencias(cand: Candidato, por_sentido: dict[str, float], vias: list[Via]) -> list[str]:
    avisos = []
    if cand.puntaje < config.UMBRAL_COINCIDENCIA:
        avisos.append(f"coincidencia dudosa (puntaje {cand.puntaje:.0f} < {config.UMBRAL_COINCIDENCIA})")
    activos = sorted(m for m in por_sentido.values() if m > 0)
    if len(activos) == 2 and (activos[1] - activos[0]) / activos[1] * 100 > config.DIF_SENTIDOS_PCT:
        avisos.append(
            f"longitudes por sentido difieren más de {config.DIF_SENTIDOS_PCT:.0f} % "
            f"(A→B {por_sentido[SENT_AB]:.0f} m, B→A {por_sentido[SENT_BA]:.0f} m)"
        )
    if (n := _componentes(vias)) > 1:
        avisos.append(f"el nombre aparece en {n} tramos no conectados entre sí")
    if len(cand.fusionados) > 1:
        avisos.append("tramos fusionados por nombre: " + "; ".join(cand.fusionados))
    return avisos


def construir(nombre: str, cands: list[Candidato], otras: list[Via], meta: dict) -> Corredor:
    mejor = cands[0]
    vias = mejor.vias
    base = [v for v in vias if not v.es_enlace] or vias
    eje = eje_principal([p for v in base for p in v.xy])
    sentidos = {v.id: asignar_sentido(v, eje) for v in vias}
    por_sentido = longitudes_por_sentido(vias, sentidos)
    ini, fin = extremos(vias, eje)
    crudos = cruces_crudos(vias, otras, set(mejor.fusionados) | {mejor.nombre}, eje)
    return Corredor(
        nombre_consultado=nombre,
        nombre_osm=mejor.nombre,
        puntaje=mejor.puntaje,
        alternativas=[
            {"nombre": c.nombre, "puntaje": round(c.puntaje, 1), "longitud_m": round(c.longitud_m, 1)}
            for c in cands[1:11]
        ],
        vias=vias,
        sentidos=sentidos,
        eje=eje,
        t_min_m=eje.t(*ini),
        inicio_xy=ini,
        fin_xy=fin,
        cruce_inicial=cruce_cercano(crudos, ini),
        cruce_final=cruce_cercano(crudos, fin),
        cruces=fusionar_cruces(crudos),
        longitud_por_sentido_m=por_sentido,
        longitud_corredor_m=longitud_corredor(por_sentido) or sum(v.longitud_m for v in vias if v.es_enlace),
        meta=meta,
        advertencias=_advertencias(mejor, por_sentido, vias),
        nombres_fusionados=list(mejor.fusionados) or [mejor.nombre],
    )


def identificar(
    nombre: str, *, ciudad: str = config.CIUDAD, fetch: Callable[[str], dict] = overpass.fetch
) -> Corredor:
    token = names.token_distintivo(nombre)
    if not token:
        raise ViaNoEncontrada(f"nombre sin token distintivo: {nombre!r}")
    desde_indice = fetch is overpass.fetch and ciudad == config.CIUDAD and config.RUTA_INDICE.is_file()
    if desde_indice:
        data = indice.buscar(nombre)
    else:
        data = fetch(consulta(names.regex_tolerante(token), ciudad))
    objetivos, otras = parsear(data)
    cands = candidatos(objetivos, nombre, alias_mod.resolver(nombre) if desde_indice else None)
    if not cands:
        raise ViaNoEncontrada(f"sin vialidades vehiculares OSM para {nombre!r} en {ciudad}")
    meta = {
        **data.get("_platinus", {}),
        "osm_base": data.get("osm3s", {}).get("timestamp_osm_base"),
    }
    return construir(nombre, cands, otras, meta)
