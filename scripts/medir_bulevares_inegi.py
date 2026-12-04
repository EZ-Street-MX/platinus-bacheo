"""Mide arterias del índice con ortofotos INEGI. Ejecutar con python -m scripts.medir_bulevares_inegi."""

import argparse
import csv
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from platinus import ciudad, config, fuente_inegi, names, unificada
from platinus.vigia_imagenes import Http

CAMPOS = (
    "vialidad", "longitud_m", "medido_m2", "inferido_m2", "incierto_m2", "estimado_m2",
    "cobertura_pct", "hojas", "m2_por_m", "anomalias", "errores", "tiempo_s", "version_motor",
)
EXTRA = ("Periférico Sur",)


def version_motor():
    try:
        return subprocess.run(["git", "describe", "--always"], capture_output=True, text=True,
                              check=True, cwd=Path(__file__).parent).stdout.strip()
    except Exception:  # noqa: BLE001
        return "desconocida"


def vigente(fila, version):
    return not fila.get("errores") and fila.get("version_motor") == version


def leer_csv(ruta):
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8", newline="") as archivo:
        lector = csv.DictReader(archivo)
        if not set(lector.fieldnames or ()) <= set(CAMPOS):
            raise ValueError(f"columnas inesperadas en {ruta}")
        return [{k: f.get(k) or "" for k in CAMPOS} for f in lector]


def guardar_csv(ruta, filas):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=ruta.parent, delete=False
    ) as archivo:
        temporal = Path(archivo.name)
        try:
            escritor = csv.DictWriter(archivo, fieldnames=CAMPOS, lineterminator="\n")
            escritor.writeheader()
            escritor.writerows(filas)
            archivo.close()
            temporal.replace(ruta)
        finally:
            temporal.unlink(missing_ok=True)


def fila_vialidad(nombre, http):
    t0 = time.monotonic()
    fila = _fila_vialidad(nombre, http)
    fila["tiempo_s"] = round(time.monotonic() - t0, 1)
    fila["version_motor"] = version_motor()
    return fila


def _fila_vialidad(nombre, http):
    hojas = fuente_inegi.asegurar_vialidad(nombre, http=http)
    carpeta = config.DATA_DIR / "ortofotos"
    v = unificada.medir_vialidad(nombre, carpeta=carpeta, registrar_calibracion=False)["vialidades"][0]
    largo = v["longitud_corredor_m"]
    m2 = v["m2_por_categoria"]
    cobertura = v["cobertura_imagen_pct"]
    razon = (m2["medido"] + m2["inferido"] + m2["estimado"]) / largo if largo else None
    alertas = []
    if cobertura < 90:
        alertas.append("cobertura<90%")
    if razon is None or not 6 <= razon <= 60:  # provisional: criterio de revisión sin fuente
        alertas.append("m2/m fuera de [6,60]")
    return {
        "vialidad": nombre,
        "longitud_m": largo,
        **{f"{k}_m2": m2[k] for k in ("medido", "inferido", "incierto", "estimado")},
        "cobertura_pct": cobertura,
        "hojas": "|".join(sorted(set(hojas["registradas"] + hojas["ya_registradas"]))),
        "m2_por_m": round(razon, 2) if razon is not None else "",
        "anomalias": "|".join(alertas),
        "errores": "|".join(hojas["errores"]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vialidades", nargs="*", help="selección exacta de nombres del catálogo")
    parser.add_argument("--limite", type=int, default=10)
    parser.add_argument("--catalogo", action="store_true", help="usar catálogo, no PRIORITARIAS")
    parser.add_argument("--csv", type=Path, default=Path("docs/evaluacion/inegi_bulevares.csv"))
    parser.add_argument("--extra", action="store_true", help="añadir vialidades extra (Periférico Sur)")
    args = parser.parse_args(argv)
    if args.limite < 1:
        parser.error("--limite debe ser positivo")
    if not args.vialidades and not args.catalogo:  # por defecto: las vialidades obligatorias del usuario
        from platinus.prioritarias import PRIORITARIAS

        return _medir_lista(list(PRIORITARIAS) + (list(EXTRA) if args.extra else []), args.csv)
    catalogo, _ = ciudad.catalogo(clases=["troncal", "primaria", "secundaria"])
    catalogo.sort(key=lambda v: (-v["longitud_ejes_m"], v["id"]))
    candidatos = {v["id"]: v["nombre"] for v in catalogo}
    claves = list(dict.fromkeys(map(names.normalize, args.vialidades)))
    faltan = [n for n in claves if n not in candidatos]
    if faltan:
        parser.error(f"vialidades ausentes del catálogo de arterias: {', '.join(faltan)}")
    bulevares = [clave for clave, nombre in candidatos.items()
                if nombre.casefold().startswith(("boulevard ", "bulevar "))]
    seleccion = claves or bulevares[:args.limite]
    filas = leer_csv(args.csv)
    version = version_motor()
    completas = {names.normalize(fila["vialidad"]) for fila in filas if vigente(fila, version)}
    http = Http()
    for clave in seleccion:
        if clave in completas:
            continue
        nombre = candidatos[clave]
        try:
            nueva = fila_vialidad(nombre, http)
        except Exception as exc:
            print(f"{nombre}: {exc}", file=sys.stderr, flush=True)
            nueva = {"vialidad": nombre, "errores": str(exc)}
        filas = [fila for fila in filas if names.normalize(fila["vialidad"]) != clave] + [nueva]
        guardar_csv(args.csv, filas)
        print(f"{nombre}: cobertura {nueva.get('cobertura_pct', 'n/d')} %, {nueva['errores']}", flush=True)
    return int(any(fila["errores"] for fila in filas if names.normalize(fila["vialidad"]) in seleccion))




def _medir_lista(nombres: list[str], ruta: Path) -> int:
    filas = leer_csv(ruta)
    version = version_motor()
    completas = {names.normalize(f["vialidad"]) for f in filas if vigente(f, version)}
    http = Http()
    for nombre in nombres:
        clave = names.normalize(nombre)
        if clave in completas:
            continue
        try:
            nueva = fila_vialidad(nombre, http)
        except Exception as exc:  # noqa: BLE001 - una vialidad fallida no detiene el lote
            print(f"{nombre}: {exc}", file=sys.stderr, flush=True)
            nueva = {"vialidad": nombre, "errores": str(exc)}
        filas = [f for f in filas if names.normalize(f["vialidad"]) != clave] + [nueva]
        guardar_csv(ruta, filas)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
