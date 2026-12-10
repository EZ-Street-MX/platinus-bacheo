# Auto-mejora segura de modelos (btcintel/autotrain.py)

Fecha: 2026-12-09. Objetivo: que semáforo (`ml/corto.semaforo`) y rangecast (`research/range_bt`) se reentrenen solos sin riesgo.

## Flujo (1 ciclo, ~35 s en el entorno de pruebas, 2 símbolos)
1. Descarga (stdlib, data.binance.vision, sin claves): meses completos faltantes tras el último presente en `data/hist/klines/1m/`
   y días del mes en curso en `data/hist/klines/1m_daily/` (se borran al existir el mensual). Verifica SHA256 (`.CHECKSUM`) y
   zip; escritura atómica `.part` (reanudable); omite si hay < 1,5 GB libres. 404 = aún no publicado.
2. Datos: ventana móvil (36 meses rango, 12 semáforo), tramo contiguo (corta en huecos > 1 día), mismo final para BTC/ETH.
3. Holdout = últimas 4 semanas. Candidato entrenado con datos < inicio del holdout - 1 h. **Se instala exactamente el candidato evaluado**
   (ya no el "reajuste final" con holdout, que nunca se evaluó); coste: el modelo instalado tiene ~28 d menos de datos, pero así el vigente
   de la semana siguiente NO ha visto el nuevo holdout (su corte es anterior). Si el vigente sí lo vio (primer ciclo, modelo validado/antiguo,
   `vigente_vio_holdout`), se re-ajusta con su propia configuración y el mismo corte (`vigente_reajustado`); como `rc.fit` y `corto.semaforo`
   no tienen más hiperparámetros, en ese caso la comparación vigente-vs-candidato es neutra y decide el ancla.
4. Reemplazo por símbolo (semáforo) y por símbolo+horizonte (rango); lo no aceptado conserva la entrada vigente.
5. Archivo previo a `data/models_hist/<modelo>/AAAAMMDD-HHMMSS.json` (máx 6). Rollback: `python -m btcintel.autotrain --rollback semaforo|rango`
   (sin historial: borra `data/<modelo>.json` y el motor vuelve a `btcintel/validated/`, que nunca se toca).

## Gate de reemplazo (constantes en autotrain.py; auditoría 2026-12-09, hallazgos 5 y 6)
Problema medido: el holdout de 28 d tiene ~27 muestras independientes a 24 h; COB_MAX 0.08 < error binomial (SE ~0.077); IC95 del AUC del
semáforo +-0.022 contra TOL_AUC 0.005; TOL_PIN 1 %/semana permitía trinquete a la baja (~-40 %/año compuesto) y el rollback era solo manual.
- **IC por bootstrap de bloques (día)**, B=300: semáforo dAUC y dBrier (cand-vig); rango dPinball (extremos y cierre) y cobertura del candidato.
- Reemplaza solo si el candidato **no es peor con significancia**: semáforo IC95 de dAUC no queda < 0 y de dBrier no queda > 0; rango IC95 de
  dPinball no queda > 0, y la cobertura contiene 0.80 en su IC95 (o no está más lejos de 0.80 que el vigente). Rango exige >= 14 días
  distintos (si no, no hay evidencia y se conserva). Sin IC (datos insuficientes) se usan las tolerancias puntuales antiguas.
- **Ancla** contra `btcintel/validated/`: en la ventana ciega del validado (desde max(holdout, lo último que vio), >= 7 d) el candidato debe
  cumplir AUC >= validado - 0.01, Brier <= validado + 0.01; rango pinball <= validado x1.03 y |cob-0.8| <= validado + 0.05. Tolerancia
  TOTAL (no por semana): ningún encadenamiento de pasos pequeños puede alejarse más del ancla.
- **Rollback automático** (`vigilar_en_vivo`, al inicio de cada ciclo): el modelo instalado se marca `autotrain.vigilar`; tras >= 7 d de datos
  posteriores a la instalación se compara con el anterior archivado (mismas muestras, IC por día); si hay más celdas significativamente peores que
  mejores (y >= min(2, n)) se restaura el anterior, se marca `vigilar=false` (sin bucle de rollbacks) y se registra en `automejora.json`
  (`vigilancia`, log). Tras 21 d sin empeorar significativamente se deja de vigilar. Rollback manual sigue disponible.
- Límite honesto: con ~27 muestras independientes a 24 h el IC es ancho; el gate ya no finge precisión, descarta solo empeoramientos
  claros y deja el resto a ancla + vigilancia en vivo. No se afirma mejora por reemplazo.

## Operación
- Hilo asyncio en el servidor lanza un subproceso `python -m btcintel.autotrain --ciclo` con baja prioridad (nice 10 /
  BELOW_NORMAL en Windows, 2 hilos BLAS). Cada semana; al arrancar si nunca corrió, o si el modelo tiene > 35 días.
  Fallo/sin red: registra en el log del estado y reintenta en 6 h. `BTCI_AUTOTRAIN=0` lo apaga; en modo sim está apagado.
- El motor prioriza `data/` sobre `validated/` (semaforo.py:cargar y engine.__init__); tras reemplazar se llama
  `engine.recargar_modelos()`. El feedback conformal (feedback.py) sigue ajustando en vivo encima.
- API: `snapshot["automejora"]`, `GET /api/automejora`, `POST /api/automejora/ahora` (solo localhost). Estado en `data/automejora.json`.

## Primera corrida real (2026-12-09, datos hasta 2026-12-08, holdout desde 2026-11-10)
- Semáforo BTC: AUC 0.8564 (vig 0.8569), Brier 0.1216 (vig 0.1206); ETH AUC 0.8556 (0.8562), Brier 0.0919 (0.0916): aceptado (dentro de tolerancia).
- Rango: 9 de 12 horizontes aceptados; rechazados BTC 24h, ETH 15m, ETH 24h (pinball/cobertura peor que el vigente). BTC 1h: pinball 0.002580 (vig 0.002575), cobertura 0.766/0.778.
- Lectura: el reentrenamiento con 9 días más de datos es prácticamente equivalente al vigente (diferencias < 1 %): la ganancia esperada
  es de mantenimiento (no quedarse obsoleto), no de precisión. No se afirma mejora; el holdout es de ~4 semanas y un solo régimen.
