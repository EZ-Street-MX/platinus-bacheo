"""PoC: intervalo creíble del m² de asfalto dentro del `incierto` (no cambia motor ni resultado oficial).

theta_ic = fracción asfalto del incierto de la vía i por causa c:
  logit theta = logit(mu_i) + e_i + d_c ; mu_i = prior jerárquico (Beta-binomial empírico) de la fracción asfalto
  de las zonas resueltas (A/(A+E)); e_i ~ N(0,tau^2) por vía (tau del dato entre vías); d_c ~ N(0,s_c^2) COMÚN a todas
  las vías (sesgo de selección por causa; no se promedia al sumar). Uso: nice python scripts/poc/incierto_bayes.py
"""
import csv, glob, json, difflib, unicodedata
import numpy as np

K = 4000  # réplicas MC
S_C = {"sombra": 1.0, "vegetacion": 1.0, "falta_contraste": 1.0, "baja_resolucion": 1.0, "fallo_algoritmo": 1.0,
       "sin_informacion": 1.0, "confusion_material": 1.5, "error_geometrico": 1.5, "limite_fisico_mds": 1.5,
       "cambio_historico": 1.5}  # sd logit por causa: SUPUESTO (sin etiquetas para estimarlo)


def norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if c.isalnum())


def cargar():
    ref = {norm(r["via"]): r for r in csv.DictReader(open("docs/evaluacion/rango_m2_v8.csv"))}
    out = []
    for f in sorted(glob.glob("data/resultados/v8/*.json")):
        v = json.load(open(f))["vialidades"][0]
        c = v["m2_por_categoria"]
        A, U, E = c["medido"] + c["inferido"], c["incierto"], v["excluido_m2"]
        k = difflib.get_close_matches(norm(v["nombre_osm"]), ref, 1, 0.85)
        out.append(dict(via=v["nombre_osm"], A=A, U=U, E=E, causas=v["incierto_causas_m2"],
                        v5=float(ref[k[0]]["superior_m2_v5"]) if k else None))
    return out


def logit(p): return np.log(p / (1 - p))
def expit(x): return 1 / (1 + np.exp(-x))


def simular(vias, mult=1.0, seed=0):
    rng = np.random.default_rng(seed)
    r = np.array([min(max(v["A"] / (v["A"] + v["E"]), .02), .98) for v in vias])
    tau = np.std(logit(r), ddof=1)                      # dispersión entre vías (dato)
    mu0 = logit(r).mean()
    mu = mu0 + (logit(r) - mu0) * tau**2 / (tau**2 + .25)  # contracción parcial (var. de medición ~.25: supuesto)
    causas = sorted(S_C)
    d = rng.normal(0, 1, (K, len(causas))) * np.array([S_C[c] for c in causas]) * mult
    e = rng.normal(0, tau, (K, len(vias)))
    tot = np.zeros((K, len(vias)))
    for j, c in enumerate(causas):
        Uc = np.array([v["causas"].get(c, 0.0) for v in vias])
        tot += expit(mu + e + d[:, [j]]) * Uc
    return tot, r, tau


def main():
    vias = cargar()
    A, U = sum(v["A"] for v in vias), sum(v["U"] for v in vias)
    print(f"{len(vias)} vías | medido+inferido {A/1e6:.2f} M | incierto {U/1e6:.2f} M m2")
    for mult in (0.5, 1, 2):
        tot, r, tau = simular(vias, mult)
        s = tot.sum(1)
        lo, md, hi = np.percentile(s, [5, 50, 95])
        print(f"sens x{mult}: incierto->asfalto 90% [{lo/1e6:.2f}, {hi/1e6:.2f}] mediana {md/1e6:.2f} M "
              f"| total [{(A+lo)/1e6:.2f}, {(A+hi)/1e6:.2f}] | tau={tau:.2f} r_med={np.median(r):.2f}")
    # referencia débil: fracción de incierto que v5 reclasifica como asfalto (no es verdad de terreno)
    tot, r, _ = simular(vias, 1)
    ok = n = 0
    for i, v in enumerate(vias):
        if v["v5"] is None or v["U"] < 1: continue
        q = (v["v5"] - v["A"]) / v["U"]
        a, b = np.percentile(tot[:, i] / v["U"], [5, 95]); n += 1; ok += a <= q <= b
    print(f"prueba débil v5: fracción v5 dentro del 90% por vía en {ok}/{n}")


if __name__ == "__main__":
    main()
