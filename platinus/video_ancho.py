"""PoC de anchos con video propio sobre un plano local calibrado.

La cámara se orienta hacia delante, sin alabeo y paralela a la trayectoria.
Las coordenadas locales son metros a la derecha y hacia delante desde la cámara.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import cos, sin
from pathlib import Path
from xml.etree import ElementTree

import numpy as np

from . import geo, hibrido


@dataclass
class Camara:
    matriz: np.ndarray
    distorsion: np.ndarray
    altura_m: float
    cabeceo_deg: float

    def proyectar(self, derecha_m, avance_m):
        """Proyecta el plano de la calzada a píxeles sin distorsión."""
        angulo = np.deg2rad(self.cabeceo_deg)
        profundidad = avance_m * cos(angulo) + self.altura_m * sin(angulo)
        abajo = self.altura_m * cos(angulo) - avance_m * sin(angulo)
        return (
            self.matriz[0, 0] * derecha_m / profundidad + self.matriz[0, 2],
            self.matriz[1, 1] * abajo / profundidad + self.matriz[1, 2],
        )


def calibrar(imagenes, columnas, filas, altura_m, cabeceo_deg):
    """Calibra intrínsecos con vistas de un tablero de esquinas interiores."""
    import cv2

    patron = (columnas, filas)
    objeto = np.zeros((columnas * filas, 3), np.float32)
    objeto[:, :2] = np.mgrid[:columnas, :filas].T.reshape(-1, 2)
    objetos, esquinas = [], []
    tamano = None
    for imagen in imagenes:
        gris = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
        actual = gris.shape[::-1]
        if tamano is not None and actual != tamano:
            raise ValueError("las vistas del tablero deben tener la misma resolución")
        tamano = actual
        ok, puntos = cv2.findChessboardCornersSB(gris, patron)
        if ok:
            objetos.append(objeto)
            esquinas.append(puntos)
    if len(esquinas) < 5:
        raise ValueError("se necesitan al menos cinco vistas detectables del tablero")
    rms, matriz, distorsion, _, _ = cv2.calibrateCamera(objetos, esquinas, tamano, None, None)
    return Camara(matriz, distorsion, altura_m, cabeceo_deg), rms


@dataclass(frozen=True)
class Seccion:
    avance_m: float
    izquierdo_m: float
    derecho_m: float
    marcas_m: tuple[float, ...]

    @property
    def ancho_m(self):
        return self.derecho_m - self.izquierdo_m


def detectar(fotograma, camara: Camara, avance_m=10.0, semiventana_m=3.0, lateral_m=12.0):
    """Busca líneas longitudinales continuas en una banda cenital y toma sus extremos."""
    import cv2

    if not (camara.altura_m > 0 and 0 <= camara.cabeceo_deg < 45
            and 0 < semiventana_m < avance_m and lateral_m > 0):
        raise ValueError("pose o dimensiones de la ventana inválidas")
    paso = 0.04
    xs = np.arange(-lateral_m, lateral_m, paso)
    ys = np.arange(avance_m + semiventana_m, avance_m - semiventana_m, -paso)
    if len(xs) < 3 or len(ys) < 8:
        raise ValueError("ventana cenital demasiado pequeña")
    este, norte = np.meshgrid(xs, ys)
    u, v = camara.proyectar(este, norte)
    gris = cv2.cvtColor(fotograma, cv2.COLOR_BGR2GRAY)
    rectificada = cv2.undistort(gris, camara.matriz, camara.distorsion)
    alto, ancho = gris.shape
    visible = (u >= 2) & (u < ancho - 2) & (v >= 2) & (v < alto - 2)
    cenital = cv2.remap(rectificada, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR)
    bordes = cv2.Canny(cenital, 45, 110)
    visible = cv2.erode(visible.astype(np.uint8), np.ones((5, 5), np.uint8))
    bordes[visible == 0] = 0
    lineas = cv2.HoughLinesP(
        bordes, 1, np.pi / 180, threshold=max(8, len(ys) // 4),
        minLineLength=max(6, len(ys) // 2), maxLineGap=8,
    )
    if lineas is None:
        return None
    fila = (ys[0] - avance_m) / paso
    cruces = []
    for x1, y1, x2, y2 in lineas.reshape(-1, 4):
        dy = y2 - y1
        if min(y1, y2) <= fila <= max(y1, y2) and dy and abs(x2 - x1) <= 0.25 * abs(dy):
            cruces.append(xs[0] + paso * (x1 + (x2 - x1) * (fila - y1) / dy))
    if not cruces:
        return None
    grupos = [[min(cruces)]]
    for x in sorted(cruces)[1:]:
        if x - grupos[-1][-1] > 0.35:
            grupos.append([])
        grupos[-1].append(x)
    posiciones = [float(np.mean(g)) for g in grupos]
    izquierdo, derecho = posiciones[0], posiciones[-1]
    if not (izquierdo < 0 < derecho and 2.5 <= derecho - izquierdo <= 25):
        return None
    return Seccion(avance_m, izquierdo, derecho, tuple(posiciones[1:-1]))


@dataclass(frozen=True)
class Fix:
    hora: datetime
    lon: float
    lat: float


def leer_gpx(ruta: Path):
    """Lee posiciones de una pista GPX con hora UTC."""
    if ruta.stat().st_size > 32 * 1024**2:
        raise ValueError("GPX demasiado grande")
    fixes = []
    for p in ElementTree.parse(ruta).iterfind(".//{*}trkpt"):
        hora = p.findtext("{*}time")
        if hora:
            instante = datetime.fromisoformat(hora.replace("Z", "+00:00"))
            if instante.tzinfo is None:
                raise ValueError("GPX sin zona horaria")
            fixes.append(Fix(instante, float(p.attrib["lon"]), float(p.attrib["lat"])))
    return sorted(fixes, key=lambda f: f.hora)


def a_control(seccion, corr, fixes, hora, autor="", max_gap_s=5.0, max_eje_m=12.0):
    """Proyecta la sección observada sobre el eje y conserva anchos asimétricos."""
    a = next((p for p in reversed(fixes) if p.hora <= hora), None)
    b = next((p for p in fixes if p.hora > hora), None)
    if a is None or b is None or b.hora - a.hora > timedelta(seconds=max_gap_s):
        return None
    p, q = np.asarray(geo.a_utm([a.lon, b.lon], [a.lat, b.lat]))
    trayectoria = q - p
    distancia = np.linalg.norm(trayectoria)
    if not np.isfinite(distancia) or distancia < 2:
        return None
    rumbo = trayectoria / distancia
    derecha = np.array([rumbo[1], -rumbo[0]])
    fraccion = (hora - a.hora) / (b.hora - a.hora)
    centro = p + fraccion * trayectoria + rumbo * seccion.avance_m
    bordes = centro + np.array([seccion.izquierdo_m, seccion.derecho_m])[:, None] * derecha
    lon, lat = geo.punto_a_wgs84(*bordes.mean(axis=0))
    id_calzada, s, distancia_eje = hibrido.ubicar(corr, lon, lat)
    if distancia_eje > max_eje_m:
        return None
    calzada = next(c for c in hibrido.construir_calzadas(corr) if c.id == id_calzada)
    linea = calzada.linea
    inferior = np.array(linea.interpolate(max(0, s - 1)).coords[0])
    superior = np.array(linea.interpolate(min(linea.length, s + 1)).coords[0])
    tangente = superior - inferior
    norma = np.linalg.norm(tangente)
    if norma == 0 or abs(rumbo @ tangente / norma) < cos(np.deg2rad(20)):
        return None
    normal_izq = np.array([-tangente[1], tangente[0]]) / norma
    eje = np.array(linea.interpolate(s).coords[0])
    der, izq = sorted((bordes - eje) @ normal_izq)
    if not der < 0 < izq:
        return None
    lon_eje, lat_eje = geo.punto_a_wgs84(*eje)
    return hibrido.PuntoControl(
        corr.nombre_consultado, id_calzada, s, float(izq), float(-der), "video",
        fecha=hora.date().isoformat(), autor=autor, lon=lon_eje, lat=lat_eje,
        motivo="Sección experimental de video calibrado",
    )


def _main():
    import argparse
    import json
    from math import isfinite

    import cv2

    from . import corridor

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vialidad")
    parser.add_argument("video", type=Path)
    parser.add_argument("gpx", type=Path)
    parser.add_argument("camara", type=Path, help="JSON con matriz, distorsion, altura_m y cabeceo_deg")
    parser.add_argument("inicio", help="fecha y hora del primer fotograma en ISO 8601 con zona horaria")
    parser.add_argument("salida", type=Path)
    parser.add_argument("--autor", default="")
    parser.add_argument("--cada-s", type=float, default=2.0)
    args = parser.parse_args()
    inicio = datetime.fromisoformat(args.inicio)
    if inicio.tzinfo is None or not isfinite(args.cada_s) or args.cada_s <= 0:
        parser.error("indica una zona horaria y un intervalo positivo")
    datos = json.loads(args.camara.read_text())
    for clave in ("matriz", "distorsion"):
        datos[clave] = np.asarray(datos[clave], dtype=float)
    camara = Camara(**datos)
    fixes = leer_gpx(args.gpx)
    if len(fixes) < 2:
        parser.error("se requieren al menos dos posiciones GPX con hora")
    corr = corridor.identificar(args.vialidad)
    captura = cv2.VideoCapture(str(args.video))
    puntos = []
    try:
        fps = captura.get(cv2.CAP_PROP_FPS)
        if not captura.isOpened() or not isfinite(fps) or fps <= 0:
            parser.error("no se pudo abrir el video o leer su frecuencia")
        paso = max(1, round(fps * args.cada_s))
        indice = 0
        while captura.grab():
            if indice % paso == 0:
                ok, imagen = captura.retrieve()
                if ok:
                    seccion = detectar(imagen, camara)
                    if seccion is not None:
                        hora = inicio + timedelta(seconds=indice / fps)
                        punto = a_control(seccion, corr, fixes, hora, autor=args.autor)
                        if punto is not None:
                            puntos.append(punto)
            indice += 1
    finally:
        captura.release()
    args.salida.write_text(json.dumps(hibrido.puntos_a_geojson(puntos), ensure_ascii=False, indent=2))
    print(f"{len(puntos)} controles experimentales en {args.salida}")


if __name__ == "__main__":
    _main()
