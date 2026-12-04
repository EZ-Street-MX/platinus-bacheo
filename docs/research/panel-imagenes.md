# Panel de 10 agentes (2026-12-03): cómo conseguir imagen reciente ≤1 m de Hermosillo

Ángulos: P1 programas educativos comerciales · P2 gobierno MX · P3 archivos liberados (SPOT/OrbView) · P4 aérea abierta/comunidad
· P5 nivel calle · P6 superresolución S2 · P7 catálogos STAC · P8 productos derivados · P9 agencias espaciales · P10 auditor.
Verificación con peticiones reales cuando el host estaba permitido; lo no verificable se marca así en cada propuesta.

## Resultado (10/10 coinciden)
No existe hoy imagen ≤1 m, 2018+, gratuita, automatizable y con licencia compatible sobre Hermosillo.
- P1: Planet E&R Basic = 3 m y exige universidad (preparatoria no elegible); SkySat solo campus. EOSDA sin verificar.
- P2: INEGI WMS/WMTS solo ortofoto 6–10 m/px; GeoEye 2013 y WorldView-2 2017 solo miniatura (~15 m), original por solicitud
  (prohibido, condición 1). Vuelo Catastro Hermosillo 2022 (PEMC SEDATU, 110 km²) no publicado.
- P3: SPOT World Heritage 10–20 m; SPOT 6/7 abierto solo Francia; OrbView-3 1 m es 2003–07 (anterior a 2010).
- P4: ELI, Zenodo, figshare, Maxar Open: 0; OAM 0.3 km² (2020, ya usado como referencia).
- P5: Panoramax/KartaView/Mapilio 0 fotos; Hivemapper de pago; Mapillary es la única con cobertura (requiere token MLY del usuario).
- P6: superresolución S2→2.5 m: bordes inventados, error estimado >15 % → solo detección de cambio (ya hecho).
- P7: Earth Search (9 col.) y Planetary Computer (138 col.) con el bbox: nada <10 m.
- P8: Road Detections sin ancho; Overture width 0.08 %; mapas 10 m inútiles. Útil: huellas Overture como tope (en prueba).
- P9: CCM ópticas no cubren lon −111; TPM exige propuesta (México no elegible); ALOS gratis 10 m ≤2011.
- P10: criterios (≤1 m, RMSE ≤1 m, 2018+, ≥95 % de 386 km, licencia con derivados) y protocolo (motor congelado, ≥20 GCP,
  OAM n explícito, Colosio solo plausibilidad, rango, nunca "<5 %").

## Decisión
1. Base sigue INEGI 2010 1 m con incertidumbre explícita (rango v8–v5).
2. Ejecutar: prueba prefijada de huellas Overture como límite post-2019 (docs/research/overture-limite.md).
3. Paso opcional del usuario: token Mapillary propio (variable MLY) → validación por tramo, no m².
4. Re-sondeo trimestral: OAM bbox, Panoramax, Zenodo (scripts existentes); si aparece imagen, aplicar el protocolo P10.
5. Descartado: solicitudes a INEGI/municipio (condición 1), Planet/ESA (elegibilidad), superresolución como medición.
