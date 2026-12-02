"""Test de CÓDIGO del banco común con datos sintéticos. No mide precisión de ningún método (sintético != real)."""

import numpy as np

from scripts import banco_comun as bc


def _ref(pos, valida=None, ambito="ventana", tiene=True):
    valida = np.ones_like(pos) if valida is None else valida
    return bc.Referencia("sintetica", ambito, valida, pos, tiene)


def test_metricas_con_positivos():
    pos = np.zeros((40, 40), bool)
    pos[10:30, 10:30] = True
    pred = np.zeros((40, 40), np.uint8)
    pred[10:30, 10:34] = 1  # 80 px de más
    m = bc.metricas(pred, None, _ref(pos), np.ones_like(pos))
    assert m["error_sup_m2"] == 80 and m["fp_m2"] == 80 and m["fn_m2"] == 0
    assert m["iou"] == round(400 / 480, 4) and m["recall"] == 1.0
    assert 0 < m["borde_m"] < 3  # el borde lateral desplazado 4 px domina


def test_solo_negativos_no_inventa_positivos():
    neg = np.zeros((20, 20), bool)
    neg[:10] = True
    pred = np.zeros((20, 20), np.uint8)
    pred[:5] = 1
    inf = np.zeros((20, 20), bool)
    inf[:2] = True
    m = bc.metricas(pred, inf, _ref(np.zeros_like(neg), neg, tiene=False), np.ones_like(neg))
    assert m["fp_en_negativos_pct"] == 50.0 and m["contradice_inferido_m2"] == 40
    assert "iou" not in m and "error_sup_pct" not in m


def test_incierto_y_ambito_corredor():
    cor = np.zeros((10, 10), bool)
    cor[:, :5] = True
    pred = np.zeros((10, 10), np.uint8)  # todo desconocido
    m = bc.metricas(pred, None, _ref(np.zeros_like(cor), cor, "corredor", False), cor)
    assert m["incierto_pct"] == 100.0 and m["area_pred_m2"] == 0


def test_dist_borde_identica_es_cero():
    a = np.zeros((30, 30), bool)
    a[5:20, 5:20] = True
    assert bc._dist_borde(a, a) == 0.0


def test_resumen_bootstrap_conglomerados_reproducible():
    filas = [
        {
            "particion": "evaluacion",
            "referencia": "r",
            "calle": c,
            "fp_en_negativos_m2": 5,
            "neg_ref_m2": 100,
            "error_sup_m2": "",
            "pos_ref_m2": "",
        }
        for c in "abc"
        for _ in range(2)
    ]
    r1, r2 = bc.resumen(filas, reps=200), bc.resumen(filas, reps=200)
    assert (
        r1 == r2 and r1["evaluacion|r"]["fp_neg"]["valor_pct"] == 5.0 and r1["evaluacion|r"]["n_calles"] == 3
    )
    assert "error_sup_pct" not in r1["evaluacion|r"]


def test_particion_registrada_es_por_calle_y_sin_traslape():
    if not bc.PARTICION.exists():
        return
    vs = bc.cargar_particion()
    part = {}
    for v in vs:
        assert part.setdefault(v.calle, v.particion) == v.particion
    for i, a in enumerate(vs):
        for b in vs[i + 1 :]:
            assert max(abs(a.x0 - b.x0), abs(a.y0 - b.y0)) >= a.lado_m, (a.id, b.id)


def test_adaptador_geojson_unificada(tmp_path):
    import json

    v = bc.Ventana("t", "x", "bulevar", "evaluacion", "h", 500000.0, 3250000.0, 100)
    ll = lambda dx, dy: list(bc._T_inv(v.x0 + dx, v.y0 + dy))  # noqa: E731
    sq = lambda a, b: {
        "type": "Polygon",
        "coordinates": [[ll(a, 0), ll(b, 0), ll(b, 100), ll(a, 100), ll(a, 0)]],
    }  # noqa: E731
    ruta = tmp_path / "u.json"
    ruta.write_text(
        json.dumps(
            {"geometrias_categorias": {"medido": sq(0, 40), "inferido": sq(40, 60), "incierto": sq(60, 70)}}
        )
    )
    cl, inf = bc.metodo_geojson(ruta)(v)
    assert (cl == 1).sum() == 6000 and inf.sum() == 2000 and (cl == 0).sum() == 1000
