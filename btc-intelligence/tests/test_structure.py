import numpy as np

from btcintel import structure as st
from btcintel.backtest.structure_bt import evaluate_structure, synthetic, trend_by_tf
from btcintel.bars import bars_to_arrays


def arr(closes, spread=0.3):
    c = np.asarray(closes, float)
    o = np.concatenate(([c[0]], c[:-1]))
    return {"t": np.arange(len(c)) * 300_000.0, "o": o, "h": np.maximum(o, c) + spread, "l": np.minimum(o, c) - spread,
            "c": c, "v": np.ones(len(c)), "bv": np.full(len(c), 0.5)}


def zigzag(legs, amp=10.0, per=8, start=100.0):
    out, px = [], start
    for k, sgn in enumerate(legs):
        step = sgn * amp / per
        for _ in range(per):
            px += step
            out.append(px)
    return out


UP = [1, -0.5] * 6   # picos y valles crecientes


def test_uptrend_hh_hl_bos():
    r = st.analyze(arr(zigzag(UP)))
    assert r["trend"] == "alcista"
    assert "HH" in r["secuencia"] and "HL" in r["secuencia"]
    assert any(e["tipo"] == "BOS" for e in st.scan(arr(zigzag(UP)))["events"])


def test_reversal_choch():
    s = st.scan(arr(zigzag(UP + [-2.5, 1, -2.5, 1, -2.5])))
    assert any(e["tipo"] == "CHoCH" and e["dir"] == -1 for e in s["events"])
    assert st.analyze(arr(zigzag(UP + [-2.5, 1, -2.5, 1, -2.5])))["trend"] == "bajista"


def test_fvg_detected_and_filled():
    c = [100, 100, 100, 100, 100]
    a = arr(c + [100, 105, 110, 111])          # salto alcista: hueco entre high[k-2] y low[k]
    a["h"][5] = 101; a["l"][5] = 99; a["l"][7] = 109
    g = [x for x in st.fvgs(a) if x["dir"] == 1]
    assert g and not g[0]["relleno"]
    assert st.analyze(a)["fvg"]
    b = arr(c + [100, 105, 110, 111, 100])
    b["h"][5] = 101; b["l"][5] = 99; b["l"][7] = 109; b["l"][9] = 95
    assert [x for x in st.fvgs(b) if x["dir"] == 1][0]["relleno"]


def test_causality():
    full = arr(zigzag(UP + [-2.5, 1, -2.5, 1, -2.5, 1]))
    cut = 70
    a = {k: v[:cut] for k, v in full.items()}
    e1 = st.scan(a)["events"]
    e2 = [e for e in st.scan(full)["events"] if e["idx"] < cut]
    assert e1 == e2
    s1 = [(w["idx"], w["etq"]) for w in st.scan(a)["swings"]]
    s2 = [(w["idx"], w["etq"]) for w in st.scan(full)["swings"] if w["conf"] < cut]
    assert s1 == s2
    t = trend_by_tf(arr(np.cumsum(np.random.default_rng(1).normal(0, 1, 600)) + 1000))
    t2 = trend_by_tf({k: v[:400] for k, v in arr(np.cumsum(np.random.default_rng(1).normal(0, 1, 600)) + 1000).items()})
    for tf in t:
        assert np.array_equal(t[tf][:400], t2[tf])


def test_mtf_and_evidence():
    a = arr(zigzag(UP * 4))
    m = st.mtf({"5m": a, "15m": st.resample(a, 3), "1h": st.resample(a, 12)})
    assert "4h" in m["por_tf"] and m["por_tf"]["5m"]["trend"] == "alcista"
    ev = st.evidences(m)
    assert ev and all(e.key.startswith("estructura_") and e.weight == 0 and e.kind in ("confirma", "contexto") for e in ev)


def test_random_walk_not_used():
    a = bars_to_arrays(synthetic(6000, seed=3))
    r = evaluate_structure(a, 3, 0.0009, n_folds=4, n_perm=20, datos_reales=True)
    assert r["usar"] is False
    assert evaluate_structure(a, 3, 0.0009, n_folds=4, n_perm=5, datos_reales=False)["usar"] is False
