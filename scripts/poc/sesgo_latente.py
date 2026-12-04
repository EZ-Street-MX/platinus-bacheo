"""Sesgo latente de v8 por clase de ancho: frontera estocastica censurada (Tobit + error compuesto).

Modelo por tramo-lado i y fuente de tope k (MDS libre, Mapillary objeto):  D_ik = semi_i - T_ik = b + v_ik - u_ik,
u>=0 (retranqueo, semi-normal sigma_u,k), v~N(0, sigma_v,k) (ruido), b = sesgo de semiancho del motor (compartido por fuentes).
MDS con libre censurado (>=30 m): D <= semi-30 (censura izquierda). Mapillary sin objeto: ausente (supuesto MAR).
Sin referencia real todo es condicional a los supuestos; no es una medida de error. Uso: nice python scripts/poc/sesgo_latente.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import skewnorm

R = Path(__file__).resolve().parents[2] / "docs" / "evaluacion"
CLASES = [("<12", 0, 12), ("12-15", 12, 15), (">=15", 15, 1e9)]
import os
NBOOT = int(os.environ.get('NBOOT', 30))


def cargar():
    f = pd.read_csv(R / "mapillary_features.csv")
    m = pd.read_csv(R / "mds_tramos_v6_v7.csv")[["via", "d_m", "lado", "libre_m", "libre_censurado"]]
    d = f.merge(m, on=["via", "d_m", "lado"], how="left")
    d["clase"] = pd.cut(d.ancho_m, [c[1] for c in CLASES] + [1e9], labels=[c[0] for c in CLASES], right=False)
    return d


def nll_fuente(p, D, cen, c):
    """Log-verosimilitud negativa de una fuente. p=(b, log su, log sv)."""
    b, su, sv = p[0], np.exp(p[1]), np.exp(p[2])
    s = np.hypot(su, sv)
    a = -su / sv
    ll = skewnorm.logpdf(D[~cen], a, loc=b, scale=s).sum()
    if cen.any():
        ll += np.log(np.clip(skewnorm.cdf(c[cen], a, loc=b, scale=s), 1e-300, 1)).sum()
    return -ll


def nll_conj(p, fuentes):
    b = p[0]
    return sum(nll_fuente([b, p[1 + 2 * j], p[2 + 2 * j]], *fu) for j, fu in enumerate(fuentes))


def ajusta(fuentes, b0=0.0):
    x0 = [b0] + [np.log(2.0), np.log(2.0)] * len(fuentes)
    r = minimize(nll_conj, x0, args=(fuentes,), method="L-BFGS-B",
                 bounds=[(-15, 15)] + [(-3, 3.5)] * (2 * len(fuentes)))
    return r.x[0], r.fun, r


def fuentes_de(d, semi):
    s = d[semi].to_numpy()
    out = []
    t = d.tope_m.to_numpy()
    k = ~np.isnan(t)
    out.append((s[k] - t[k], np.zeros(k.sum(), bool), np.zeros(k.sum())))
    ok = d.libre_m.notna().to_numpy()
    cen = d.libre_censurado.to_numpy()[ok] == 1
    si, li = s[ok], d.libre_m.to_numpy()[ok]
    out.append((si - li, cen, si - 30.0))  # censurado: D <= semi - 30
    return out


def intervalo_perfil(fuentes, bhat, fmin, lo=-8, hi=8):
    """IC95 por verosimilitud perfilada de b (chi2_1 = 3.84)."""
    def perf(b):
        x0 = [np.log(2.0), np.log(2.0)] * len(fuentes)
        f = lambda q: nll_conj(np.r_[b, q], fuentes)
        return minimize(f, x0, method="L-BFGS-B", bounds=[(-3, 3.5)] * (2 * len(fuentes))).fun - fmin - 1.92
    g = np.linspace(lo, hi, 25)
    v = np.array([perf(b) for b in g])
    dentro = g[v <= 0]
    return (dentro.min(), dentro.max()) if len(dentro) else (np.nan, np.nan)


def main():
    d = cargar()
    print("tramo-lado", len(d), "con tope Mapillary", d.tope_m.notna().sum(), "con MDS", d.libre_m.notna().sum())
    vias = d.via.unique()
    rng = np.random.default_rng(1)
    filas = []
    for nom, lo, hi in CLASES:
        dc = d[d.clase == nom]
        row = {"clase": nom, "n": len(dc), "semi_v8_med": dc.semi_v8.mean(),
               "rango_v5_v8_m": (dc.semi_v5 - dc.semi_v8).mean()}
        for mot in ("semi_v8", "semi_v5"):
            fu = fuentes_de(dc, mot)
            b, f, _ = ajusta(fu)
            # fuentes por separado (consistencia)
            bsep = [ajusta([x])[0] for x in fu]
            # bootstrap por via
            grp = {v: g for v, g in dc.groupby('via')}
            s0 = [v for v in vias if v in grp]
            bb = []
            for _ in range(NBOOT):
                s = rng.choice(s0, len(s0))
                dd = pd.concat([grp[v] for v in s])
                bb.append(ajusta(fuentes_de(dd, mot))[0])
            pl = intervalo_perfil(fu, b, f)
            # cota dura: media de D con retranqueo>=0 -> b >= E[D] (solo Mapillary, sin censura)
            D = fu[0][0]
            row.update({f"{mot}_b": b, f"{mot}_b_map": bsep[0], f"{mot}_b_mds": bsep[1],
                        f"{mot}_boot_lo": np.percentile(bb, 2.5), f"{mot}_boot_hi": np.percentile(bb, 97.5),
                        f"{mot}_perfil_lo": pl[0], f"{mot}_perfil_hi": pl[1], f"{mot}_ED_map": D.mean()})
        filas.append(row)
    out = pd.DataFrame(filas)
    # cruce B (Mapillary 2D, sigma 5.3 m, sesgo supuesto 0..+21 %) vs A (motor v4, otra version): solo verificacion
    af = pd.read_csv(R / "anchos_fusionados.csv")
    af = af[af.excluido.isna() & af.A_2010_m.notna() & af.B_2023_m.notna()]
    dif0 = (af.A_2010_m - af.B_2023_m)
    dif21 = (af.A_2010_m - af.B_2023_m / 1.21)
    bv = af.groupby("via")
    ga = {v: g for v, g in af.groupby('via')}
    boot = []
    for _ in range(NBOOT):
        s = rng.choice(af.via.unique(), af.via.nunique())
        a = pd.concat([ga[v] for v in s])
        boot.append(((a.A_2010_m - a.B_2023_m).mean(), (a.A_2010_m - a.B_2023_m / 1.21).mean()))
    boot = np.array(boot)
    pd.set_option("display.width", 250)
    print(out.round(2).T.to_string())
    print(f"B-vs-A (v4, n={len(af)}, {af.via.nunique()} vias): mean(A-B)={dif0.mean():.2f} m; con B/1.21={dif21.mean():.2f} m; "
          f"IC95 via-boot ({np.percentile(boot[:,0],2.5):.2f},{np.percentile(boot[:,0],97.5):.2f}) / ({np.percentile(boot[:,1],2.5):.2f},{np.percentile(boot[:,1],97.5):.2f}) m de ancho total")
    out.to_csv(R / "sesgo_latente.csv", index=False)


if __name__ == "__main__":
    sys.exit(main())
