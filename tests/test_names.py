import re

from platinus import names


def test_normalize_quita_tipo_y_acentos():
    assert names.normalize("Bulevar Solidaridad") == "solidaridad"
    assert names.normalize("Blvd. Luis Encinas") == "luis encinas"
    assert names.normalize("Avenida Niños Héroes") == "ninos heroes"
    assert names.normalize("Calle") == "calle"  # no queda vacío


def test_token_distintivo():
    assert names.token_distintivo("Bulevar Luis Encinas") == "encinas"
    assert names.token_distintivo("Calzada de los Ángeles") == "angeles"
    assert names.token_distintivo("de la") == ""


def test_regex_tolerante_a_acentos():
    rx = names.regex_tolerante("pena")
    for texto in ("Peña", "Pena", "PEÑA", "Calle Peña Blanca"):
        assert re.search(rx, texto, re.IGNORECASE)
    assert re.search(names.regex_tolerante("angeles"), "Los Ángeles", re.IGNORECASE)
    assert not re.search(rx, "Pino", re.IGNORECASE)


def test_puntaje():
    assert names.puntaje("Bulevar Solidaridad", "Boulevard Solidaridad") == 100
    assert names.puntaje("Bulevar Solidaridad", "Calle Hidalgo") < 80


def test_tipo_es_parte_del_nombre_si_el_resto_es_generico():
    from platinus import names

    assert names.token_distintivo("Periférico Sur") == "periferico"
    assert names.puntaje("Periférico Sur", "Periferico Sur") == 100
    assert names.puntaje("Periférico Sur", "Paseo Rio Sonora Sur") < 80
    assert names.token_distintivo("Bulevar Solidaridad") == "solidaridad"
