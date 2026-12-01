from platinus import config


def test_px_gsd_conserva_metros_a_6p5cm_y_baja_a_1m():
    assert [config.px_gsd(n, 0.065) for n in (5, 3)] == [5, 3]
    assert config.px_gsd(5, None) == 5
    assert config.px_gsd(5, 0.5) == 1 and config.px_gsd(3, 1.0) == 1
    assert config.px_gsd(5, 0.5, 3) == 3
    assert config.px_gsd(5, 1.0, 3) == 3  # textura: mínimo 3
    assert config.px_gsd(1, 0.065) == 1  # 1 = desactivado


def test_sombra_min_px_por_area():
    assert config.px_area_gsd(20, 0.065) == 20
    assert config.px_area_gsd(20, 1.0) == 2


def test_metros_con_piso_por_gsd():
    assert config.m_gsd(1.0, 0.065) == 1.0
    assert config.m_gsd(1.0, 0.5) == 1.0
    assert config.m_gsd(1.0, 1.0) == 1.5
    assert config.m_gsd(0.5, 1.0) == 1.5
    assert config.m_gsd(0.15, 1.0, 0.5) == 0.5
