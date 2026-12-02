"""Genera resultados SINTÉTICOS (no son mediciones) para probar el mapa de diagnóstico.

Uso: python -m scripts.demo_mapa   (escribe en PLATINUS_DATA_DIR/resultados, versiones `anterior` y `nuevo`)
"""

from __future__ import annotations

from platinus import mapa

NOMBRE = "DEMO sintético"
X0, Y0 = -110.9700, 29.0900  # Hermosillo (grados)


def _caja(x, w, y=0.0, h=0.00012):
    a, b = X0 + x, Y0 + y
    return [[[a, b], [a + w, b], [a + w, b + h], [a, b + h], [a, b]]]


def _f(coords, **props):
    return {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": coords}}


def resultado(nuevo: bool) -> dict:
    img = {"fuente": "ortofoto sintética", "fecha": "2024-03-01"}
    gc = {
        "medido": {"type": "FeatureCollection", "features": [_f(_caja(0, 0.002))]},
        "inferido": {"type": "FeatureCollection", "features": [_f(_caja(0.002, 0.0008), **img)]},
        "estimado": {"type": "FeatureCollection", "features": [_f(_caja(0.0028, 0.0012))]},
        "incierto": {"type": "FeatureCollection", "features": [
            _f(_caja(0.004, 0.0006), causa="sombra de arbolado", metodos=["SAM2", "multitemporal"],
               acuerdo={"SAM2": "asfalto", "U-Net": "sombra"}, confianza=0.41, **img),
            _f(_caja(0.0046, 0.0006), confianza=0.2),  # sin diagnóstico: el panel lo indica
        ]},
        "excluido": {"type": "FeatureCollection", "features": [_f(_caja(0, 0.0046, y=0.00016, h=0.00004))]},
    }
    if nuevo:  # el motor nuevo explica y mide más
        gc["medido"]["features"].append(_f(_caja(0.004, 0.0006, y=0.0), **img))
        gc["incierto"]["features"].pop(0)
    meta = {k: {"modo": "SINTÉTICO", **img} for k in gc}
    m2 = {"medido": 700.0 if nuevo else 560.0, "inferido": 90.0, "estimado": 120.0,
          "incierto": 60.0 if nuevo else 130.0}  # fmt: skip
    v = {"nombre_osm": NOMBRE, "modo": "unificado", "m2_por_categoria": m2, "categorias_meta": meta,
         "geometrias_categorias": gc, "advertencias": ["datos SINTÉTICOS de demostración, no medición"]}
    return {"vialidades": [v], "modo": "unificado"}


def main() -> None:
    for motor, nuevo in (("anterior", False), ("nuevo", True)):
        print(mapa.guardar(NOMBRE, resultado(nuevo), motor))


if __name__ == "__main__":
    main()
