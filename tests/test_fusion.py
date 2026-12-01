from platinus import corridor
from platinus.corridor import Via


def via(id_, x0, x1, y=0.0, **tags):
    return Via(id_, {"highway": "primary", **tags}, [id_ * 10, id_ * 10 + 1], [(x0, y), (x1, y)])


def test_fusiona_variantes_conectadas_semilla_mas_larga():
    vs = [
        via(1, 0, 500, name="Boulevard Juan Navarrete"),
        via(2, 520, 3000, name="Navarrete"),
        via(3, 3010, 3300, name="Calle Juan Navarrete"),
    ]
    c = corridor.candidatos(vs, "Bulevar Juan Navarrete")
    assert c[0].nombre == "Navarrete"
    assert set(c[0].fusionados) == {"Navarrete", "Boulevard Juan Navarrete"}
    assert round(c[0].longitud_m) == 2980
    assert [x.nombre for x in c[1:]] == ["Calle Juan Navarrete"]


def test_homonima_lejana_no_se_fusiona():
    vs = [via(1, 0, 1000, name="Boulevard Morelos"), via(2, 0, 400, y=5000, name="Morelos")]
    c = corridor.candidatos(vs, "Bulevar Morelos")
    assert c[0].fusionados == ["Boulevard Morelos"]
    assert c[1].nombre == "Morelos"


def test_otro_tipo_descartado_aunque_conecte():
    vs = [via(1, 0, 500, name="Boulevard X Largo"), via(2, 505, 4000, name="Calle X Largo")]
    c = corridor.candidatos(vs, "Bulevar X Largo")
    assert c[0].nombre == "Boulevard X Largo" and c[0].fusionados == ["Boulevard X Largo"]


def test_sin_tipo_en_consulta_excluye_privadas():
    vs = [via(1, 0, 500, name="Calle Ruiz"), via(2, 505, 900, name="Privada Ruiz")]
    c = corridor.candidatos(vs, "Ruiz")
    assert c[0].fusionados == ["Calle Ruiz"]
