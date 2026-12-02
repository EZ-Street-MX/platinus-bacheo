"""Motor HÍBRIDO de visión con selección adaptativa por tramo (~40 m). APAGADO: PLATINUS_HIBRIDO=1.

Interfaz de vision_alt/vision_fundacional: ``segmentar(rgb, prior, gsd_m) -> clases``
(0 desconocido, 1 asfalto, 5 vegetación, 6 otro). Se llama ``hibrido_vision`` porque ``hibrido.py``
ya es el motor de puntos de control.

1. Cada tramo se clasifica por características medibles (contraste de la franja oscura, sombra,
   vegetación, techos cercanos si el llamador entrega las huellas, vegetación sobre el eje, acuerdo
   clásico-eje, ancho clásico, desfase).
2. Fácil -> solo clásico (barato). Difícil -> recorte procesado con SAM2/DINOv2 (+UperNet opcional)
   hasta agotar ``HIBV_PRESUPUESTO_S_KM2``; los difíciles sin presupuesto o sin modelos quedan
   INCIERTOS (nunca clásico solo).
3. En difíciles: asfalto = >= HIBV_VOTOS_MIN métodos coinciden (acuerdo, NO precisión: comparten
   ortofoto y el ajuste lateral del eje); 1 solo voto = incierto (0). Nunca incierto -> m².
Enganche del eje: ``segmentar(..., alinear=f)`` aplica f(prior)->prior antes de todo
(ver ``alinear_con_coreg``, que usa ``coreg_eje`` tal como está).
Imports pesados perezosos vía vision_fundacional; pesos solo locales.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import numpy as np

from . import config
from .segmentacion import ASFALTO, DESCONOCIDO, OTRO, VEGETACION

# estado por píxel (raster ``estado``)
E_FUERA, E_FACIL, E_PROCESADO, E_SIN_PRESUPUESTO, E_SIN_MODELOS = range(5)
NOMBRES_ESTADO = {
    E_FUERA: "fuera",
    E_FACIL: "facil_clasico",
    E_PROCESADO: "dificil_procesado",
    E_SIN_PRESUPUESTO: "dificil_sin_presupuesto",
    E_SIN_MODELOS: "dificil_sin_modelos",
}
CARACTERISTICAS = (
    "contraste",
    "sombra_frac",
    "veg_frac",
    "techos_frac",
    "veg_eje_frac",
    "acuerdo_eje",
    "ancho_clasico_m",
    "desfase_m",
)


def activo() -> bool:
    return bool(config.HIBV_ACTIVO)


def umbrales() -> dict:
    """Umbrales vigentes (config): maximo = difícil si el valor lo supera; minimo = si queda por debajo."""
    return {
        "contraste": ("minimo", config.HIBV_CONTRASTE_MIN),
        "sombra_frac": ("maximo", config.HIBV_SOMBRA_MAX),
        "veg_frac": ("maximo", config.HIBV_VEG_MAX),
        "techos_frac": ("maximo", config.HIBV_TECHOS_MAX),
        "veg_eje_frac": ("maximo", config.HIBV_CAMELLON_MAX),
        "acuerdo_eje": ("minimo", config.HIBV_ACUERDO_MIN),
        "ancho_clasico_m": ("rango", (config.HIBV_ANCHO_MIN_M, config.HIBV_ANCHO_MAX_M)),
        "desfase_m": ("maximo", config.HIBV_DESFASE_MAX_M),
    }


# ------------------------------------------------------------------ tramos y características


def asignar_tramos(prior: np.ndarray, gsd_m: float = 1.0) -> tuple[np.ndarray, int]:
    """Id de tramo por píxel del corredor: celda (HIBV_CELDA_M) del píxel de prior más cercano; -1 fuera."""
    from scipy import ndimage as ndi

    h, w = prior.shape
    cs = max(4, int(round(config.HIBV_CELDA_M / gsd_m)))
    ncx = (w + cs - 1) // cs
    if not prior.any():
        return np.full((h, w), -1, np.int64), ncx
    dist, (ni, nj) = ndi.distance_transform_edt(~prior.astype(bool), return_indices=True)
    cid = (ni // cs) * ncx + nj // cs
    cid[dist * gsd_m > config.HIBV_CORREDOR_M] = -1
    return cid.astype(np.int64), ncx


def _frac(mask: np.ndarray, cid: np.ndarray, n: int, den: np.ndarray) -> np.ndarray:
    ok = cid >= 0
    return np.bincount(cid[ok & mask], minlength=n) / np.maximum(den, 1)


def caracteristicas_tramos(
    rgb: np.ndarray,
    prior: np.ndarray,
    clasico: np.ndarray,
    gsd_m: float = 1.0,
    techos: np.ndarray | None = None,
    tramos_ajuste: list[dict] | None = None,
) -> tuple[list[dict], np.ndarray]:
    """Características por tramo: (dicts con id, y0, x0, n_prior y CARACTERISTICAS; mapa de ids).

    ``techos`` (bool HxW, huellas de edificios de caché local) es opcional; sin él ``techos_frac`` = NaN y no
    interviene. ``clasico``: clases del segmentador clásico en la misma rejilla.
    """
    from .vision_fundacional import _exg, _lum, ajustar_tramos

    g = gsd_m or 1.0
    h, w = prior.shape
    cid, ncx = asignar_tramos(prior, g)
    n = (cid.max() + 1) if (cid >= 0).any() else 0
    if n == 0:
        return [], cid
    cs = max(4, int(round(config.HIBV_CELDA_M / g)))
    ok = cid >= 0
    prior_b = prior.astype(bool)
    n_corr = np.bincount(cid[ok], minlength=n)
    n_prior = np.bincount(cid[prior_b & ok], minlength=n)
    lum = _lum(rgb)
    med = float(np.median(lum[prior_b])) if prior_b.any() else 0.0  # tono típico de la calzada
    sombra = _frac(lum < config.HIBV_SOMBRA_REL * med, cid, n, n_corr)
    veg = _exg(rgb) > config.SEG_EXG_VEGETACION
    veg_f = _frac(veg, cid, n, n_corr)
    from scipy import ndimage as ndi

    cerca = ndi.distance_transform_edt(~prior_b) * g <= config.HIBV_PRIOR_ANCHO_M / 2 + 2.0
    veg_eje = _frac(veg & cerca, cid, n, np.bincount(cid[cerca & ok], minlength=n))
    asf_c = clasico == ASFALTO
    acuerdo = np.bincount(cid[prior_b & asf_c & ok], minlength=n) / np.maximum(n_prior, 1)
    ancho = np.bincount(cid[asf_c & ok], minlength=n) / np.maximum(n_prior, 1) * config.HIBV_PRIOR_ANCHO_M
    techos_f = _frac(techos.astype(bool), cid, n, n_corr) if techos is not None else np.full(n, np.nan)
    tr = tramos_ajuste if tramos_ajuste is not None else ajustar_tramos(rgb, prior_b, g)
    tx = np.array([t["x"] for t in tr], float)
    ty = np.array([t["y"] for t in tr], float)
    tc = np.array([t["contraste"] for t in tr], float)
    tk = np.array([t["k"] for t in tr], float)
    py, px = np.nonzero(prior_b & ok)
    out = []
    for i in np.flatnonzero(n_prior >= config.HIBV_MIN_PRIOR_PX):
        ys, xs = divmod(int(i), ncx)
        m = cid[py, px] == i
        cy, cx = py[m].mean(), px[m].mean()
        # la rejilla puede partir una calzada a lo largo: los tramos de ajuste se toman por cercanía al centro
        cerca_t = np.hypot(ty - cy, tx - cx) <= 0.75 * cs if len(tr) else np.zeros(0, bool)
        out.append(
            {
                "id": int(i),
                "y0": ys * cs,
                "x0": xs * cs,
                "n_prior": int(n_prior[i]),
                "contraste": float(np.median(tc[cerca_t])) if cerca_t.any() else np.nan,
                "sombra_frac": float(sombra[i]),
                "veg_frac": float(veg_f[i]),
                "techos_frac": float(techos_f[i]),
                "veg_eje_frac": float(veg_eje[i]),
                "acuerdo_eje": float(acuerdo[i]),
                "ancho_clasico_m": float(ancho[i]),
                "desfase_m": float(abs(np.median(tk[cerca_t])) * g) if cerca_t.any() else np.nan,
            }
        )
    return out, cid


def dificultad(car: dict, umb: dict | None = None) -> tuple[float, list[str]]:
    """(puntaje, banderas): puntaje = max de razones valor/umbral (>= 1 -> difícil). NaN no interviene,
    excepto contraste NaN (sin tramo ajustable = vía no corroborada) que cuenta como difícil."""
    umb = umb or umbrales()
    razones: dict[str, float] = {}
    for k, (tipo, u) in umb.items():
        v = car.get(k, np.nan)
        if v is None or (isinstance(v, float) and np.isnan(v)):
            if k == "contraste":
                razones[k] = 2.0
            continue
        if tipo == "maximo":
            razones[k] = v / max(u, 1e-9)
        elif tipo == "minimo":
            razones[k] = u / max(v, 1e-9) if v > 0 else 9.0
        else:
            lo, hi = u
            razones[k] = max(v / hi, lo / max(v, 1e-9) if v > 0 else 9.0)
    banderas = [k for k, r in razones.items() if r >= 1.0]
    return (max(razones.values()) if razones else 0.0), banderas


# ------------------------------------------------------------------ votantes


def votantes_por_defecto() -> dict[str, Callable]:
    """SAM2-tiny y DINOv2+LR (vision_fundacional) y, si PLATINUS_HIBV_UPERNET=1, el voto UperNet. Perezoso."""
    from . import vision_fundacional as vf

    v = {"sam2": vf.sam2_prompts, "dino": vf.dino_lr}
    if config.HIBV_UPERNET:
        v["upernet"] = voto_upernet
    return v


def voto_upernet(rgb: np.ndarray, prior: np.ndarray, gsd_m: float | None = 1.0) -> np.ndarray:
    """UperNet-Swin OpenEarthMap (clase 3 = vía) como voto de eje: asfalto solo sobre el prior dilatado.
    Sin pesos locales lanza FileNotFoundError (el motor lo registra como no disponible)."""
    from pathlib import Path

    import torch
    from scipy import ndimage as ndi
    from transformers import UperNetForSemanticSegmentation

    from . import vision_fundacional as vf

    d = Path(config.HIBV_UPERNET_DIR)
    if not d.exists():
        raise FileNotFoundError(d)
    vf._entorno_hf()
    torch.set_num_threads(config.FUND_HILOS)
    if "upernet" not in vf._CACHE:
        vf._CACHE["upernet"] = UperNetForSemanticSegmentation.from_pretrained(str(d)).eval()
    mod = vf._CACHE["upernet"]
    h, w = prior.shape
    mean, std = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
    x = torch.from_numpy(((rgb[..., :3].astype(np.float32) / 255 - mean) / std).transpose(2, 0, 1))[None]
    x = torch.nn.functional.pad(x, (0, -w % 32, 0, -h % 32), mode="replicate")
    with torch.no_grad():
        lg = mod(pixel_values=x).logits
    lg = torch.nn.functional.interpolate(lg, size=(h, w), mode="bilinear", align_corners=False)
    via = (lg.argmax(1)[0] == 3).numpy()
    cerca = ndi.distance_transform_edt(~prior.astype(bool)) * (gsd_m or 1.0) <= config.HIBV_CORREDOR_M
    out = np.full((h, w), OTRO, np.uint8)
    out[via & cerca] = ASFALTO
    return out


def votos_a_clases(
    votos: list[np.ndarray], clases_v: list[np.ndarray], voto_min: int | None = None
) -> np.ndarray:
    """Fusión por votos: ASFALTO si >= voto_min marcan asfalto; 1 voto -> DESCONOCIDO; 0 -> OTRO
    (VEGETACION si todos los que opinan la marcan). Función pura, sin pesos."""
    vm = voto_min or config.HIBV_VOTOS_MIN
    n = np.sum(votos, axis=0) if votos else 0
    out = np.full(votos[0].shape, OTRO, np.uint8)
    if clases_v:
        out[np.all([c == VEGETACION for c in clases_v], axis=0)] = VEGETACION
    out[n == 1] = DESCONOCIDO
    out[n >= vm] = ASFALTO
    if vm > 1:  # con voto_min >= 2 un solo voto jamás es medido
        out[(n >= 1) & (n < vm)] = DESCONOCIDO
    return out


# ------------------------------------------------------------------ motor


def _recortes(mascara_tramos: np.ndarray, gsd_m: float) -> list[tuple[int, int, int, int]]:
    """Cajas (y0, y1, x0, x1) de los grupos de tramos difíciles, con margen y lado mínimo."""
    from scipy import ndimage as ndi

    h, w = mascara_tramos.shape
    mg = int(round(config.HIBV_MARGEN_M / gsd_m))
    lab, k = ndi.label(ndi.binary_dilation(mascara_tramos, iterations=mg))
    cajas = []
    for sl in ndi.find_objects(lab):
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        mn = int(round(config.HIBV_CROP_MIN_M / gsd_m))
        for _ in range(2):
            if y1 - y0 < mn:
                c = (y0 + y1) // 2
                y0, y1 = max(0, min(c - mn // 2, h - mn)), min(h, max(c + mn // 2, mn))
            if x1 - x0 < mn:
                c = (x0 + x1) // 2
                x0, x1 = max(0, min(c - mn // 2, w - mn)), min(w, max(c + mn // 2, mn))
        cajas.append((y0, y1, x0, x1))
    return cajas


def analizar(
    rgb: np.ndarray,
    prior: np.ndarray,
    gsd_m: float | None = 1.0,
    *,
    techos: np.ndarray | None = None,
    alinear: Callable[[np.ndarray], np.ndarray] | None = None,
    votantes: dict[str, Callable] | None = None,
    clasico: Callable | None = None,
    presupuesto_s_km2: float | None = None,
    umb: dict | None = None,
) -> dict:
    """Clasifica, decide y fusiona: {clases, estado, tramos, metodos, tiempo_modelos_s, presupuesto_s}.

    ``tramos``: dicts con características, puntaje, banderas, estado y votos. ``votantes``: nombre ->
    f(rgb, prior, gsd) -> clases (inyectable para pruebas); por defecto SAM2+DINOv2 (+UperNet si se habilita).
    """
    g = gsd_m or 1.0
    h, w = prior.shape
    if alinear is not None:
        prior = alinear(prior)
    prior = prior.astype(bool)
    if clasico is None:
        from .segmentacion import SegmentadorClasico

        def clasico(r, p, gs):
            s = SegmentadorClasico()
            s.gsd_m = gs
            return s.clasificar(r, p)[0]

    c_cl = np.asarray(clasico(rgb, prior, g))
    clases = c_cl.copy()
    estado = np.zeros((h, w), np.uint8)
    car, cid = caracteristicas_tramos(rgb, prior, c_cl, g, techos)
    info = []
    for c in car:
        p, b = dificultad(c, umb)
        info.append(
            {**c, "puntaje": p, "banderas": b, "dificil": p >= 1.0, "estado": "facil_clasico", "votos": {}}
        )
    est_px = np.zeros(cid.shape, np.uint8)
    for t in info:
        est_px[cid == t["id"]] = E_FACIL
    dif = [t for t in info if t["dificil"]]
    res = {"clases": clases, "estado": estado, "tramos": info, "metodos": [], "tiempo_modelos_s": 0.0}
    pres = (presupuesto_s_km2 if presupuesto_s_km2 is not None else config.HIBV_PRESUPUESTO_S_KM2) * (
        h * w * g * g / 1e6
    )
    res["presupuesto_s"] = pres
    if dif:
        mask_dif = np.isin(cid, [t["id"] for t in dif])
        try:
            vot = votantes if votantes is not None else votantes_por_defecto()
        except Exception:  # noqa: BLE001 - sin torch/transformers: no hay modelos
            vot = {}
        cajas = sorted(
            _recortes(mask_dif, g),
            key=lambda c: (
                -max(
                    (t["puntaje"] for t in dif if c[0] <= t["y0"] < c[1] and c[2] <= t["x0"] < c[3]),
                    default=0,
                )
            ),
        )
        gastado, disponibles = 0.0, set()
        procesado = np.zeros((h, w), bool)
        vr = {"clasico": c_cl == ASFALTO}  # votos de asfalto por método (solo donde se procesó)
        for y0, y1, x0, x1 in cajas:
            costo = (y1 - y0) * (x1 - x0) * g * g / 1e6 * config.HIBV_COSTO_S_KM2
            if not vot or gastado + costo > pres:
                continue
            sub_rgb, sub_pr = rgb[y0:y1, x0:x1], prior[y0:y1, x0:x1]
            salidas, t0 = {}, time.perf_counter()
            for nom, f in vot.items():
                try:
                    salidas[nom] = np.asarray(f(sub_rgb, sub_pr, g))
                except Exception:  # noqa: BLE001 - método no disponible (pesos/dependencias): no vota
                    continue
            gastado += time.perf_counter() - t0
            if len(salidas) + 1 < config.HIBV_VOTOS_MIN:
                continue
            disponibles |= set(salidas)
            sub_c = c_cl[y0:y1, x0:x1]
            fus = votos_a_clases(
                [sub_c == ASFALTO] + [s == ASFALTO for s in salidas.values()], [sub_c, *salidas.values()]
            )
            m = mask_dif[y0:y1, x0:x1] & ~procesado[y0:y1, x0:x1]
            clases[y0:y1, x0:x1][m] = fus[m]
            procesado[y0:y1, x0:x1] |= m
            for k, s in salidas.items():
                vr.setdefault(k, np.zeros((h, w), bool))[y0:y1, x0:x1][m] = (s == ASFALTO)[m]
        res["tiempo_modelos_s"] = gastado
        res["metodos"] = sorted(disponibles)
        for t in dif:
            mt = cid == t["id"]
            if procesado[mt].mean() >= 0.5:
                t["estado"] = "dificil_procesado"
                t["votos"] = {k: float((v & mt & procesado).sum()) for k, v in vr.items()}
            else:
                t["estado"] = "dificil_sin_modelos" if not vot else "dificil_sin_presupuesto"
        # difícil no procesado: el clásico solo no es evidencia suficiente -> incierto, nunca m²
        sin = mask_dif & ~procesado
        clases[sin & (c_cl == ASFALTO)] = DESCONOCIDO
    inv = {v: k for k, v in NOMBRES_ESTADO.items()}
    for t in info:
        est_px[cid == t["id"]] = inv[t["estado"]]
    estado[:] = est_px
    nodata = (rgb[..., :3] == config.SEG_NODATA_RGB).all(-1)
    clases[nodata] = DESCONOCIDO
    res["clases"] = clases
    return res


def segmentar(rgb: np.ndarray, prior: np.ndarray, gsd_m: float | None = 1.0, **kw) -> np.ndarray:
    """Interfaz de los segmentadores del banco: f(rgb, prior, gsd) -> clases."""
    return analizar(rgb, prior, gsd_m, **kw)["clases"]


METODOS = {"hibrido": segmentar}


def alinear_con_coreg(lineas, prior_geom, ruta_imagen, rasterizar: Callable, gsd: float | None = None):
    """Enganche del eje: ``coreg_eje.alinear_prior`` tal cual; devuelve ``f(prior)->prior`` (``alinear=``).

    ``rasterizar(geom) -> bool HxW`` lo pone el llamador. Sin movimiento: prior original."""
    from . import coreg_eje

    nuevo, info = coreg_eje.alinear_prior(lineas, prior_geom, ruta_imagen, gsd)
    r = rasterizar(nuevo)

    def f(prior: np.ndarray) -> np.ndarray:
        return r if any(i.get("movido") for i in info) else prior

    f.info = info  # type: ignore[attr-defined]
    return f
