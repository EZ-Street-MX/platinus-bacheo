"""Ajusta el variograma de residuos de ancho y agrupa el bootstrap por vía."""

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

CLASES = ("<12", "12–15", ">=15")
SIGMA_MAPILLARY_M = 5.29
SALIDA = Path("docs/evaluacion/variograma_borde.csv")
FUSIONADOS = Path("docs/evaluacion/anchos_fusionados.csv")
_CENTROS = 50 * np.arange(1, 13)
_LONGITUDES = np.geomspace(20, 2400, 160)


def clase_ancho(ancho):
    return CLASES[0 if ancho < 12 else 1 if ancho < 15 else 2]


def agrupar(filas):
    """Usa posiciones métricas del ID way:estación y evita pares entre ways."""
    series = defaultdict(list)
    for fila in filas:
        if fila.get("excluido"):
            continue
        dominio, _, posicion = fila["tramo"].rpartition(":")
        try:
            pos = float(posicion)
            a = float(fila.get("A") or fila.get("A_2010_m") or "nan")
            b = float(fila.get("B") or fila.get("B_2023_m") or "nan")
        except ValueError:
            continue
        if dominio and math.isfinite(a) and math.isfinite(b) and b > 0:
            series[clase_ancho(b), fila["via"], dominio].append((pos, a - b))
    por_clase = defaultdict(dict)
    for (clase, via, _), serie in series.items():
        suma, n = por_clase[clase].setdefault(via, (np.zeros(len(_CENTROS)), np.zeros(len(_CENTROS))))
        for i, (x, residuo) in enumerate(serie):
            for y, otro in serie[:i]:
                indice = round(abs(y - x) / 50) - 1
                if 0 <= indice < len(_CENTROS):
                    suma[indice] += 0.5 * (residuo - otro) ** 2
                    n[indice] += 1
    return por_clase


def ajustar(suma, n, sigma_ref=SIGMA_MAPILLARY_M):
    """Ajusta meseta y alcance, con nugget de referencia fijado."""
    valido = n >= 3
    if np.count_nonzero(valido) < 3:
        return None
    pesos = n[valido]
    gamma = suma[valido] / pesos - sigma_ref**2
    formas = -np.expm1(-_CENTROS[valido] / _LONGITUDES[:, None])
    mesetas = np.maximum(0, (formas @ (gamma * pesos)) / (formas**2 @ pesos))
    residuo = gamma - formas * mesetas[:, None]
    indice = int(np.argmin(residuo**2 @ pesos))
    if indice in (0, len(_LONGITUDES) - 1) or mesetas[indice] <= 0:
        return None
    return float(_LONGITUDES[indice]), math.sqrt(mesetas[indice] / 2)


def estimar(filas, *, sigma_ref=SIGMA_MAPILLARY_M, replicas=500, fuente="residuos"):
    agrupadas = agrupar(filas)
    rng = np.random.default_rng(2701)
    for clase in CLASES:
        vias = list(agrupadas[clase].values())
        if not vias:
            valores = np.zeros((0, 2, len(_CENTROS)))
        else:
            valores = np.asarray(vias)
        estimado = ajustar(*valores.sum(axis=0), sigma_ref=sigma_ref)
        replicas_ok = []
        if estimado and len(vias) > 1:
            for _ in range(replicas):
                seleccion = valores[rng.integers(0, len(vias), len(vias))]
                r = ajustar(*seleccion.sum(axis=0), sigma_ref=sigma_ref)
                if r:
                    replicas_ok.append(r)
        ic = None
        if replicas_ok and len(replicas_ok) >= replicas / 2:
            ic = np.percentile(replicas_ok, [2.5, 97.5], axis=0)
        yield {
            "clase_ancho": clase, "vias": len(vias), "pares": int(valores[:, 1].sum()),
            "ell_m": round(estimado[0], 2) if estimado else None,
            "sigma_b_m": round(estimado[1], 3) if estimado else None,
            "ell_inf_m": round(float(ic[0, 0]), 2) if ic is not None else None,
            "ell_sup_m": round(float(ic[1, 0]), 2) if ic is not None else None,
            "sigma_b_inf_m": round(float(ic[0, 1]), 3) if ic is not None else None,
            "sigma_b_sup_m": round(float(ic[1, 1]), 3) if ic is not None else None,
            "replicas_validas": len(replicas_ok), "fuente": fuente, "sigma_mapillary_m": sigma_ref,
        }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--residuos", type=Path, default=FUSIONADOS)
    p.add_argument("--csv", type=Path, default=SALIDA)
    a = p.parse_args(argv)
    with a.residuos.open(encoding="utf-8", newline="") as f:
        filas = list(estimar(csv.DictReader(f), fuente=a.residuos.name))
    a.csv.parent.mkdir(parents=True, exist_ok=True)
    with a.csv.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=list(filas[0]), lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(filas)
    print(f"{sum(r['ell_m'] is not None for r in filas)}/{len(filas)} clases con parámetros -> {a.csv}")


if __name__ == "__main__":
    main()
