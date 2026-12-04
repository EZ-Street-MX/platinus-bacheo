# Borde subpíxel a 1 m: ajuste de escalón con PSF sobre perfiles promediados (2026-12-04)
Código: `scripts/poc/borde_subpixel.py` (no toca el motor). Datos: ortofotos INEGI 2010 1 m, ejes OSM de Periférico Sur, Bulevar Kino
y Bulevar Solidaridad (v8). Sin referencia externa salvo UNA comparación OAM al final. Es consistencia interna, no verdad.
## Técnicas (teoría; elegida = 2+4)
- **Zernike / momentos** (Ghosal-Mehrotra 1993; Trujillo-Pino 2013): ~0.05-0.1 px en bordes nítidos y aislados; piden ventana 5-7 px
  y borde recto: a 1 m el ancho de la calzada son ~6-12 px y el borde es un bordillo, una sombra o un auto. No probado: sin ventaja esperada sobre 2.
- **Escalón + PSF gaussiana** (LSQ de I = a + (b−a)·Φ((r−e)/s)): da e con σ analítico y s (desenfoque) como control de calidad. **Implementado.**
- **Snakes/Chan-Vese con paralelismo**: dependen de inicialización y no corrigen la confusión de material. No probado.
- **Promedio a lo largo del eje** (N = 10 estaciones de 4 m): SNR ~ √N. **Implementado.**
## Resultado (396 tramos-lado de 40 m, 3 vías; PSF s = 0.92 / 1.20 / 0.98 m, mediana 0.98 m)
| medida | valor |
|---|---|
| σ_b por tramo, bootstrap por bloques | 0.17 m (analítico 0.12) |
| σ_b por mitades par/impar, robusto (MAD) | ajuste 0.16 m · motor 0.19 m |
| σ_b una estación sola (ajuste, s fija) | 0.54 m → ganancia ×3.2 al promediar (√N = 2.6) |
| motor − ajuste, sesgo mediano / MAD | −0.01 m / 0.37 m |
| simetría de lados (s_L − s_R, 41 pares) | mediana −0.19 m, MAD 0.31 m (la PSF es la misma: no se separa de su ruido) |
Lectura: el borde del motor (mediana por tramo) ya coincide con el centro del escalón ajustado (sesgo ≈ 0): el ajuste NO corrige un
desplazamiento. Bootstrap y mitades coinciden (0.16-0.17 m), así que el σ_b de ruido es ~0.17 m (optimista: estaciones vecinas correlacionadas).
El motor real cuantiza a 0.5 m (σ_q ≈ 0.14 m); el ajuste la elimina, pero eso es del orden del propio ruido.
## Mejora esperada de σ_A
σ_A = σ_b·√(2ℓP). Solidaridad: A = 723 839 m², P = 0.20·A, ℓ = 40 m → σ_A = 0.17·3403 = 580 m² = **0.08 % de A** (motor 0.19 m: 0.09 %).
Peor caso (ruido tomado como sesgo común): P·σ_b = 3.4 % (motor 3.8 %). La mejora es ~10-15 % de un término que ya es despreciable.
El error dominante es **sistemático** (qué borde: bordillo, banqueta o sombra; 1 m ≈ 20 % del área) y el subpíxel no lo toca.
## Validación OAM 2020 (una sola vez, sin ajustar; Periférico Sur, n = 13 tramos-lado, `calzada_segura`)
ajuste − ref: mediana −1.98 m, MAE 2.03 m · motor − ref: mediana −1.78 m, MAE 1.98 m. Ambos ~2 m del borde de la referencia (otra fecha, 2010 vs 2020,
ref «segura» no independiente de forma estricta, n = 1): el subpíxel no mejora el MAE (2.03 vs 1.98). Confirma que el cuello es el borde elegido.
## Riesgo y recomendación
Riesgo: dar falsa precisión (σ analítico 0.1 m) ocultando un sesgo de ~2 m; contraste < 0.08 descarta ~30 % de tramos; s por lado ruidosa (MAD 0.3 m).
**No integrar al motor** para reducir error; sirve solo como control de calidad (s, contraste) y para σ_b por tramo en el IC. Esfuerzo mejor invertido: elegir bien el borde (#158 CompraNet).
