"""Segmentación multiclase de ortofoto por método clásico (sin pesos, determinista).

Clases (uint8, docs/CONTRATOS_IA.md): 0 desconocido · 1 asfalto · 2 concreto · 3 banqueta/peatonal ·
4 camellón/isleta no pavimentada · 5 vegetación · 6 otro. El método clásico solo produce 0, 1, 2, 5 y 6:
no distingue banqueta (3) ni camellón no vegetado (4).
"""

from __future__ import annotations

from typing import Protocol

import numpy as np

from . import config

DESCONOCIDO, ASFALTO, CONCRETO, BANQUETA, CAMELLON, VEGETACION, OTRO = range(7)
N_CLASES = 7
NOMBRES_CLASE = {
    DESCONOCIDO: "desconocido",
    ASFALTO: "asfalto",
    CONCRETO: "concreto",
    BANQUETA: "banqueta",
    CAMELLON: "camellon",
    VEGETACION: "vegetacion",
    OTRO: "otro",
}


class Segmentador(Protocol):
    nombre: str
    version: str

    def predecir(self, rgb: np.ndarray, prior: np.ndarray | None) -> np.ndarray:
        """rgb (H,W,C>=3) -> probabilidades (K=7,H,W). prior (H,W) uint8: 1 en calzada probable."""
        ...


# ---------------------------------------------------------------- utilidades numpy


def _suma_ventana(a: np.ndarray, n: int) -> np.ndarray:
    """Suma en ventana n×n (bordes replicados) con imagen integral."""
    r = n // 2
    p = np.pad(a, r, mode="edge")
    c = np.pad(p.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    return c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]


def textura_local(v: np.ndarray, n: int) -> np.ndarray:
    """Desviación estándar local n×n."""
    m = _suma_ventana(v, n) / (n * n)
    m2 = _suma_ventana(v * v, n) / (n * n)
    return np.sqrt(np.clip(m2 - m * m, 0.0, None))


def filtro_mediana(a: np.ndarray, n: int) -> np.ndarray:
    """Mediana n×n por canal (bordes replicados): quita ruido/JPEG conservando bordes rectos."""
    if n <= 1:
        return a
    r = n // 2
    h, w = a.shape[:2]
    p = np.pad(a, ((r, r), (r, r), (0, 0)), mode="edge")
    pila = np.stack([p[i : i + h, j : j + w] for i in range(n) for j in range(n)])
    return np.median(pila, axis=0).astype(a.dtype)


def filtro_moda(clases: np.ndarray, n: int) -> np.ndarray:
    """Moda n×n; empates a favor de la clase central."""
    r = n // 2
    p = np.pad(clases, r, mode="edge")
    h, w = clases.shape
    cuentas = np.zeros((N_CLASES, h, w), np.float32)
    for dy in range(n):
        for dx in range(n):
            vec = p[dy : dy + h, dx : dx + w]
            for k in range(N_CLASES):
                cuentas[k] += vec == k
    cuentas[clases, np.arange(h)[:, None], np.arange(w)[None, :]] += 0.5
    return cuentas.argmax(0).astype(np.uint8)


def otsu_1d(x: np.ndarray, bins: int = 128) -> float:
    """Umbral de Otsu sobre valores en [0,1]."""
    hist, bordes = np.histogram(x, bins=bins, range=(0.0, 1.0))
    p = hist / max(hist.sum(), 1)
    centros = (bordes[:-1] + bordes[1:]) / 2
    w0 = p.cumsum()
    mu = (p * centros).cumsum()
    mut = mu[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mut * w0 - mu) ** 2 / (w0 * (1 - w0))
    sb = np.nan_to_num(sb)
    return float(bordes[1:][int(sb.argmax())])


def componentes_conectados(mascara: np.ndarray) -> tuple[np.ndarray, int]:
    """Etiquetado 4-conexo por tramos horizontales + union-find (sin scipy)."""
    h, w = mascara.shape
    etiq = np.zeros((h, w), np.int32)
    padre = [0]

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    prev: list[tuple[int, int, int]] = []
    for y in range(h):
        fila = np.concatenate(([0], mascara[y].astype(np.int8), [0]))
        d = np.diff(fila)
        ini, fin = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        act = []
        j = 0
        for a, b in zip(ini, fin, strict=True):
            lab = 0
            while j < len(prev) and prev[j][1] <= a:
                j += 1
            k = j
            while k < len(prev) and prev[k][0] < b:
                if lab == 0:
                    lab = raiz(prev[k][2])
                else:
                    padre[raiz(prev[k][2])] = lab
                k += 1
            if lab == 0:
                padre.append(len(padre))
                lab = len(padre) - 1
            etiq[y, a:b] = lab
            act.append((a, b, lab))
        prev = act
    tabla = np.array([raiz(i) for i in range(len(padre))])
    _, inv = np.unique(tabla, return_inverse=True)
    etiq = inv[etiq].astype(np.int32)
    # unique asigna 0 a la etiqueta 0 (fondo): se conserva
    return etiq, int(etiq.max())


# ---------------------------------------------------------------- segmentador clásico


class SegmentadorClasico:
    """Reglas por color/brillo/textura con umbrales de brillo adaptativos por imagen (teselas incluidas).

    Limitaciones: umbrales por llamada (por tesela), sin consistencia entre teselas; asfalto envejecido
    claro vs concreto oscuro se confunden; sombras de árboles/edificios se descartan como desconocido.
    """

    nombre = "clasico"
    version = "0.1"

    def __init__(self) -> None:
        self.diagnosticos: list[dict] = []
        self.gsd_m: float | None = None  # GSD de la imagen (lo fija medicion); None = calibración de 6.5 cm
        self.techos: np.ndarray | None = None  # huellas (bool HxW) de la tesela; lo fija medicion

    def predecir(self, rgb: np.ndarray, prior: np.ndarray | None) -> np.ndarray:
        probs, diag = self.predecir_con_diagnostico(rgb, prior)
        self.diagnosticos.append(diag)
        return probs

    def clasificar(self, rgb: np.ndarray, prior: np.ndarray | None) -> tuple[np.ndarray, dict]:
        """Devuelve (clases uint8 (H,W), diagnóstico)."""
        c = config
        if rgb.ndim != 3 or rgb.shape[2] < 3:
            raise ValueError("rgb debe ser (H,W,C>=3)")
        a = rgb[..., :3].astype(np.float32)
        escala = 255.0 if rgb.dtype == np.uint8 else (65535.0 if rgb.dtype == np.uint16 else 1.0)
        a = a / escala
        h, w = a.shape[:2]
        banderas: list[str] = []
        nodata = (rgb[..., :3] == c.SEG_NODATA_RGB).all(-1)
        prior_b = np.zeros((h, w), bool) if prior is None else prior.astype(bool)
        if prior is None:
            banderas.append("sin_prior")

        v = a.max(-1)
        # La saturación es lo que el ruido/JPEG rompe en pavimento oscuro: se mide en la imagen con mediana;
        # vegetación, sombra y brillo usan la imagen original para no erosionar elementos estrechos.
        af = filtro_mediana(a, c.px_gsd(c.SEG_MEDIANA_PX, self.gsd_m, 3))
        mxf, mnf = af.max(-1), af.min(-1)
        s = np.where(mxf > 0, (mxf - mnf) / np.maximum(mxf, 1e-6), 0.0)
        suma = np.maximum(a.sum(-1), 1e-6)
        rn, gn, bn = a[..., 0] / suma, a[..., 1] / suma, a[..., 2] / suma
        exg = 2 * gn - rn - bn
        tex = textura_local(v, c.px_gsd(c.SEG_VENTANA_TEXTURA_PX, self.gsd_m, 3))

        sombra = (v < c.SEG_V_SOMBRA) | nodata
        verde = (exg > c.SEG_EXG_VEGETACION) | ((exg > c.SEG_EXG_VEG_TEXTURA) & (tex > c.SEG_TEXTURA_ALTA))
        # Confirmar con la imagen suavizada: el ruido genera ExG espurio, la vegetación real lo conserva.
        sf = np.maximum(af.sum(-1), 1e-6)
        exg_f = (2 * af[..., 1] - af[..., 0] - af[..., 2]) / sf
        verde &= exg_f > c.SEG_EXG_VEG_TEXTURA
        veg = verde & ~sombra
        candidato = ~sombra & ~veg & (s < c.SEG_S_MAX_PAVIMENTO)

        ajuste = candidato & prior_b
        n_ajuste = int(ajuste.sum())
        umbral = None
        dos_grupos = False
        bimodal_ref = None  # grupo oscuro de Otsu si hay bimodalidad moderada (sin llegar a 'dos_grupos')
        diag: dict = {
            "n_pixeles_ajuste": n_ajuste,
            "fraccion_nodata": float(nodata.mean()),
            "fraccion_vegetacion": float(veg.mean()),
            "textura_media_prior": float(tex[prior_b].mean()) if prior_b.any() else None,
        }
        if n_ajuste < c.SEG_MIN_PIXELES_AJUSTE:
            banderas.append("ajuste_insuficiente")
            banderas.append("concreto_no_separable")
        else:
            x = v[ajuste]
            t = otsu_1d(x)
            osc, cla = x[x <= t], x[x > t]
            if len(osc) and len(cla):
                c0, c1 = float(osc.mean()), float(cla.mean())
                sig = float(np.sqrt((osc.var() * len(osc) + cla.var() * len(cla)) / len(x)))
                f0, f1 = len(osc) / len(x), len(cla) / len(x)
                sep = c1 - c0
                dos_grupos = (
                    sep > c.SEG_K_SEPARACION * sig
                    and sep > c.SEG_SEPARACION_MIN_V
                    and min(f0, f1) > c.SEG_FRACCION_MIN_GRUPO
                )
                if (
                    not dos_grupos
                    and sep > c.SEG_K_BIMODAL_REF * sig
                    and sep > c.SEG_BIMODAL_REF_MIN_V
                    and min(f0, f1) > c.SEG_FRACCION_MIN_GRUPO
                ):
                    bimodal_ref = t
                diag.update(
                    centros_v=(c0, c1), sigma_intragrupo=sig, fracciones=(f0, f1), separacion_v=sep
                )
            if dos_grupos:
                umbral = t
            else:
                banderas.append("concreto_no_separable")

        pav_oscuro = candidato if umbral is None else candidato & (v <= umbral)
        if umbral is None and n_ajuste >= c.SEG_MIN_PIXELES_AJUSTE:
            # Sin dos grupos, "candidato" (S baja) admite suelo, banquetas y concreto (DECISIONS #25):
            # solo es asfalto lo cercano en brillo y tono (r-b) a la referencia del eje.
            vf, rb = mxf, af[..., 0] - af[..., 2]  # imagen con mediana: robusto al ruido
            # Eje con suelo/acera mezclado (prior más ancho que la calzada): la referencia es el grupo oscuro
            # de Otsu, no la mediana de la mezcla (que admitía suelo con dv fijo).
            ref = ajuste if bimodal_ref is None else ajuste & (v <= bimodal_ref)
            if bimodal_ref is not None:
                banderas.append("referencia_grupo_oscuro")
            v_ref, rb_ref = float(np.median(vf[ref])), float(np.median(rb[ref]))
            mad = lambda x, r: 1.4826 * float(np.median(np.abs(x[ref] - r)))  # noqa: E731
            dv = max(c.SEG_DV_ASFALTO_REF, 3 * mad(vf, v_ref))  # tolera el ruido real de la imagen
            drb = max(c.SEG_DRB_ASFALTO_REF, 3 * mad(rb, rb_ref))
            cerca = (vf <= v_ref + dv) & (rb <= rb_ref + drb)
            pav_oscuro = candidato & cerca
            diag.update(v_ref=v_ref, rb_ref=rb_ref)
            banderas.append("asfalto_por_referencia")
        pav_claro = candidato & (v > umbral) if umbral is not None else np.zeros((h, w), bool)

        clases = np.full((h, w), OTRO, np.uint8)
        clases[sombra] = DESCONOCIDO
        clases[veg] = VEGETACION
        clases[pav_oscuro] = ASFALTO
        clases[pav_claro] = CONCRETO
        clases = filtro_moda(clases, c.px_gsd(c.SEG_MODA_PX, self.gsd_m))
        clases[nodata] = DESCONOCIDO

        # Conectividad: asfalto/concreto solo si el componente toca el prior de eje.
        for k in (ASFALTO, CONCRETO):
            etiq, n = componentes_conectados(clases == k)
            if n:
                solape = np.bincount(etiq[prior_b].ravel(), minlength=n + 1)
                bueno = solape >= c.SEG_MIN_SOLAPE_PRIOR_PX
                bueno[0] = True
                huerfano = ~bueno[etiq] & (etiq > 0)
                clases[huerfano] = OTRO
        if config.TECHOS_MODO:
            from . import techos as _techos

            gsd = self.gsd_m if self.gsd_m else 0.065
            tm = self.techos if self.techos is not None and self.techos.shape == clases.shape else None
            clases, n_osm, n_geo = _techos.aplicar(clases, prior_b, gsd, tm)
            diag.update(techos_osm_px=n_osm, techos_geom_px=n_geo)
        diag.update(umbral_v=umbral, dos_grupos=dos_grupos, banderas=banderas)
        return clases, diag

    def predecir_con_diagnostico(self, rgb: np.ndarray, prior: np.ndarray | None) -> tuple[np.ndarray, dict]:
        clases, diag = self.clasificar(rgb, prior)
        probs = np.zeros((N_CLASES, *clases.shape), np.float32)
        np.put_along_axis(probs, clases[None].astype(np.intp), 1.0, axis=0)
        return probs, diag
