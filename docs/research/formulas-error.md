# Fórmulas y métodos para bajar y acotar el error de superficie (2026-12-03)

Alcance: carpeta asfáltica por vía desde INEGI 2010 1 m (+ Mapillary 2023, S2 2025, OSM, NOM). Todo lo de abajo es
**teoría o PoC con referencia NO independiente** (OAM 2020 = mismo segmentador clásico, n = 1 ventana). No hay referencia
independiente de positivos: ninguna cifra aquí es un error medido ni respalda < 5 %.
Código: `scripts/presupuesto_error.py` (→ `docs/evaluacion/presupuesto_error.csv`), `scripts/poc/subpixel_oam.py`,
`scripts/poc/perfil_oam.py`; test sintético `tests/test_presupuesto_error.py`.

## 1. Hallazgo clave: la geometría manda (P/A)
Para una calzada de ancho W, P/A ≈ 2/W. En los 51 resultados reales (`data/resultados/nuevo`), P/A mediana = **0.20 m⁻¹**
(2A/P ≈ 10 m: calzadas por sentido separadas por camellón). Por tanto **cada metro de desplazamiento sistemático del borde
≈ 20 % de superficie**. Para < 5 % por borde hace falta |sesgo de borde| < 0.25 m = ¼ px a GSD 1 m.
El error aleatorio de cuantización (σ_q = √(P·g³/12)) es despreciable: mediana 0.05 % de A. **Lo que pesa es el sesgo
correlado (borde movido igual en todo un tramo), no el ruido por píxel.** En OAM, +28.9 % ≙ +1.38 m de desplazamiento
firmado medio por metro de borde (`subpixel_oam.py`), coherente con P/A.

## 2. Presupuesto teórico real por vía (`presupuesto_error.csv`, 51 vías, 408 filas)
A = medido+inferido; P = perímetro exterior de medido∪inferido∪incierto (simplif. 0.5 m); incierto como intervalo
[A, A+incierto] (mediana 12.3 % de A); IC95 = [A − 1.96σ_A, A + incierto + 1.96σ_A]. Semiancho relativo, mediana por vía:

| σ_b (m) | correlado σ_A = P·σ_b | tramos 40 m σ_A = σ_b·√(P·40) |
|---|---|---|
| 0.5 | 24.4 % | 6.9 % |
| 1.0 | 43.4 % | 8.4 % |
| 2.0 | 79.3 % | 11.1 % |
| 3.0 (OAM, no firmado, n=1) | 100 % (cota inferior truncada en 0) | 13.8 % |
Lectura: el modelo "tramos" supone errores de borde independientes cada 40 m (optimista); el correlado supone un único
sesgo común (pesimista). La realidad está entre ambos y **se decide por la longitud de correlación ℓ del error de borde**,
que hoy no se puede medir sin referencia. El incierto solo aporta ~6 % de semiancho.

## 3. Tabla de métodos
| # | Método | Fórmula | Error esperado | Datos | Auto | Prio |
|---|---|---|---|---|---|---|
| 1a | Banda ε de borde (Perkal 1956; Chrisman 1982) | σ_A = P·σ_b (correlado); σ_A = σ_b√(2ℓP) (ruido con correlación exponencial ℓ) | ver §2 | geometría + σ_b, ℓ | sí | **alta** (hecho) |
| 1b | Cuantización / píxel mixto (PE&RS 46(10):1295, 1980, atrib. Crapper; no verificado) | σ_q = √(P g³/12); sesgo de umbral 0.5 = 0 si borde recto | 0.05 % de A | P, GSD | sí | baja |
| 2 | Estimador estratificado ajustado por error (Olofsson 2013, 2014; Stehman 2014) | Â_j = A_tot Σ_i W_i n_ij/n_i·; SE(p̂_j) = √Σ W_i² (n_ij/n_i·)(1−n_ij/n_i·)/(n_i·−1); n = (Σ W_i S_i / S(Ô))², S_i = √(U_i(1−U_i)) | insesgado, IC real | muestra de referencia aleatoria por estrato | **no** (falta referencia) | alta si llega #117 |
| 3a | Desmezcla lineal en borde (efecto de área parcial; Trujillo-Pino 2013) | f = clip((x−b)·(a−b)/‖a−b‖²) | teórico 0.05–0.1 px en bordes nítidos | RGB, a/b locales | sí | baja (PoC −0.5 pp) |
| 3b | Borde subpíxel por perfil (máx. gradiente + parábola; Devernay 1995; Steger 1998; Zhou 2005) | s* = s_i + ½(g₋−g₊)/(g₋−2g₀+g₊) | ~0.1–0.3 px con contraste; real dominado por bordillo/sombra/autos | gris + eje OSM | sí | media (PoC §4) |
| 3c | Ajuste erf/sigmoide al perfil | I(s) = b + (a−b)·½erfc((s−s₀)/(√2σ_psf)); σ(s₀) ∝ σ_ruido·√σ_psf/Δ (orden de magnitud tipo Cramér-Rao, no derivado aquí; Δ = contraste a−b) | similar a 3b; da σ por transecto (sirve para fusión) | gris + eje | sí | media |
| 3d | Contornos activos / Chan-Vese (Kass 1988; Chan-Vese 2001) | min ∫(I−c₁)² + ∫(I−c₂)² + μ·long | depende de inicialización; no corrige confusión de material | máscara inicial | sí | baja |
| 4a | Fusión de anchos por inverse-variance | Ŵ = Σ W_k/σ_k² / Σ 1/σ_k²; σ_Ŵ² = 1/Σ 1/σ_k² | si σ: img 1.4–3 m, Mapillary ≈0.3W, S2 5–6 m, NOM ±0.4 m/carril → domina la mejor; ganancia √n solo si errores independientes y sin sesgo | anchos por tramo de ≥ 2 fuentes | sí | **alta** |
| 4b | Kalman + suavizador RTS a lo largo del eje (Gelb 1974; Rauch 1965; Zhou-Bischof-Caelli 2005) | W_s = W_{s−1} + q; z_k = W_s + b_k + e_k | quita ruido de tramo, conserva cambios de ancho si q se calibra | serie de anchos por fuente | sí | media |
| 4c | Propagación a m² con tramos correlados | Var(A) = Σ_iΣ_j Δs_iΔs_j Cov(W_i,W_j); exp(−|Δs|/ℓ) ⇒ σ_A ≈ σ_W√(2ℓL) | define el IC correcto | variograma de residuos de ancho | sí | **alta** |
| 5a | Triple colocación (Stoffelen 1998; McColl 2014) | σ_1² = ⟨(x₁−x₂)(x₁−x₃)⟩ (tras calibrar escala) | σ de cada fuente **sin verdad** | 3 fuentes independientes en mismos tramos (img 2010, Mapillary 2023, S2 2025) | sí | **alta** |
| 5b | Sesgo relativo multi-fuente | z_k = W + b_k: solo b_k − b_j identificable; anclar con NOM como prior débil | sesgo relativo; absoluto sigue sin anclar | ídem | sí | media |
| 5c | Sesgo por oclusión (árboles, autos, sombras) | A_corr = A_med + Σ ocluido·p(asfalto | contexto) | reparte incierto; no verificable | máscaras de sombra/ExG | sí | media |
| 6a | Mediana móvil robusta del ancho (Tukey 1977) | W̃_s = med{W_{s−k..s+k}} | quita picos (cruces, autos); sesga en cambios de ancho | anchos por transecto | sí | media |
| 6b | Bootstrap por bloques / conglomerados (Künsch 1989; Efron-Tibshirani 1993) | remuestreo de tramos de longitud ≥ ℓ | IC empírico de A con dependencia | residuos por tramo | sí | media |
| 6c | Regresión de cotas (largo × carriles × NOM) | A ∈ [L·n·2.70, L·n·3.50] | solo prior/cota; **prohibido** como solución | OSM `lanes` | sí | baja |

## 4. PoC con datos reales en la ventana OAM (única con positivos; NO independiente, n = 1)
`subpixel_oam.py` (ref = fracción OAM continua a 1 m, 45 604 m² en corredor válido de 60 079 m²):
- Clásico binario +29.1 %; con desmezcla de borde +28.6 % (solo 961 px con contraste suficiente). **Sin ganancia útil.**
- Descomposición del exceso (13 995 m² FP): 9 853 m² (70 %) a ≤ 2 m del borde de la referencia, 4 142 m² en manchas.
  Pero el clásico marca el **98 % del corredor de 18 m**: su "borde" es el límite del corredor, no el de la calzada; no hay
  borde que refinar. Contracción iterativa por desmezcla (1/3/6 iteraciones): +27.4/+24.8/+22.0 % con IoU 0.748→0.736
  (quita también aciertos): descartada.
`perfil_oam.py` (277 transectos cada 2 m con eje sobre asfalto de referencia; ancho ref mediano 11.0 m):
| método | Σancho vs ref | MAE ancho | sesgo mediano | con mediana móvil 22 m |
|---|---|---|---|---|
| clásico (cruce 0.5) | cruza en 2/277 transectos (llena ±18 m) | – | – | – |
| gradiente máximo | +47.9 % | 8.65 m | +4.63 m | +41.8 %, MAE 7.27 m |
| primer gradiente ≥ ½ máx. (2.º y último intento) | −10.8 % | 5.80 m | −0.97 m | −15.7 %, MAE 5.17 m |
Lectura: el borde por perfil sí **ve** un borde interior (el clásico no), con sesgo mediano ~1 m, pero el MAE por
transecto (~50 % del ancho) es enorme y la regla se eligió sobre la misma ventana (riesgo de sobreajuste, n=1). La mediana
móvil baja el MAE ~11 % pero no el sesgo. No es aún un método; es evidencia de que el cuello de botella es elegir el borde
correcto (bordillo vs banqueta vs sombra), no la precisión subpíxel.

## 5. Recomendación (3 métodos de mayor impacto esperado)
1. **Propagación con correlación (1a + 4c + 6b)**: reportar IC por vía con ℓ explícito; mientras ℓ sea desconocido,
   publicar ambos modelos (tramos / correlado) del CSV. No reduce el error, pero lo acota honestamente. Barato, ya hecho.
2. **Triple colocación + fusión inverse-variance por tramo (5a + 4a/4b)** con anchos 2010 imagen (perfil 3b/3c), Mapillary
   2023 y S2 2025: estima σ de cada fuente sin verdad y las pondera. Requisito: errores independientes y cambio real
   2010→2025 tratado (excluir tramos con cambio, `cambio_sentinel2.csv`). Sesgo absoluto sigue sin anclar (prior NOM).
3. **Estimador estratificado de Olofsson (2)** en cuanto exista referencia independiente (#117): con U_asf ≈ 0.76 (OAM),
   W_asf ≈ 0.75, U_no ≈ 0.9 (supuesto), para semiancho IC95 ±5 % del área se necesitan n ≈ 680 puntos (±10 %: ≈ 170),
   ≥ 50–100 por estrato y conglomerados por calle (efecto de diseño > 1). Ninguna referencia automática disponible
   cumple independencia (OAM = mismo método; huellas OSM = solo negativos; Mapillary = 2023, +21 %).

## Citas
- Olofsson P. et al. 2013, RSE 129:122–131, doi:10.1016/j.rse.2012.10.031; 2014, RSE 148:42–57, doi:10.1016/j.rse.2014.02.015
  (https://eprints.nottingham.ac.uk/44846). Stehman S.V. 2014, IJRS 35:4923–4939, doi:10.1080/01431161.2014.930207
  (https://rdrr.io/pkg/mapaccuracy/man/stehman2014.html). Card D.H. 1982, PE&RS 48(3):431–439. Cochran W.G. 1977, *Sampling Techniques*.
- Perkal J. 1956 (banda ε); Chrisman N. 1982 (error de bordes en mapas). PE&RS 46(10):1295–1301 (1980, píxeles de borde):
  https://asprs.org/wp-content/uploads/pers/1980journal/oct/1980_oct_1295-1301.pdf (host bloqueado aquí; autor no verificado).
- Trujillo-Pino A. et al. 2013, Image Vis. Comput. 31:72–90, doi:10.1016/j.imavis.2012.10.005 (https://accedacris.ulpgc.es/jspui/handle/10553/43474).
  Devernay F. 1995, INRIA RR-2724. Steger C. 1998, IEEE PAMI 20(2):113–125. Kass M. et al. 1988, IJCV 1:321–331.
  Chan T., Vese L. 2001, IEEE TIP 10(2):266–277.
- Zhou J., Bischof W., Caelli T. 2005, CMRT (https://webdocs.cs.ualberta.ca/~wfb/publications/C-2005-CMRT.pdf); 2006, ISPRS J.
  (https://webdocs.cs.ualberta.ca/%7Ewfb/publications/J-2006-ISPRS-Jun.pdf). Gelb A. 1974, *Applied Optimal Estimation*.
  Rauch H., Tung F., Striebel C. 1965, AIAA J. 3(8):1445–1450.
- Stoffelen A. 1998, JGR 103(C4):7755–7766, doi:10.1029/97JC03180; McColl K. et al. 2014, GRL 41:6229–6236, doi:10.1002/2014GL061322.
- Künsch H. 1989, Ann. Stat. 17(3):1217–1241; Efron B., Tibshirani R. 1993, *An Introduction to the Bootstrap*; Tukey J. 1977, *EDA*.
- NOM-004-SEDATU-2023 (DOF 12/04/2024, https://dof.gob.mx; texto no consultado aquí, host paot.mx bloqueado): carriles 2.70–3.00 m
  según `platinus/config.py` (rango de sensibilidad 2.70–3.50 m); SEDATU 2019 *Manual de calles*.
