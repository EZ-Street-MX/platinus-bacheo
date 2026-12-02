# Alternativa: imágenes a nivel calle + geometría (2026-12-02)

## Veredicto
- **Cobertura Mapillary excelente en vías principales** (medida por coordinación: foto 2023+ a ≤25 m cada 50 m: Morelos 100 %,
  Navarrete 97 %, Colosio 96 %, Periférico Sur 95 %, Solidaridad ≥37 %, Quiroga y F. Serna 4 %; ~19k fotos 2023, ~1.9k 2025).
  Las fotos de Morelos son de oct-2023 (09-25/10/2023).
- **Medición de ancho por imagen individual: NO validada.** Errores 36-57 % (mediana) contra el motor, de signo cambiante entre
  vías; lejos de <5 %. Útil como señal complementaria con intervalo, no como medida. La referencia misma (INEGI 2010, 1 m) es débil.
- Licencia: Mapillary CC BY-SA 4.0 (atribución), API gratuita con token de app (solo variable de entorno `MLY`).

## Cómo se hizo (scripts/poc/calle_fetch.py, calle_medir.py, calle_resumen.py)
1. Estaciones cada 50 m sobre cada calzada OSM (`corridor.identificar`, ways con sentido A→B/B→A, sin enlaces); `GET graph.mapillary.com/images`
   bbox ±30 m, `start_captured_at=2023`, campos pose + `camera_parameters`.
2. **Sin bajar píxeles**: `/{id}/detections` entrega la segmentación de Mapillary (`construction--flat--road`, marcas, vehículos) como
   polígonos MVT (base64) normalizados a la imagen; se rasterizan a 1024 px. (El CDN de imágenes `scontent-*.fbcdn.net` está bloqueado;
   SegFormer-B2 Cityscapes sí corre en CPU: 7 s/imagen, 2.9 GB, ver PoC previa en git log, pero no hizo falta.)
3. Píxeles de calzada → plano del suelo (cámara nivelada, **h = 1.5 m supuesto**, focal de `camera_parameters`, rumbo `computed_compass_angle`,
   Z ≤ 30 m) → UTM. Hasta 5 fotos por estación (≤30 m, rumbo ±60°) se **unen** en el marco local (a lo largo/transversal);
   ancho = corrida transversal que contiene el eje, mediana de 8 sub-ventanas de 2.5 m. Banda: p10-p90 × prior de altura 1.35-1.75 m.
4. Calzadas A y B del mismo tramo se suman → `ancho_m` total sin camellón; `camellon_m` = separación de ejes − semianchos.
   Salida: `data/resultados/mapillary/<slug>.geojson` (contrato común; `material:"desconocido"`, fuera de git).
Una sola foto con ajuste de pendiente de bordes (ancho = h·k) falló: en bulevares anchos los bordes salen del cuadro (truncado) y 
solo medía ≈ 6 % de las fotos; por eso la unión multi-foto.

## Resultados (referencia = bordes de imagen del motor `python -m platinus.unificada`, INEGI 2010)
| Vía | Tramos 50 m (por sentido) | Medibles | Con ancho total A+B | Mi total vs ref |
|---|---|---|---|---|
| Morelos Norte (5.4 km) | 109 A→B | A 94, B 81 de 108 | 72 (66 %) | 24.3 m vs 39.5 m: error mediana **−40 %**, |err| 45 %, ±20 %: 12 %, ref dentro de [min,max]: 39 % (n=72) |
| Periférico Sur (1.5 km) | 30 A→B | B 27/31, **A 0/30** | 0 (0 %) | por calzada B vs INEGI: 15.2 vs 14.8 m (mediana +20 %, |err| 36 %, n=25) |
- Periférico vs **OAM 2020 (6.5 cm)**, solo 23 estaciones en su huella (37 % de la vía): calzada B 16.8 m vs 11.3 m (+57 %, n=7).
  Morelos no tiene OAM.
- Anchos por calzada en Morelos: mediana 11.5 m (RIC 10-12.9), físicamente plausible (3 carriles + acotamiento) pero **sin verdad de campo**.
- **Recursos**: Morelos 217 estaciones ≈ 9 min (API-bound, ~2.4 s/estación, 2 llamadas Mapillary por foto), RAM < 0.2 GB, sin GPU.
  Escala: 20 km de vía ≈ 40 min.

## Por qué no coincide y qué sigue
- La referencia 39.5 m (Morelos, A+B) parece incluir camellón/enlaces/acotamientos que la imagen 2010 no separa; el motor no valida sus bordes
  (`fiable` solo 29 de 217 estaciones tienen ambos bordes fiable/interpolado). Con OAM 2020 el signo se invierte: la comparación no es concluyente.
- Fuentes de error propias: h supuesto (±15 % → ±15 % en ancho), cabeceo = 0 (sesgo de distancia), posición GPS ±2-5 m (ensancha la unión
  multi-foto, sesgo +), vehículos/camellón fundidos con calzada, sin distinguir asfalto de concreto, solo 2023 (una campaña).
- Mejoras posibles: estimar h y cabeceo por secuencia con puntos de control (carriles de ancho normado, marcas), usar `sfm_cluster`
  (3D métrico, otro agente), distinguir camellón con `construction--flat--traffic-island`/`curb` (ya disponibles en detecciones).
- Para medir de verdad se necesita una referencia independiente (OAM 2020 en más vías) — sin ella no se puede afirmar error.

## Hosts
Permitidos y usados: `graph.mapillary.com`. Bloqueado: `scontent-ord5-1.xx.fbcdn.net` (miniaturas; permitir `scontent-*.xx.fbcdn.net` si se
quiere segmentar píxeles con modelos propios y distinguir asfalto/concreto), `cas-server.xethub.hf.co` (alternativa `HF_HUB_DISABLE_XET=1`).
Panoramax/KartaView no se re-verificaron (innecesario con Mapillary).

## Cobertura real Mapillary 2023+ (2026-12-02)
51 vías: ≥80 % de estaciones con foto 2023+ a ≤25 m en 10 vías, 50–80 % en 8, < 50 % en 33 (`docs/evaluacion/mapillary_cobertura.csv`).
