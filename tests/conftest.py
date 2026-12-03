import pytest


@pytest.fixture(autouse=True)
def _sin_limite_mds_local(monkeypatch):
    """Pruebas sintéticas en coordenadas de Hermosillo: no dependen del MDS local en data/."""
    monkeypatch.setenv("PLATINUS_MDS_LIMITE", "0")
