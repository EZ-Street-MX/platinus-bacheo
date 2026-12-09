# Auto-mejora segura de modelos (btcintel/autotrain.py)

Fecha: 2026-12-09. Objetivo: que semáforo (`ml/corto.semaforo`) y rangecast (`research/range_bt`) se reentrenen solos sin riesgo.

## Flujo (1 ciclo, ~35 s en el entorno de pruebas, 2 símbolos)
1. Descarga (stdlib, data.binance.vision, sin claves): meses completos faltantes tras el último presente en `data/hist/klines/1m/`
   y días del mes en curso en `data/hist/klines/1m_daily/` (se borran al existir el mensual). Verifica SHA256 (`.CHECKSUM`) y
   zip; escritura atómica `.part` (reanudable); omite si hay < 1,5 GB libres. 404 = aún no publicado.
2. Datos: ventana móvil (36 meses rango, 12 semáforo), tramo contiguo (corta en huecos > 1 día), mismo final para BTC/ETH.
3. Holdout = últimas 4 semanas. Candidato "limpio" entrenado con datos < inicio del holdout - 1 h; se compara con el vigente
   en ese holdout. Si pasa, el modelo final se reajusta con TODO el dato y se guarda. El vigente puede haber visto parte del
   holdout (entrenó hasta su fecha): sesgo a favor del vigente, es decir, criterio conservador (campo `vigente_vio_holdout`).
4. Reemplazo por símbolo (semáforo) y por símbolo+horizonte (rango); lo no aceptado conserva la entrada vigente.
5. Archivo previo a `data/models_hist/<modelo>/AAAAMMDD-HHMMSS.json` (máx 6). Rollback: `python -m btcintel.autotrain --rollback semaforo|rango`
   (sin historial: borra `data/<modelo>.json` y el motor vuelve a `btcintel/validated/`, que nunca se toca).

## Tolerancias (constantes en autotrain.py)
- Semáforo: AUC_cand >= AUC_vig - 0.005; Brier calibrado cand <= vig + 0.005; holdout >= 2000 orígenes.
- Rango: pinball (extremos y cierre) cand <= vig x 1.01; |cobertura-0.80| cand <= vig + 0.02 y <= 0.08 (max y min); >= 300
  orígenes (4 semanas ≈ 670 a paso 1 h, cobertura con error estándar ≈ 0.015); además `usar=true` del walk-forward de range_bt.
- Riesgo conocido: la tolerancia permite deriva lenta a la baja (-0.005 AUC por ciclo); cada ciclo compara contra el vigente
  y hay rollback; revisar `data/automejora.json`.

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
