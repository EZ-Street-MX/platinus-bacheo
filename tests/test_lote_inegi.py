from scripts import medir_bulevares_inegi as lote


def test_lote_reanuda_sin_repetir_y_marca_anomalias(tmp_path, monkeypatch):
    ruta = tmp_path / "resultado.csv"
    monkeypatch.setattr(lote.ciudad, "catalogo", lambda **_: (
        [{"id": "sol", "nombre": "Boulevard Sol", "longitud_ejes_m": 100}], {},
    ))
    llamadas = []

    def asegurar(nombre, **_):
        llamadas.append(nombre)
        return {"registradas": ["H12D41"], "ya_registradas": [], "errores": []}

    monkeypatch.setattr(lote.fuente_inegi, "asegurar_vialidad", asegurar)
    monkeypatch.setattr(lote, "Http", object)
    monkeypatch.setattr(lote.unificada, "medir_vialidad", lambda *_, **__: {
        "vialidades": [{
            "longitud_corredor_m": 100,
            "m2_por_categoria": {"medido": 200, "inferido": 20, "incierto": 100, "estimado": 100},
            "cobertura_imagen_pct": 70,
        }],
    })
    assert lote.main(["--catalogo", "--csv", str(ruta)]) == 0
    assert lote.main(["--catalogo", "--csv", str(ruta)]) == 0
    assert llamadas == ["Boulevard Sol"]
    fila, = lote.leer_csv(ruta)
    assert fila["m2_por_m"] == "3.2"
    assert fila["anomalias"] == "cobertura<90%|m2/m fuera de [6,60]"
    assert fila["hojas"] == "H12D41"


def test_lote_por_defecto_usa_prioritarias(tmp_path, monkeypatch):
    import scripts.medir_bulevares_inegi as lote
    from platinus.prioritarias import PRIORITARIAS

    vistas = []
    monkeypatch.setattr(lote, "Http", lambda: None)
    fila = lambda n, http: vistas.append(n) or {"vialidad": n, "errores": ""}  # noqa: E731
    monkeypatch.setattr(lote, "fila_vialidad", fila)
    assert lote.main(["--csv", str(tmp_path / "x.csv")]) == 0
    assert vistas == list(PRIORITARIAS)


def test_lote_recalcula_si_cambia_version_y_extra(tmp_path, monkeypatch):
    vistas = []
    monkeypatch.setattr(lote, "Http", lambda: None)
    monkeypatch.setattr(lote, "version_motor", lambda: "v1")
    monkeypatch.setattr(lote, "fila_vialidad", lambda n, h: vistas.append(n) or {
        "vialidad": n, "errores": "", "version_motor": "v1", "tiempo_s": 1})
    ruta = tmp_path / "x.csv"
    assert lote.main(["--extra", "--csv", str(ruta)]) == 0
    assert "Periférico Sur" in vistas
    n = len(vistas)
    lote.main(["--extra", "--csv", str(ruta)])
    assert len(vistas) == n
    monkeypatch.setattr(lote, "version_motor", lambda: "v2")
    lote.main(["--extra", "--csv", str(ruta)])
    assert len(vistas) == 2 * n
