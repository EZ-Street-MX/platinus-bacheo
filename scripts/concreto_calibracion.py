"""Calibra/evalúa el detector de concreto (platinus/concreto.py) con surface= de OSM como etiqueta débil.

Extrae rasgos por tramo (40 m) de ways con surface=asphalt|concrete* sobre la ortofoto 2010 (1 m), parte por
calle (hash del nombre: ajuste/evaluación) y reporta precisión/recall/IC en evaluación.
Uso: python scripts/concreto_calibracion.py [--salida data/resultados/concreto_calibracion.json]"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import rasterio
from shapely.geometry import LineString
from shapely.ops import substring

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from platinus import concreto, config, geo  # noqa: E402

TRAMO_M = 40.0


def _etiqueta(s: str | None) -> int | None:
    if s == "asphalt":
        return 0
    if s and s.startswith("concrete") and ";" not in s:
        return 1
    return None


def _parte(nombre: str) -> str:
    return "ajuste" if int(hashlib.md5(nombre.encode()).hexdigest(), 16) % 10 < 6 else "evaluacion"


def _teselas():
    out = []
    for j in sorted((config.DATA_DIR / "ortofotos").glob("*.json")):
        t = j.with_suffix(".tif")
        if t.is_file():
            with rasterio.open(t) as s:
                out.append((t, s.bounds))
    return out


def filas() -> list[dict]:
    teselas = _teselas()
    con = sqlite3.connect(config.RUTA_INDICE)
    res, cache = [], {}
    for wid, name, tj, gj in con.execute("select id,name,tags_json,geom_json from ways"):
        tg = json.loads(tj)
        et = _etiqueta(tg.get("surface"))
        if (
            et is None
            or "highway" not in tg
            or tg["highway"] in ("footway", "path", "cycleway", "track", "steps", "pedestrian")
        ):
            continue
        g = json.loads(gj)
        xy = geo.a_utm([c["lon"] for c in g], [c["lat"] for c in g])
        lin = LineString(xy)
        if lin.length < TRAMO_M:
            continue
        n = int(lin.length // TRAMO_M)
        for i in range(n):
            t = substring(lin, i * lin.length / n, (i + 1) * lin.length / n)
            x0, y0, x1, y1 = t.bounds
            tes = next(
                (
                    p
                    for p, b in teselas
                    if b.left <= x0 - 8 and b.right >= x1 + 8 and b.bottom <= y0 - 8 and b.top >= y1 + 8
                ),
                None,
            )
            if tes is None:
                continue
            if tes not in cache:
                if len(cache) > 3:
                    cache.clear()
                with rasterio.open(tes) as s:
                    cache[tes] = (s.read([1, 2, 3]).transpose(1, 2, 0), (s.bounds.left, s.bounds.top))
            img, org = cache[tes]
            px, perfil = concreto.muestrear_banda(img, org, 1.0, t, 1.5)
            c = concreto.caracteristicas(px, perfil)
            if c is None:
                continue
            res.append(
                {"way": wid, "calle": name or f"way{wid}", "y": et, "parte": _parte(name or f"way{wid}"), **c}
            )
    return res


def _wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [float("nan")] * 2
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(c - h), 3), round(float(c + h), 3)]


def ajustar(f: list[dict]) -> dict:
    from sklearn.linear_model import LogisticRegression

    x = np.array([concreto.vector(r) for r in f])
    y = np.array([r["y"] for r in f])
    mu, sd = x.mean(0), x.std(0) + 1e-9
    m = LogisticRegression(class_weight="balanced", C=1.0).fit((x - mu) / sd, y)
    return {
        "mu": mu.tolist(),
        "sd": sd.tolist(),
        "w": m.coef_[0].tolist(),
        "b": float(m.intercept_[0]),
        "umbral": 0.5,
    }


def evaluar(f: list[dict], modelo: dict, umbral: float) -> dict:
    y = np.array([r["y"] for r in f])
    p = np.array([concreto.puntuar(r, modelo) for r in f])
    pred = p >= umbral
    tp, fp, fn = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum()), int((~pred & (y == 1)).sum())
    return {
        "n": len(f),
        "n_concreto": int((y == 1).sum()),
        "n_calles": len({r["calle"] for r in f}),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "ic_precision": _wilson(tp, tp + fp),
        "recall": round(tp / (tp + fn), 3) if tp + fn else None,
        "ic_recall": _wilson(tp, tp + fn),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default=str(config.DATA_DIR / "resultados" / "concreto_calibracion.json"))
    a = ap.parse_args()
    f = filas()
    aj = [r for r in f if r["parte"] == "ajuste"]
    ev = [r for r in f if r["parte"] == "evaluacion"]
    print("tramos", len(f), "ajuste", len(aj), "eval", len(ev), "concreto", sum(r["y"] for r in f))
    for k in ("v_med", "s_med", "rb_med", "mad_v", "junta"):
        for et in (0, 1):
            v = np.array([r[k] for r in aj if r["y"] == et and r[k] == r[k]])
            print(
                f"{k} y={et} med {np.median(v):.3f} q {np.percentile(v, 25):.3f}-{np.percentile(v, 75):.2f}"
            )
    if sum(r["y"] for r in aj) < 5 or sum(r["y"] for r in ev) < 5:
        print("datos insuficientes de concreto")
        return 1
    modelo = ajustar(aj)
    # umbral elegido SOLO en ajuste: máxima exactitud balanceada
    mejor = max(
        np.arange(0.3, 0.95, 0.05),
        key=lambda u: (lambda e: (e["recall"] or 0) * (e["precision"] or 0))(evaluar(aj, modelo, u)),
    )
    modelo["umbral"] = round(float(mejor), 2)
    out = {"modelo": modelo, "ajuste": evaluar(aj, modelo, mejor), "evaluacion": evaluar(ev, modelo, mejor)}
    Path(a.salida).parent.mkdir(parents=True, exist_ok=True)
    Path(a.salida).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("ajuste", "evaluacion")})[:1200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
