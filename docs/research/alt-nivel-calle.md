# Alternativa: imágenes a nivel calle + geometría (2026-12-02)

## Veredicto
- **Cobertura Mapillary excelente en vías principales** (medida por coordinación: foto 2023+ a ≤25 m cada 50 m: Morelos 100 %,
  Navarrete 97 %, Colosio 96 %, Periférico Sur 95 %, Solidaridad ≥37 %, Quiroga y F. Serna 4 %; ~19k fotos 2023, ~1.9k 2025).
  Las fotos de Morelos son de oct-2023 (09-25/10/2023).
- **Ancho por imagen: NO validado.** v2 (altura y cabeceo estimados) da error mediano por calzada +21 % vs INEGI 2010 (n=12) y +31 % vs
  OAM 2020 (n=7), 0-8 % dentro de ±10 %. Sin referencia válida en Morelos (n=0). Señal complementaria con intervalo, no medida.
- Licencia: Mapillary CC BY-SA 4.0 (atribución), API gratuita con token de app (solo variable de entorno `MLY`).

## Método v2 (scripts/poc/calle_fetch.py, calle_medir.py, calle_resumen.py)
1. Estaciones cada 50 m por calzada OSM; Mapillary `images` (bbox ±30 m, 2023+, `computed_rotation`, `camera_parameters`).
2. **Detecciones de Mapillary** (`/{id}/detections`, MVT base64 → polígonos): calzada, marcas, vehículos, isleta/bordillo; sin bajar píxeles
   salvo miniaturas 512 px para luminancia. SegFormer propio (7 s/img CPU) no aporta más que estas detecciones; se reserva para asfalto/concreto.
3. **Cabeceo** = elevación del eje óptico de `computed_rotation` (azimut coincide con `computed_compass_angle` al 0.0°): mediana −6° (P5 −17°, P95 0°).
   **Altura por secuencia** = mediana de h = 1.8 m·(y_base − y_horizonte)/ancho_px de autos vistos de frente/atrás (aspecto 0.9-1.9).
   Morelos 557 autos: h global 0.97 m (secuencias con ≥5 autos: P10-P50-P90 1.08-1.21-1.75 m, 5/11); Periférico 41 autos, 1.41 m. Fuera de
   1.0-2.2 m → se usa la global. Posible sesgo bajo (bbox > 1.8 m). Sin verdad de campo de h.
4. Suelo → UTM con cabeceo; hasta 5 fotos (≤30 m, ≤2 por secuencia) se unen en el marco local; ancho = corrida transversal que contiene el eje (±3 m),
   mediana de 8 sub-ventanas; p10-p90 como banda. Camellón: geométrico (separación de ejes − ancho total/2) y detección de isleta/bordillo contiguo
   (visible mediana 0.2 m: casi nunca se ve de frente; solo cota inferior).
5. Contrato `data/resultados/mapillary/<slug>.geojson` (fuera de git): `ancho_m` total A+B, `ancho_sentido_a/b_m`, `camellon_m`, `completo`,
   `luminancia_calzada`, `material:"desconocido"`. Solo una calzada → `ancho_m:null`, `completo:false`.

## Resultados
| Vía | Medidos A / B | Tramos con total A+B | Tiempo / RAM |
|---|---|---|---|
| Morelos Norte (5.4 km) | 94/109, 80/108 | 71 de 109 (65 %); total mediana 20.1 m, camellón mediana 15.2 m | 103 s (517 fotos), 1.5 GB |
| Periférico Sur (1.5 km) | **0/30**, 27/31 | 0 | 18 s (74 fotos), 0.4 GB |
- **Periférico calzada A (0/30) no es un fallo del método**: ninguna foto 2023 a ≤10 m de esa calzada (0/30; B: 21/31); las fotos están en B,
  ~16 m al otro lado del camellón. Cobertura por calzada ≤10 m: Morelos A 95/109, B 82/108. El «95 %» previo contaba cualquier foto ≤25 m del eje.
- **Error por calzada** (mío vs referencia; calzada única 5-18 m; bordes del motor fiable+interpolado):
  Periférico vs INEGI 2010 n=12: 14.2 vs 12.1 m, mediana +21 %, |err| 32 %, ±10 %: 8 %, ±20 %: 25 % (v1 sin cabeceo/h: +37 %, 17 %, 25 %).
  Periférico vs OAM 2020 n=7: 14.0 vs 11.3 m, +31 %, ±10 %: 0 %. Morelos vs INEGI: **n=0** (bordes del motor `incierto` o 22-28 m = ambas calzadas).
  Ninguna ≥ 5 % de precisión; n pequeño; la referencia 2010 puede tener obras posteriores (no se filtró «sin obra»: sin OAM en Morelos).
- **Asfalto vs concreto**: luminancia V de calzada Morelos P10/50/90 = 50/88/130, Periférico 94/117/135 (todo oscuro, sin bimodalidad): consistente con
  asfalto, pero sombras/sol no calibrados y sin etiquetas → `material` sigue `desconocido`. Mapillary Vistas no separa pavimentos.

## Limitaciones y siguiente
- Referencia insuficiente: se necesita OAM 2020 (u otra referencia independiente) en más vías o extraer bordes reales de OAM; el motor 2010 aporta pocas calzadas fiables.
- Fuentes de error restantes: h por secuencia (±15 %), alabeo ignorado, GPS ±2-5 m ensancha la unión (sesgo +), vehículos/camellón fundidos,
  una sola campaña (oct-2023), suelo plano.
- Siguiente: `sfm_cluster` (escala métrica 3D, otro agente), calibrar h con puntos de control OSM, SegFormer sobre miniaturas ya permitidas para
  asfalto/concreto y bordillo fino.

## Hosts
Usados: `graph.mapillary.com`, `scontent-ord5-*.xx.fbcdn.net` (miniaturas, ahora permitido). Pendiente: `cas-server.xethub.hf.co` (alternativa `HF_HUB_DISABLE_XET=1`).

## Cobertura real Mapillary 2023+ (2026-12-02)
51 vías: ≥80 % de estaciones con foto 2023+ a ≤25 m en 10 vías, 50–80 % en 8, < 50 % en 33 (`docs/evaluacion/mapillary_cobertura.csv`); cobertura por calzada menor (Periférico A: 0).
