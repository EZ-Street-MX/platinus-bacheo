"""Calibración y evaluación del motor híbrido (platinus/hibrido_vision.py) sobre el banco común (#137).

  python -m scripts.eval_hibrido calibrar              # SOLO ventanas de ajuste; no usa huellas como entrada
  python -m scripts.eval_hibrido evaluar --particion evaluacion --csv salida.csv

Etiqueta de calibración por tramo: el clásico marca >= FP_MIN_PX píxeles de asfalto sobre huellas de edificios
(negativos seguros, caveat de fecha en docs/evaluacion/banco/README.md). Las huellas NO entran al motor (circular).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import resource
import sys
import time
from pathlib import Path

import numpy as np

os.environ.setdefault("OMP_NUM_THREADS", "2")
from platinus import hibrido_vision as hv
from platinus import vision_banco as vb  # noqa: E402
from platinus.segmentacion import ASFALTO  # noqa: E402
from scripts import banco_comun as b  # noqa: E402

FP_MIN_PX = 30
DISC_FRAC = 0.35  # tramo discrepante: > 35 % del asfalto clásico no lo confirma SAM2 ni DINOv2
SALIDA = b.DIR_BANCO / "hibrido_calibracion.json"


def auc(x: np.ndarray, y: np.ndarray) -> float:
    """AUC (Mann-Whitney) de x para predecir y=1; NaN si falta una clase."""
    ok = ~np.isnan(x)
    x, y = x[ok], y[ok].astype(bool)
    if y.all() or (~y).all():
        return float("nan")
    r = np.argsort(np.argsort(x, kind="stable"), kind="stable") + 1.0
    return float((r[y].sum() - y.sum() * (y.sum() + 1) / 2) / (y.sum() * (~y).sum()))


def celdas_ajuste(vs, sd_dir: Path | None = None) -> list[dict]:
    """Una fila por tramo de las ventanas de ajuste. Con ``sd_dir`` (npz s=SAM2, d=DINO por ventana, ventana completa)
    solo se usan ventanas con resultados y se añade ``disc_px``: asfalto clásico que ni SAM2 ni DINO confirman."""
    filas = []
    for v in vs:
        sd = None
        if sd_dir is not None:
            if not (sd_dir / f"{v.id}.npz").exists():
                continue
            sd = np.load(sd_dir / f"{v.id}.npz")
        rgb, prior, cor, _ent = b.leer_ventana(v)
        if (rgb == 0).all(-1).mean() > 0.05:
            continue
        c = vb._clasico(rgb, prior, 1.0)
        car, cid = hv.caracteristicas_tramos(rgb, prior, c, 1.0, None)
        ref = b.ref_edificios(v)
        edif = ref.valida if ref is not None else np.zeros(prior.shape, bool)
        for t in car:
            m = cid == t["id"]
            filas.append(
                {
                    "ventana": v.id,
                    "calle": v.calle,
                    **{k: t[k] for k in hv.CARACTERISTICAS},
                    "n_edif_px": int((m & edif).sum()),
                    "fp_px": int((m & edif & (c == ASFALTO)).sum()),
                    "asf_px": int((m & (c == ASFALTO)).sum()),
                    "disc_px": int(
                        (m & (c == ASFALTO) & ~((sd["s"] == ASFALTO) | (sd["d"] == ASFALTO))).sum()
                    )
                    if sd is not None
                    else -1,
                }
            )
    return filas


def calibrar(filas: list[dict]) -> dict:
    """AUC y umbral (Youden) por característica contra dos etiquetas de tramo: FP sobre huellas (independiente, solo
    tramos con huellas) y discrepancia clásico vs SAM2∪DINO (acuerdo, no verdad; tramos con asfalto clásico)."""
    out = {"n_tramos": len(filas), "por_caracteristica": {}}
    etiquetas = {
        "fp_huellas": (
            [r for r in filas if r["n_edif_px"] >= 100],
            lambda r: r["fp_px"] >= FP_MIN_PX,
        ),
        "discrepancia": (
            [r for r in filas if r["disc_px"] >= 0 and r["asf_px"] >= 100],
            lambda r: r["disc_px"] > DISC_FRAC * r["asf_px"],
        ),
    }
    for en, (f, lab) in etiquetas.items():
        y = np.array([lab(r) for r in f], bool)
        out[en] = {"n": len(f), "positivos": int(y.sum())}
        for k in hv.CARACTERISTICAS:
            x = np.array([r[k] for r in f], float)
            if k == "techos_frac" or not len(f) or np.isnan(x).all() or y.all() or not y.any():
                continue  # techos_frac exigiría huellas como entrada: circular con esta referencia
            x = np.where(np.isnan(x), -1.0 if k == "contraste" else 0.0, x)
            mejor = None
            for u in np.unique(np.round(np.quantile(x, np.linspace(0.05, 0.95, 37)), 3)):
                for signo in (1, -1):
                    pred = (x * signo) >= (u * signo)
                    tpr, fpr = (pred & y).sum() / y.sum(), (pred & ~y).sum() / (~y).sum()
                    if mejor is None or tpr - fpr > mejor[0]:
                        mejor = (
                            float(tpr - fpr),
                            float(u),
                            "max" if signo == 1 else "min",
                            float(tpr),
                            float(fpr),
                        )
            out["por_caracteristica"].setdefault(k, {})[en] = {
                "auc": round(auc(x, y), 3),
                "youden": round(mejor[0], 3),
                "umbral": mejor[1],
                "sentido": mejor[2],
                "tpr": round(mejor[3], 3),
                "fpr": round(mejor[4], 3),
            }
    return out


def _wrapper(extra: list, presupuesto: float | None = None):
    def f(rgb, prior, gsd=1.0):
        t0, ru = time.perf_counter(), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        r = hv.analizar(rgb, prior, gsd, presupuesto_s_km2=presupuesto)
        extra.append({"t": time.perf_counter() - t0, "rss0": ru, "r": r})
        return r["clases"]

    return f


def evaluar(vs, csv_out: Path, presupuesto: float | None = None) -> list[dict]:
    extra: list[dict] = []
    filas = b.evaluar_metodo(_wrapper(extra, presupuesto), vs)
    # evaluar_metodo salta ventanas sin imagen; las filas llevan 'ventana', alineamos por orden de ejecución
    ids = []
    for r in filas:
        if not ids or ids[-1] != r["ventana"]:
            ids.append(r["ventana"])
    por_v = dict(zip(ids, extra, strict=False))
    b.guardar(filas, csv_out)
    extras = csv_out.with_suffix(".estados.json")
    extras.write_text(
        json.dumps(
            {
                v: {
                    "estado_px": {
                        hv.NOMBRES_ESTADO[i]: int(n)
                        for i, n in enumerate(np.bincount(por_v[v]["r"]["estado"].ravel(), minlength=5))
                        if i
                    },
                    "t_modelos_s": round(por_v[v]["r"]["tiempo_modelos_s"], 2),
                    "presupuesto_s": round(por_v[v]["r"]["presupuesto_s"], 2),
                    "tramos": [
                        {k: (None if isinstance(x, float) and np.isnan(x) else x) for k, x in t.items()}
                        for t in por_v[v]["r"]["tramos"]
                    ],
                    "metodos": por_v[v]["r"]["metodos"],
                }
                for v in por_v
            },
            ensure_ascii=False,
        )
    )
    return filas


def comparar(base: Path, hib: Path, particion: str) -> None:
    """Híbrido vs clásico en las mismas ventanas: FP sobre huellas, % incierto, superficie, tiempo, RAM."""

    def leer(r):
        return [f for f in csv.DictReader(r.open()) if particion in ("todas", f["particion"])]

    h = leer(hib)
    ids = {f["ventana"] for f in h}
    c = [f for f in leer(base) if f["ventana"] in ids]
    for nombre, fs in (("clasico", c), ("hibrido", h)):
        r = b.resumen(fs)
        e = [f for f in fs if f["referencia"] == "edificios_osm"]
        sup = sum(float(f["area_pred_m2"]) for f in e)
        print(
            nombre,
            "| n", len({f["ventana"] for f in fs}),
            "| superficie_m2", round(sup),
            "| incierto_medio_%", round(float(np.mean([float(f["incierto_pct"]) for f in e])), 2),
            "| t_medio_s", round(float(np.mean([float(f["tiempo_s"]) for f in e])), 2),
            "| t_total_s", round(sum(float(f["tiempo_s"]) for f in e), 1),
            "| ram_pico_mb_max", max(float(f["ram_pico_mb"]) for f in e),
        )  # fmt: skip
        for k, v in r.items():
            print("  ", k, {x: v[x] for x in v if x in ("n_ventanas", "fp_neg", "iou", "error_sup_pct")})
    ex = hib.with_suffix(".estados.json")
    if ex.exists():
        d = json.loads(ex.read_text())
        px = {}
        for w in d.values():
            for k, n in w["estado_px"].items():
                px[k] = px.get(k, 0) + n
        tr = [t for w in d.values() for t in w["tramos"]]
        print("estado_px", px, "| tramos", len(tr), "| difíciles", sum(t["dificil"] for t in tr))
        print("t_modelos_s total", round(sum(w["t_modelos_s"] for w in d.values()), 1))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cmd", choices=["calibrar", "evaluar", "comparar"])
    p.add_argument("--particion", default="evaluacion", choices=["ajuste", "evaluacion", "todas"])
    p.add_argument("--csv", type=Path, default=b.DIR_BANCO / "resultados_hibrido.csv")
    p.add_argument("--base", type=Path, default=b.DIR_BANCO / "resultados_clasico.csv")
    p.add_argument("--presupuesto", type=float, help="s/km² de modelos (por defecto config)")
    p.add_argument("--max", type=int, default=0, help="limitar ventanas (pruebas)")
    p.add_argument("--sd", type=Path, help="directorio con npz de SAM2/DINO por ventana (calibrar)")
    a = p.parse_args(argv)
    vs = b.cargar_particion()
    if a.cmd == "calibrar":
        vs = [v for v in vs if v.particion == "ajuste"]
        filas = celdas_ajuste(vs, a.sd)
        res = calibrar(filas)
        SALIDA.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
        print(json.dumps({k: v for k, v in res.items() if k != "por_caracteristica"}))
        for k, v in res["por_caracteristica"].items():
            print(k, json.dumps(v))
        return 0
    if a.cmd == "comparar":
        comparar(a.base, a.csv, a.particion)
        return 0
    if a.particion != "todas":
        vs = [v for v in vs if v.particion == a.particion]
    if a.max:
        vs = vs[: a.max]
    filas = evaluar(vs, a.csv, a.presupuesto)
    print(
        len(filas),
        "filas ->",
        a.csv,
        "| maxrss MB",
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
