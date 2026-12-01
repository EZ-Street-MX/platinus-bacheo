"""Normalización y comparación de nombres de vialidades."""

import re
import unicodedata

from rapidfuzz import fuzz

TIPOS_VIA = frozenset(
    "bulevar boulevard blvd blvr bvd bulevard avenida av avda calle cll calzada calz carretera carr "
    "camino privada priv andador callejon periferico prolongacion prol libramiento".split()
)
CONECTORES = frozenset({"de", "del", "la", "las", "el", "los", "y", "e"})
_EQUIV = {"a": "aáàäâ", "e": "eéèëê", "i": "iíìïî", "o": "oóòöô", "u": "uúùüû", "n": "nñ"}


def quitar_acentos(texto: str) -> str:
    base = unicodedata.normalize("NFD", texto)
    return "".join(c for c in base if unicodedata.category(c) != "Mn")


def _tokens(nombre: str) -> list[str]:
    limpio = re.sub(r"[^a-z0-9]+", " ", quitar_acentos(nombre).lower())
    return limpio.split()


# Palabras que no identifican por sí solas una vía: si solo queda esto, el tipo es parte del nombre
# ("Periférico Sur", "Carretera Norte").
GENERICAS = frozenset("norte sur oriente poniente este oeste nte pte ote centro".split())


def normalize(nombre: str) -> str:
    """Minúsculas, sin acentos ni puntuación, sin tipo de vía (si queda algo distintivo)."""
    tokens = _tokens(nombre)
    sin_tipo = [t for t in tokens if t not in TIPOS_VIA]
    if not [t for t in sin_tipo if t not in GENERICAS and t not in CONECTORES]:
        return " ".join(tokens)
    return " ".join(sin_tipo)


def token_distintivo(nombre: str) -> str:
    """Token más largo (≥3) que no sea conector; cadena vacía si no hay."""
    candidatos = [
        t for t in normalize(nombre).split() if t not in CONECTORES and t not in GENERICAS and len(t) >= 3
    ]
    return max(candidatos, key=len, default="")


def regex_tolerante(token: str) -> str:
    """Regex para Overpass tolerante a acentos (ej. 'solidaridad'; 'peña' ~ 'pena')."""
    base = quitar_acentos(token).lower()
    partes = []
    for c in base:
        clase = _EQUIV.get(c)
        partes.append(f"[{clase}{clase.upper()}]" if clase else re.escape(c))
    return "".join(partes)


def puntaje(consulta: str, candidato: str) -> float:
    """Similitud 0-100 (rapidfuzz.token_set_ratio sobre nombres normalizados)."""
    return float(fuzz.token_set_ratio(normalize(consulta), normalize(candidato)))


_TIPOS_NORMALIZADOS = {
    "bulevar": "bulevar", "boulevard": "bulevar", "blvd": "bulevar", "blvr": "bulevar",
    "bulevard": "bulevar", "bvd": "bulevar", "avenida": "avenida", "av": "avenida", "avda": "avenida",
    "calle": "calle", "cll": "calle",
    "privada": "privada", "priv": "privada", "cerrada": "cerrada", "cda": "cerrada", "lateral": "lateral",
    "callejon": "callejon", "andador": "andador", "retorno": "retorno", "calzada": "calzada",
    "calz": "calzada", "periferico": "periferico", "carretera": "carretera", "carr": "carretera",
}
TIPOS_EXCLUIDOS_SIN_TIPO = frozenset({"privada", "cerrada", "callejon", "andador", "retorno", "lateral"})


def tipo_via(nombre: str) -> str | None:
    """Tipo de vía normalizado (primer token reconocido) o None."""
    for t in _tokens(nombre):
        if t in _TIPOS_NORMALIZADOS:
            return _TIPOS_NORMALIZADOS[t]
    return None


def tipo_compatible(consulta: str, candidato: str) -> bool:
    tq, tc = tipo_via(consulta), tipo_via(candidato)
    if tq:
        return tc is None or tc == tq
    return tc not in TIPOS_EXCLUIDOS_SIN_TIPO
