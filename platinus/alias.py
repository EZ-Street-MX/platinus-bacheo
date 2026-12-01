"""Alias de vialidades: nombre consultado -> nombres OSM y/o way_ids (tabla versionada, issue #125).

Solo se usa con el índice local. Un alias es autoritativo: el corredor se arma con exactamente las
vías que nombra (sin heurística de proximidad). Cada entrada lleva evidencia y confianza; evidencia
completa en docs/research/alias-vialidades.md. No son mediciones: solo identificación de la vía.
"""

from dataclasses import dataclass

from . import names

VERSION = 1  # subir al cambiar la tabla (invalida cachés derivadas por quien las use)


@dataclass(frozen=True)
class Alias:
    nombre_osm: str  # nombre que se muestra para el corredor
    nombres_osm: tuple[str, ...] = ()  # `name`/`alt_name` OSM (se normalizan como en el índice)
    way_ids: tuple[int, ...] = ()  # ways OSM (también sin nombre)
    evidencia: str = ""
    confianza: str = "alta"


ALIAS: dict[str, Alias] = {
    names.normalize("Boulevard Ganaderos"): Alias(
        nombre_osm="Boulevard Ganaderos (inferido: MEX 16 junto a ExpoGan/Perisur)",
        way_ids=(322148348, 28714829, 31701441, 28714828),
        evidencia=(
            "No hay name/alt_name/old_name 'Ganaderos' en OSM (PBF Sonora, Nominatim vacío). Único dato: "
            "way 1143831877 (City Express) con addr:street 'De los Ganaderos, Perisur' y ExpoGan/Unión "
            "Ganadera en Periférico Oriente (nº 1000-1248); la vía vehicular más cercana es el tramo "
            "MEX 16 del Periférico Oriente (dos calzadas, una sin nombre)."
        ),
        confianza="baja",
    ),
    names.normalize("Boulevard Kino"): Alias(
        nombre_osm="Bulevard Eusebio Kino",
        nombres_osm=("Bulevard Eusebio Kino",),
        way_ids=(28813692,),
        evidencia="Way 28813692 'Boulevard Enrique Mazón López' (MEX 15) lleva alt_name Eusebio Kino: "
        "es la prolongación de la misma vía.",
    ),
    names.normalize("Boulevard Real del Arco"): Alias(
        nombre_osm="Avenida Real del Arco",
        nombres_osm=("Avenida Real del Arco", "Real del Arco"),
        evidencia="OSM parte la vía en 'Avenida Real del Arco' (terciaria, 2.8 km) y "
        "'Real del Arco' (residencial, 2 ways).",
    ),
}


def resolver(nombre: str) -> Alias | None:
    return ALIAS.get(names.normalize(nombre))
