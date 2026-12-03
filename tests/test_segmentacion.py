import numpy as np

from platinus.segmentacion import (
    ASFALTO,
    CONCRETO,
    DESCONOCIDO,
    OTRO,
    VEGETACION,
    SegmentadorClasico,
    componentes_conectados,
)

H, W = 200, 240


def _escena(con_concreto=True, seed=0):
    """Verdad de terreno (H,W) y RGB. Calzada filas 60-140, prior filas 50-150."""
    rng = np.random.default_rng(seed)
    verdad = np.full((H, W), OTRO, np.uint8)
    rgb = np.empty((H, W, 3), np.float32)
    rgb[:] = (180, 150, 110)  # suelo
    verdad[60:140, 10:230] = ASFALTO
    rgb[60:140, 10:230] = 70
    if con_concreto:
        verdad[80:95, 10:230] = CONCRETO
        rgb[80:95, 10:230] = 190
    verdad[96:104, 10:230] = VEGETACION  # camellón verde
    rgb[96:104, 10:230] = (60, 140, 50)
    verdad[120:130, 80:100] = DESCONOCIDO  # sombra
    rgb[120:130, 80:100] = 5
    verdad[165:195, 20:80] = OTRO  # estacionamiento oscuro aislado, fuera del prior
    rgb[165:195, 20:80] = 70
    rgb += rng.normal(0, 2, rgb.shape)
    prior = np.zeros((H, W), np.uint8)
    prior[50:150, :] = 1
    return verdad, np.clip(rgb, 1, 255).astype(np.uint8), prior


def _iou(pred, verdad, k):
    a, b = pred == k, verdad == k
    return (a & b).sum() / (a | b).sum()


def test_clases_sinteticas_iou():
    verdad, rgb, prior = _escena()
    clases, diag = SegmentadorClasico().clasificar(rgb, prior)
    assert diag["dos_grupos"] and "concreto_no_separable" not in diag["banderas"]
    for k in (ASFALTO, CONCRETO, VEGETACION, OTRO):
        assert _iou(clases, verdad, k) >= 0.95, k
    # sombra: desconocido, nunca asfalto
    assert (clases[121:129, 81:99] == DESCONOCIDO).all()


def test_un_solo_grupo_sin_concreto():
    verdad, rgb, prior = _escena(con_concreto=False)
    clases, diag = SegmentadorClasico().clasificar(rgb, prior)
    assert not diag["dos_grupos"]
    assert "concreto_no_separable" in diag["banderas"]
    assert (clases == CONCRETO).sum() == 0
    assert _iou(clases, verdad, ASFALTO) >= 0.95


def test_estacionamiento_aislado_no_es_asfalto():
    _, rgb, prior = _escena()
    clases, _ = SegmentadorClasico().clasificar(rgb, prior)
    assert (clases[165:195, 20:80] == ASFALTO).sum() == 0
    assert (clases[165:195, 20:80] == OTRO).mean() > 0.99


def test_predecir_contrato_probabilidades():
    _, rgb, prior = _escena()
    seg = SegmentadorClasico()
    p = seg.predecir(rgb, prior)
    assert p.shape == (7, H, W) and p.dtype == np.float32
    assert np.allclose(p.sum(0), 1.0)
    assert seg.nombre == "clasico" and seg.version == "0.1" and len(seg.diagnosticos) == 1


def test_nodata_es_desconocido():
    _, rgb, prior = _escena()
    rgb[:, :20] = 0
    clases, _ = SegmentadorClasico().clasificar(rgb, prior)
    assert (clases[:, :20] == DESCONOCIDO).all()


def test_componentes_conectados():
    m = np.zeros((6, 8), bool)
    m[1:3, 1:3] = True
    m[4, 5:8] = True
    m[3, 7] = True  # une con el segundo
    m[0, 7] = True
    etiq, n = componentes_conectados(m)
    assert n == 3 and len({etiq[1, 1], etiq[4, 5], etiq[0, 7]}) == 3 and etiq[3, 7] == etiq[4, 5]


def test_prior_ancho_con_suelo_no_infla_asfalto():
    """Sintético (no mide precisión): calzada estrecha + suelo gris claro dentro del prior (Paseo Río Sonora).

    La referencia debe ser el grupo oscuro, no la mediana de la mezcla (que admitía el suelo)."""
    rng = np.random.default_rng(3)
    h = w = 120
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = (0.44, 0.43, 0.41)  # suelo
    rgb[50:70] = (0.30, 0.30, 0.31)  # calzada 20 px
    rgb += rng.normal(0, 0.05, rgb.shape).astype(np.float32)
    rgb = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
    prior = np.zeros((h, w), bool)
    prior[35:85] = True  # prior más ancho que la calzada (50 px: 40 % calzada)
    clases, _ = SegmentadorClasico().clasificar(rgb, prior)
    asf = clases == ASFALTO
    assert asf[50:70, 10:-10].mean() > 0.9
    assert asf[:45].mean() < 0.1
