"""Mide con el motor v7 TODAS las vialidades nombradas de la ciudad (cola de scripts/inventario_ciudad.py).

Misma cadena que las 51 prioritarias (platinus.unificada.medir_auto, v3→v7), pero con procesos trabajadores
persistentes (índice, ortofotos y MDS se cargan una vez por lote de vías, no una vez por vía).
Reanudable: una vía con resultado en data/resultados/v7/ se omite; estado en _progreso_ciudad.json.
  python scripts/poblar_ciudad.py [--n 3] [--lote 20] [--limite N]      # lanzar/reanudar
Salidas: data/resultados/v7/<slug>.json, _errores.csv, _tiempos.csv, _progreso_ciudad.json."""
from __future__ import annotations

import argparse
import csv
import json
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("PLATINUS_MAPA_MOTOR", "v7")
from platinus import mapa  # noqa: E402

MOTOR = os.environ["PLATINUS_MAPA_MOTOR"]
TIMEOUT_VIA_S = 2400


def _dir() -> Path:
    return mapa._raiz() / MOTOR


def _fila(nombre: str, fichero: str, cabecera: list[str], fila: list) -> None:
    f = _dir() / fichero
    f.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if nuevo:
            w.writerow(cabecera)
        w.writerow(fila)


def cola() -> list[list]:
    ruta = mapa._raiz() / "_cola_ciudad.json"
    if not ruta.exists():
        subprocess.run([sys.executable, str(RAIZ / "scripts" / "inventario_ciudad.py")], check=True,
                       stdout=subprocess.DEVNULL)
    return json.loads(ruta.read_text(encoding="utf-8"))


def pendientes() -> list[list]:
    from inventario_ciudad import medidas_v7  # claves OSM ya medidas bajo otro nombre de consulta

    from platinus import names

    hechas = medidas_v7()
    return [v for v in cola() if mapa.cargar(v[0], MOTOR) is None and names.normalize(v[0]) not in hechas]


class _Vencido(Exception):
    pass


def _alarma(*_):
    raise _Vencido()


def trabajador(lote: Path) -> int:
    """Mide las vías del lote (JSON [[nombre, clase, m], ...]) en este proceso."""
    from platinus import config, unificada

    signal.signal(signal.SIGALRM, _alarma)  # tiempo máximo por vía
    carpeta = config.DATA_DIR / "ortofotos"
    for nombre, clase, _m in json.loads(lote.read_text(encoding="utf-8")):
        if mapa.cargar(nombre, MOTOR) is not None:
            continue
        t0 = time.time()
        signal.alarm(TIMEOUT_VIA_S)
        try:
            res = unificada.medir_auto([nombre], carpeta=carpeta, registrar_calibracion=False)
            signal.alarm(0)
            v = res["vialidades"][0]
            if not v.get("encontrada"):
                raise ValueError("no encontrada: " + "; ".join(v.get("advertencias", []))[:200])
            mapa.guardar(nombre, res, MOTOR)
            estado = "ok"
        except _Vencido:
            estado = "error"
            _fila(nombre, "_errores.csv", ["via", "fecha", "seg", "error"],
                  [nombre, datetime.now(UTC).isoformat(timespec="seconds"), round(time.time() - t0),
                   f"timeout {TIMEOUT_VIA_S}s"])
        except Exception as exc:  # noqa: BLE001 - una vía mala no detiene el lote
            signal.alarm(0)
            estado = "error"
            _fila(nombre, "_errores.csv", ["via", "fecha", "seg", "error"],
                  [nombre, datetime.now(UTC).isoformat(timespec="seconds"), round(time.time() - t0),
                   f"{type(exc).__name__}: {exc}"[:400].replace("\n", " | ")])
        _fila(nombre, "_tiempos.csv", ["via", "clase", "seg", "estado"],
              [nombre, clase, round(time.time() - t0, 1), estado])
    return 0


def _progreso(total: int, t_ini: float, activos: int, pid: int) -> None:
    d = _dir()
    hechas = len(list(d.glob("*.json")))
    errores = 0
    try:
        errores = len({r["via"] for r in csv.DictReader((d / "_errores.csv").open(encoding="utf-8"))})
    except OSError:
        pass
    tiempos = []
    try:
        tiempos = [float(r["seg"]) for r in csv.DictReader((d / "_tiempos.csv").open(encoding="utf-8"))]
    except OSError:
        pass
    medio = sum(tiempos) / len(tiempos) if tiempos else None
    cola_n = max(total - hechas, 0)
    (d / "_progreso_ciudad.json").write_text(json.dumps({
        "actualizado": datetime.now(UTC).isoformat(timespec="seconds"),
        "pid_lote": pid, "trabajadores_activos": activos,
        "vias_en_cola_total": total, "vias_con_resultado": hechas, "vias_con_error": errores,
        "seg_medio_por_via_proceso": round(medio, 1) if medio else None,
        "transcurrido_s": round(time.time() - t_ini),
        "restante_est_h": round(cola_n * medio / max(activos, 1) / 3600, 1) if medio else None,
        "reanudar": "python scripts/poblar_ciudad.py --n 3",
    }, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=3, help="procesos (máx. 3 recomendado)")
    ap.add_argument("--lote", type=int, default=20, help="vías por proceso trabajador antes de reiniciarlo")
    ap.add_argument("--limite", type=int, help="solo las N primeras pendientes (pruebas de tiempo)")
    ap.add_argument("--trabajador", type=Path, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.trabajador:
        return trabajador(a.trabajador)
    total = len(cola())
    pend = pendientes()[: a.limite]
    print(f"pendientes {len(pend)} de {total}", flush=True)
    tmp = _dir() / "_tmp_lotes"
    tmp.mkdir(parents=True, exist_ok=True)
    activos: list[tuple[subprocess.Popen, Path]] = []
    t_ini, k, ult = time.time(), 0, 0.0
    while pend or activos:
        while pend and len(activos) < a.n:
            trozo, pend = pend[: a.lote], pend[a.lote:]
            f = tmp / f"lote_{os.getpid()}_{k}.json"
            k += 1
            f.write_text(json.dumps(trozo, ensure_ascii=False), encoding="utf-8")
            p = subprocess.Popen([sys.executable, __file__, "--trabajador", str(f)], cwd=RAIZ,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            activos.append((p, f))
        time.sleep(5)
        for item in list(activos):
            if item[0].poll() is not None:
                activos.remove(item)
                item[1].unlink(missing_ok=True)
        if time.time() - ult > 30:
            _progreso(total, t_ini, len(activos), os.getpid())
            ult = time.time()
    _progreso(total, t_ini, 0, os.getpid())
    print("lote terminado", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
