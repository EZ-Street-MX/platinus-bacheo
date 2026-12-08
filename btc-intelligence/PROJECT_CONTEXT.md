# PROJECT_CONTEXT — BTC Intelligence

## Objetivo
Detectar señales tempranas de subidas/caídas bruscas de BTC con información de microestructura (no solo indicadores
técnicos rezagados) y **demostrar estadísticamente** si aportan valor. Mostrarlo en una app web privada fácil de entender.

## Condiciones del usuario (no negociables)
- Fuentes gratuitas, oficiales y confiables; **ninguna clave con permisos de trading o retiro** (hoy no se usa ninguna clave).
- No inventar probabilidades: solo con backtest + calibración fuera de muestra.
- Distinguir *detectar un movimiento que ya empezó* de *anticipar uno que no ha empezado*.
- No inventar histórico: lo que no existe gratis (libro de órdenes completo) se graba desde que el sistema corre.
- Sin IA generativa en el procesamiento continuo; solo matemáticas/algoritmos.
- Pedir autorización antes de: servicios de pago, publicar información privada, exponer el servidor a internet, acciones financieras.
- Colaboración con ChatGPT **solo mediante estos archivos** (sin comunicación directa).

## Ubicación
Subcarpeta `btc-intelligence/` del repositorio `EZ-Street-MX/platinus-bacheo`, rama `claude/btc-intelligence-analysis-mvtx42`.
Es un proyecto independiente del de PLATINUS (medición de asfalto); conviene moverlo a su propio repositorio (ver TODO).

## Restricción del entorno de desarrollo
El contenedor de desarrollo de Claude **no tiene acceso de red a Binance** (proxy 403; no se pudo ampliar la lista
de hosts). Por eso todo lo probado aquí usa el simulador SINTÉTICO o pruebas unitarias. La conexión real debe
verificarse en la computadora del usuario (México: Binance accesible).
