"""Co-registro traslacional de ortofotos y evidencia de fechas alternativas."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely.geometry.base import BaseGeometry

from . import config, raster

_MIN_CALIDAD = 6
_MAX_PIXELES = 4_000_000


@dataclass(frozen=True)
class Registro:
    dx_m: float | None
    dy_m: float | None
    calidad: float
    combinable: bool
    advertencia: str | None = None


@dataclass(frozen=True)
class Evidencia:
    recuperado: np.ndarray
    fecha: np.ndarray


def _info(orto):
    if isinstance(orto, raster.Ortofoto):
        return orto
    return raster.abrir(Path(orto), fuente="", licencia="")


def _cima_subpixel(espectro, fila, columna):
    paso = np.arange(-20, 21) / 20
    dy, dx = fila + paso, columna + paso
    fy = np.fft.fftfreq(espectro.shape[0])
    fx = np.fft.fftfreq(espectro.shape[1])
    y = np.exp(2j * np.pi * dy[:, None] * fy)
    x = np.exp(2j * np.pi * fx[:, None] * dx)
    correlacion = (y @ espectro @ x).real
    j, i = np.unravel_index(correlacion.argmax(), correlacion.shape)
    return float(dy[j]), float(dx[i])


def _desplazamiento(a, b, valida):
    pesos = np.hanning(a.shape[0])[:, None] * np.hanning(a.shape[1]) * valida
    if pesos.sum() == 0:
        return None
    espectros = []
    for imagen in (a, b):
        if float(imagen[valida].std()) < 1e-6:
            return None
        media = (pesos * imagen).sum() / pesos.sum()
        espectros.append(np.fft.fft2((imagen - media) * pesos))
    espectro = espectros[0] * np.conj(espectros[1])
    magnitud = abs(espectro)
    espectro = np.divide(
        espectro, magnitud, out=np.zeros_like(espectro), where=magnitud > magnitud.max() * 1e-7
    )
    correlacion = np.fft.ifft2(espectro).real
    fila, columna = np.unravel_index(correlacion.argmax(), correlacion.shape)
    vecinas = correlacion.copy()
    yy = (fila + np.arange(-3, 4)) % a.shape[0]
    xx = (columna + np.arange(-3, 4)) % a.shape[1]
    vecinas[np.ix_(yy, xx)] = np.nan
    calidad = float((correlacion[fila, columna] - np.nanmean(vecinas)) / max(np.nanstd(vecinas), 1e-8))
    if fila > a.shape[0] // 2:
        fila -= a.shape[0]
    if columna > a.shape[1] // 2:
        columna -= a.shape[1]
    dy, dx = _cima_subpixel(espectro, fila, columna)
    return dy, dx, calidad


def estimar_desplazamiento(a, b, zona: BaseGeometry) -> Registro:
    """Devuelve la traslación este/norte que alinea B con A y calidad pico/fondo."""
    if zona.is_empty:
        return Registro(None, None, 0, False, "Zona de registro vacía")
    a, b = _info(a), _info(b)
    gsd = max(a.gsd_m, b.gsd_m)
    if not np.isfinite(gsd) or gsd <= 0:
        raise ValueError("GSD inválido para el co-registro")
    oeste, sur, este, norte = zona.bounds
    ancho = int(np.ceil((este - oeste) / gsd))
    alto = int(np.ceil((norte - sur) / gsd))
    if min(ancho, alto) < 16 or ancho * alto > _MAX_PIXELES:
        return Registro(
            None, None, 0, False, "El recorte de co-registro requiere 16 px por lado y hasta 4 MP"
        )
    tr = from_origin(oeste, norte, gsd, gsd)
    dentro = rasterize([(zona, 1)], out_shape=(alto, ancho), transform=tr) != 0
    rgb_a, mask_a = raster.leer_grilla_utm(a.ruta, tr, ancho, alto)
    rgb_b, mask_b = raster.leer_grilla_utm(b.ruta, tr, ancho, alto)
    valida = dentro & mask_a & mask_b
    if valida.sum() < 256 or valida.sum() < 0.25 * dentro.sum():
        return Registro(None, None, 0, False, "Cobertura común insuficiente para registrar")
    res = _desplazamiento(rgb_a.mean(axis=0), rgb_b.mean(axis=0), valida)
    if res is None:
        return Registro(None, None, 0, False, "La imagen común no aporta textura de registro")
    dy, dx, calidad = res
    dx_m, dy_m = dx * gsd, -dy * gsd
    aviso = None
    if np.hypot(dx_m, dy_m) > config.COREG_MAX_M:
        aviso = f"Desplazamiento superior a {config.COREG_MAX_M:g} m; las fechas no se combinan"
    elif calidad < _MIN_CALIDAD:
        aviso = "El pico de correlación no es fiable; las fechas no se combinan"
    return Registro(dx_m, dy_m, calidad, aviso is None, aviso)


def combinar_evidencia(capas_por_fecha: list[dict]) -> Evidencia:
    """Recupera píxeles ocultos de la primera fecha usando máscaras previamente alineadas."""
    if not capas_por_fecha:
        raise ValueError("Se requiere una fecha de referencia")
    ref = capas_por_fecha[0]
    oculto = np.asarray(ref["oculto"], dtype=bool)
    directo = np.asarray(ref["directo"], dtype=bool)
    if oculto.ndim != 2 or oculto.shape != directo.shape:
        raise ValueError("Las máscaras de referencia deben compartir una cuadrícula 2D")
    recuperable = oculto & ~directo
    recuperado = np.zeros_like(oculto)
    fechas = np.full(oculto.shape, None, dtype=object)
    for capa in capas_por_fecha[1:]:
        if not capa.get("combinable", True):
            continue
        fecha = capa["fecha"]
        visible = np.asarray(capa["directo"], dtype=bool)
        if visible.shape != oculto.shape or not isinstance(fecha, str) or not fecha:
            raise ValueError("Cada fecha alternativa requiere fecha y cuadrícula común")
        nuevos = recuperable & visible & ~recuperado
        fechas[nuevos] = fecha
        recuperado |= nuevos
    return Evidencia(recuperado, fechas)
