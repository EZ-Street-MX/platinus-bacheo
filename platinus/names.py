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


def normalize(nombre: str) -> str:
    """Minúsculas, sin acentos ni puntuación, sin tipo de vía (si queda algo más)."""
    tokens = _tokens(nombre)
    sin_tipo = [t for t in tokens if t not in TIPOS_VIA]
    return " ".join(sin_tipo or tokens)


def token_distintivo(nombre: str) -> str:
    """Token más largo (≥3) que no sea conector; cadena vacía si no hay."""
    candidatos = [t for t in normalize(nombre).split() if t not in CONECTORES and len(t) >= 3]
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
