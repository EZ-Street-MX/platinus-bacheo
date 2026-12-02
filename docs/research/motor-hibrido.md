# Motor híbrido adaptativo por tramo (`platinus/hibrido_vision.py`), 2026-12-02

Apagado por defecto (`PLATINUS_HIBRIDO=1`, constantes `HIBV_*` al final de `config.py`). No es `hibrido.py` (puntos de control).
Código de evaluación: `scripts/eval_hibrido.py` (`calibrar | evaluar | comparar`); tests sin pesos: `tests/test_hibrido_vision.py`.
Banco común (#137), 1 m INEGI 2010, CPU 2 hilos **compartida** (carga 4-7 en 4 núcleos: los tiempos son pesimistas).

## Diseño
1. Se parte el eje en tramos de ~40 m (rejilla; cada píxel del corredor ±18 m va al tramo del píxel de prior más cercano).
2. Por tramo se miden: contraste de la franja oscura vs flancos, fracción de sombra, vegetación (ExG) en el corredor y
   sobre el eje, huellas de techos (`techos=` opcional, caché local del llamador), acuerdo clásico-eje, ancho del
   asfalto clásico (área/longitud de eje) y desfase lateral eje-pavimento. Puntaje = máx. razón valor/umbral; ≥ 1 = difícil.
3. Fácil → solo clásico. Difícil → recorte (≥ 200 m) con SAM2-tiny + DINOv2+LR (+UperNet con `PLATINUS_HIBV_UPERNET=1`),
   en orden de puntaje hasta agotar `HIBV_PRESUPUESTO_S_KM2` (150). **Medido** = ≥ 2 métodos (clásico incluido) marcan
   asfalto; 1 solo voto → incierto (0); difícil sin presupuesto/sin pesos → incierto, nunca clásico solo.
4. Enganche del eje: `segmentar(..., alinear=f)` aplica `f(prior)->prior` primero; `alinear_con_coreg(...)` usa
   `coreg_eje.alinear_prior` tal cual (hoy no mueve en Solidaridad). El ajuste lateral propio de SAM/DINO sigue activo.

## Calibración (solo ventanas de AJUSTE; `docs/evaluacion/banco/hibrido_calibracion.json`)
14 ventanas con salidas SAM2/DINO de ventana completa (las 8 con huellas + 6). Dos etiquetas por tramo: FP del clásico sobre
huellas (n=16 tramos con huellas, 6 FP; independiente pero minúscula) y discrepancia (>35 % del asfalto clásico no lo
confirma SAM2∪DINO; n=214, 91 positivos; es acuerdo, no verdad). Solo `ancho_clasico_m` separa en ambas (AUC 0.75 / 0.79);
contraste, sombra, vegetación, acuerdo y desfase ≈ azar (AUC 0.45-0.60) o n insuficiente. Se fijó `ancho > 24 m` (mejor
Youden sumado: tpr 0.67/0.78, fpr 0.20/0.32; 51 % de tramos difíciles) y `contraste < 6` (= `FUND_CONTRASTE_MIN`); el resto
son umbrales a priori sin respaldo empírico. `techos_frac` no se calibra (usar huellas como entrada sería circular).
Costo SAM2+DINOv2 medido: 226 s/km² (mediana, n=14) → `HIBV_COSTO_S_KM2=250`.

## Evaluación (26 ventanas / 9 calles, partición `evaluacion`; clásico = `resultados_clasico.csv`)
| | clásico | híbrido (presup. 150) | híbrido sin modelos | híbrido presup. 1000 |
|---|---|---|---|---|
| FP sobre huellas OSM (% m² huella) | 24.9 (IC95 3.7-56.4) | **17.0** (3.6-36.5) | 17.0 (solo fáciles) | 17.1 (3.6-36.5) |
| FP m² / superficie "asfalto" m² | 4931 / 375 655 | 3375 / 253 169 | 3375 / 161 526 | 3383 / 289 692 |
| % incierto (media por ventana) | 0.0 | 18.0 | 34.9 | 15.7 |
| tiempo por ventana (0.16 km²) | 0.26 s | 18.4 s (≈115 s/km²) | 0.40 s | 31.4 s (≈196 s/km²) |
| RAM pico tracemalloc (sin torch) / RSS proceso | 42 MB / ~0.6 GB | 369 MB / 2.2 GB | 42 MB / 0.57 GB | 472 MB / 2.3 GB |
| OAM 2020 (n=1; mismo método, otra fecha) IoU / prec. / recall | 0.75 / 0.76 / 0.98 | 0.12 / 0.84 / 0.13 | – | 0.27 / 0.70 / 0.30 |
Tramos: 480; 281 difíciles (59 %: más que en ajuste, 51 %). Con presupuesto 150 se procesó el 51 % de los px de tramos difíciles; el
resto (183 k px) quedó incierto. En tramos procesados (144), px de asfalto: clásico 143 k, DINO 91 k (63 %), SAM2 56 k (39 %).

## Lectura honesta
- FP -32 % en m² (4931→3375) pero los IC95 se solapan por completo (9 calles, 20 k m² de negativos): **no es significativo**.
  Todo el FP restante está en tramos *fáciles* (el modo "sin modelos" tiene el mismo FP): el enrutador no detecta los techos
  que el clásico confunde (en ajuste, TPR 0.67 y FPR 0.20 sobre FP-huellas). Los modelos en tramos difíciles no añadieron FP.
- La mejora se paga con -33 % de superficie y 18 % de incierto; la superficie "medida" es **acuerdo** clásico/SAM2/DINO
  (comparten ortofoto y el ajuste lateral del eje; DINO ≈ ancho del clásico en bajo contraste), **no precisión**. Sin
  verdad de campo no se afirma < 5 % ni que el ancho sea correcto; la OAM (n=1) solo dice que el híbrido es más conservador.
- No se cumple "menos incierto que el modelo solo": con 150 s/km² el 38 % de los px difíciles no se procesa. Subir el presupuesto
  baja incierto (18→15.7 %) y duplica el tiempo; el costo de modelos (~200 s/km²) hace inviable procesar toda una ciudad en CPU
  sin priorizar. El clásico solo es ~70x más rápido (0.26 vs 18.4 s) y no sabe dudar.
- UperNet: implementado y verificado con 1 recorte (13 s/0.04 km², 81 % de sus px dentro del asfalto clásico), **no evaluado** en
  el banco ni en tests (requiere pesos); sigue apagado.
- Siguientes pasos: (1) añadir huellas (`techos=`) en producción y medir en banco con huellas de otra fuente; (2) enganchar
  `coreg_eje` mejorado (rama geometria-vial) y re-evaluar; (3) positivos independientes (#117) para dejar de reportar acuerdo.
