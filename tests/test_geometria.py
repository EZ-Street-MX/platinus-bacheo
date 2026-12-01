import math

from shapely.geometry import LineString, box

from platinus import area
from platinus.area import Segmento


def seg(linea, ancho_m, material=area.ASFALTO, id_="s"):
    return Segmento(
        id=id_, via_id=1, sentido="ambos", km_ini=0, km_fin=1, longitud_m=linea.length, carriles=None,
        ancho_m=ancho_m, ancho_min_m=ancho_m, ancho_max_m=ancho_m, fuente_ancho="test",
        confianza="media", material=material, linea=linea,
    )  # fmt: skip


def superficie(segmentos, **kw):
    return area.calcular_superficie(segmentos, area.buffers(segmentos, "nom"), **kw)


def casi(a, b, rel):
    assert abs(a - b) <= rel * abs(b), f"{a} vs {b} (rel {abs(a - b) / b:.2e})"


def test_rectangulo_largo_por_ancho():
    s = seg(LineString([(0, 0), (1000, 0)]), 7.0)
    casi(superficie([s]).bruto.area, 1000 * 7.0, 1e-4)  # 0.01 %


def test_dos_calzadas_paralelas_no_cuentan_camellon():
    a = seg(LineString([(0, 10), (1000, 10)]), 7.0, id_="a")
    b = seg(LineString([(0, -10), (1000, -10)]), 7.0, id_="b")
    sup = superficie([a, b])
    casi(sup.bruto.area, 2 * 1000 * 7.0, 1e-4)
    camellon = box(0, -6.5, 1000, 6.5)  # entre calzadas: 20 - 7 = 13 m
    assert sup.bruto.intersection(camellon).area < 1e-6


def test_cruce_en_x_sin_doble_conteo():
    h = seg(LineString([(-500, 0), (500, 0)]), 7.0, id_="h")
    v = seg(LineString([(0, -500), (0, 500)]), 7.0, id_="v")
    casi(superficie([h, v]).bruto.area, 2 * 1000 * 7.0 - 7.0**2, 1e-6)


def test_cruce_se_asigna_a_la_primera_vialidad():
    h = seg(LineString([(-500, 0), (500, 0)]), 7.0, id_="h")
    v = seg(LineString([(0, -500), (0, 500)]), 7.0, id_="v")
    primera = superficie([h])
    segunda = superficie([v], ocupado=primera.bruto)
    casi(segunda.compartida.area, 49.0, 1e-6)
    casi(segunda.asfalto.area, 7000.0 - 49.0, 1e-6)


def _arco(radio_m, grados, paso_m=1.0):
    n = int(math.radians(grados) * radio_m / paso_m)
    return LineString(
        [
            (
                radio_m * math.cos(math.radians(grados) * i / n),
                radio_m * math.sin(math.radians(grados) * i / n),
            )
            for i in range(n + 1)
        ]
    )


# Sector anular analítico: A = θ·r·w. Tolerancia explícita 0.05 % (polilínea a 2 m, r=200 m).
TOL_CURVA = 5e-4


def test_curva_circular_vs_sector_anular():
    radio, ancho, grados = 200.0, 7.0, 90.0
    analitica = math.radians(grados) * radio * ancho
    casi(superficie([seg(_arco(radio, grados), ancho)]).bruto.area, analitica, TOL_CURVA)


def test_curva_segmentada_cada_100m_conserva_area():
    radio, ancho, grados = 200.0, 7.0, 90.0
    analitica = math.radians(grados) * radio * ancho
    piezas = [seg(p, ancho, id_=str(i)) for i, p in enumerate(area.cortar(_arco(radio, grados), 100.0))]
    assert len(piezas) == 4
    casi(superficie(piezas).bruto.area, analitica, TOL_CURVA)


def test_exclusion_y_material_suman_bruto():
    a = seg(LineString([(0, 0), (1000, 0)]), 7.0, area.ASFALTO, "a")
    c = seg(LineString([(0, 20), (1000, 20)]), 7.0, area.CONCRETO, "c")
    n = seg(LineString([(0, 40), (1000, 40)]), 7.0, area.NO_CONFIRMADO, "n")
    sup = superficie([a, c, n], exclusion=box(0, -50, 100, 50))
    total = sup.asfalto.area + sup.concreto.area + sup.no_confirmado.area + sup.excluida.area
    casi(total, sup.bruto.area, 1e-9)
    casi(sup.excluida.area, 3 * 100 * 7.0, 1e-6)
    casi(sup.asfalto.area, 900 * 7.0, 1e-6)


def test_ancho_prioridad_y_confianza():
    rango = (3.0, 3.5)
    w = area.ancho_via({"highway": "primary", "width": "12 m", "lanes": "4"}, False, 3.25, rango)
    assert (w.nom_m, w.fuente, w.confianza) == (12.0, area.FUENTE_WIDTH, "media")
    lanes = area.ancho_via({"highway": "primary", "lanes": "2"}, False, 3.25, rango)
    assert (lanes.nom_m, lanes.min_m, lanes.max_m, lanes.confianza) == (6.5, 6.0, 7.0, "baja")
    clase = area.ancho_via({"highway": "primary"}, True, 3.25, rango)
    assert (clase.carriles, clase.nom_m, clase.confianza) == (6, 19.5, "muy_baja")


def test_material():
    assert area.material_via({"surface": "asphalt"}) == area.ASFALTO
    assert area.material_via({"surface": "concrete:plates"}) == area.CONCRETO
    assert area.material_via({"surface": "paved"}) == area.NO_CONFIRMADO
    assert area.material_via({}) == area.NO_CONFIRMADO
