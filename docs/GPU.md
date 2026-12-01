# Aceleración GPU de la inferencia ONNX (investigación)

Fecha de la investigación: 2026-12-01. Solo investigación; no se ejecutó nada en el host ni se modificó código.
Hardware: Radeon RX 6800M + iGPU AMD, Windows 11 Home, sin NVIDIA, Docker Desktop (WSL2), sin Python real en el host.

## Resumen y recomendación
1. **Primero CPU optimizada** (hilos, teselas en paralelo, opcional int8). El modelo medido es pequeño
   (ResNet18, 512x512, **121 ms/tesela con 1 hilo**, `docs/MODELO.md:117`); la GPU solo aporta si hay muchas teselas.
2. **GPU en Windows nativo con `onnxruntime-directml`** (funciona en cualquier GPU DirectX 12) como mejora opcional,
   con `CPUExecutionProvider` de respaldo. Es la vía de menor riesgo con esta GPU.
3. **No usar ROCm** (WSL2/Docker): la RX 6800M es un SKU móvil y no figura como soportada (ver C).
4. A futuro: `onnxruntime-windowsml` (DirectML está en "sustained engineering"). No verificado en la práctica.

## Datos de partida
- `platinus/segmentador_onnx.py:44-47`: sesión con `intra_op_num_threads=1`, `inter_op_num_threads=1`, solo
  `CPUExecutionProvider`. Entrada `(1,3,H,W)` float32, H,W dinámicos; salida logits `(1,K,H,W)`; softmax en NumPy
  (`:66-68`), a cargo de la CPU incluso con GPU.
- Una entrada 512x512x3 float32 = 3 MiB; logits de 9 clases = 9 MiB. Cabe en cualquier VRAM.
- VRAM: WMI reporta ~4 GB; probablemente `Win32_VideoController.AdapterRAM` es de 32 bits y satura (hipótesis
  conocida, no verificada con fuente oficial aquí). Las fichas públicas dan **12 GB GDDR6, 192 bit, 384 GB/s,
  Navi 22 RDNA2, 40 CU** ([TechPowerUp](https://techpowerup.com/gpu-specs/radeon-rx-6800m.c3786), 2026-12-01).
  Confirmar en el equipo: `dxdiag` o Administrador de tareas > GPU > "Memoria de GPU dedicada".

## Opciones evaluadas

### A. onnxruntime-directml (Windows nativo) - RECOMENDADA como opción GPU
- Requiere dispositivo DirectX 12; DirectML desde Windows 10 1903
  ([docs ORT](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html), 2026-12-01).
  Microsoft: "supported by all DirectX 12-compatible hardware"
  ([Microsoft Learn](https://learn.microsoft.com/windows/ai/directml), página actualizada 2026-01-09). La RX 6800M es DX12.
- Limitaciones documentadas por ORT: sin memory pattern ni ejecución paralela; crear la sesión con
  `enable_mem_pattern=False` y `ExecutionMode.ORT_SEQUENTIAL`.
- Estado: "DirectML is in sustained engineering": sigue soportado, el desarrollo nuevo pasó a Windows ML (misma
  fuente Learn). No está deprecado.
- Versión actual en PyPI: no confirmada (resultados contradictorios, se vio 1.24.x). Fijar versión al probar.
- Con dos GPU AMD: `providers=[("DmlExecutionProvider", {"device_id": N}), "CPUExecutionProvider"]`. El orden de
  `device_id` no se pudo verificar; probar 0 y 1 y mirar en el Administrador de tareas cuál trabaja (riesgo: usar la iGPU).
- Riesgos: operadores no soportados caen a CPU; primera inferencia lenta (compilación); con formas dinámicas rinde
  mejor con **tamaño fijo** (teselas 512x512 con relleno); los logits pueden diferir levemente de CPU: validar IoU y m².

### B. onnxruntime-windowsml (futuro de la vía Windows)
- Para Python, Microsoft apunta al wheel `onnxruntime-windowsml`, que elige el EP según el hardware
  ([Learn: Windows ML](https://learn.microsoft.com/windows/ai/new-windows-ml/overview), vía búsqueda 2026-12-01; no leí
  la página completa). Requisitos y madurez para AMD discreta móvil: **no verificados**. Revisar en P-OPT mensual.

### C. ROCm en WSL2 / Docker - DESCARTADA
- Según la búsqueda sobre la documentación de AMD, ROCm no tiene soporte oficial en SKUs móviles; las matrices WSL
  listan Radeon discretas recientes (RX 7000/9000, PRO) y no encontré la RX 6800M ni gfx1031 en WSL
  ([matriz WSL](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/wsl/wsl_compatibility.html),
  [guía WSL](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/wsl/howto_wsl.html), 2026-12-01).
  gfx1031 de escritorio figura en Windows con runtime pero sin HIP SDK; no equivale a la 6800M.
- Overrides de comunidad (`HSA_OVERRIDE_GFX_VERSION`) no están soportados ni verificados.

### D. Docker Desktop y GPU AMD
- La documentación de Docker Desktop describe GPU solo para NVIDIA con WSL2
  ([docs Docker](https://docs.docker.com/desktop/features/gpu/), 2026-12-01). No hallé soporte oficial para exponer
  GPU AMD. Hay montajes manuales de `/dev/dxg` + `librocdxg` (ROCDXG de AMD), pero dependen de ROCm (opción C).
  Un contenedor Linux no puede usar DirectML. Conclusión: Docker = solo CPU; la GPU exige correr en Windows nativo.

### E. PyTorch-DirectML
- `torch-directml`: backend experimental; su mantenimiento no se verificó (DirectML está en sustained engineering).
  Innecesario porque el modelo ya se exporta a ONNX. Descartado.

### F. OpenVINO / CPU
- OpenVINO está orientado a Intel; beneficio en CPU AMD frente a ORT CPU no verificado; no cubre la GPU AMD
  discreta. Descartado salvo que se mida. Equivalente práctico: ORT CPU bien configurado (abajo).

## Alternativas CPU (probar primero; sin dependencias nuevas)
1. **Hilos**: hoy 1. Probar (a) `intra_op_num_threads` = núcleos físicos con una tesela a la vez, y (b) 1 hilo por
   sesión con N teselas en paralelo (`ThreadPoolExecutor`; ORT libera el GIL), mejor rendimiento total en lotes.
2. **Tiling**: teselas fijas (512) con solape pequeño; no inferir fuera del corredor/buffer de la vialidad (la mayor
   ganancia) ni sobre nodata.
3. **int8** (`onnxruntime.quantization.quantize_dynamic/static`): en CNN suele acelerar en CPU, pero la ganancia y la
   pérdida de precisión no están garantizadas; recalibrar y reevaluar IoU y m² con `scripts.evaluar_segmentador`.
4. **Postproceso**: el softmax float32 sobre (K,H,W) en NumPy cuesta; usar argmax sobre logits si no se necesitan
   probabilidades, o exportar softmax dentro del ONNX.

## Pasos de instalación (si se decide probar GPU)
No hay Python real en el host: instalar uno (python.org 3.11+ o `winget install Python.Python.3.11`) y desactivar el
alias de la Store. Actualizar el controlador Adrenalin. Luego:
```
py -3.11 -m venv .venv-gpu
.venv-gpu\Scripts\activate
pip install onnxruntime-directml==<version fijada>   # no instalar junto a onnxruntime
python -c "import onnxruntime as o; print(o.get_available_providers())"   # debe incluir DmlExecutionProvider
```
Cambio de código futuro (no hecho aquí): variable `PLATINUS_ORT_PROVIDER=cpu|dml`; para `dml`,
`enable_mem_pattern=False`, `ORT_SEQUENTIAL` y respaldo a CPU.

## Benchmark sugerido (no ejecutado)
Mismo `models/oem-resnet18.onnx` y las mismas 20-100 teselas 512x512; descartar 3 calentamientos; reportar mediana y
p95 incluyendo preprocesado y softmax, como en `docs/MODELO.md`.
| Configuración | Medir |
|---|---|
| CPU 1 hilo (referencia publicada: 121,0 ms mediana / 138,6 ms p95 en EPYC; repetir en el equipo) | ms/tesela |
| CPU N hilos intra-op | ms/tesela |
| CPU 1 hilo x N teselas en paralelo | teselas/s |
| CPU int8 | ms/tesela + IoU y m² vs fp32 |
| DML GPU dedicada (`device_id` correcto), lote 1 y 4-8 | ms/tesela, teselas/s, primera inferencia |
| DML iGPU | idem (referencia) |
Verificar paridad: diferencia máxima de logits y de m² de asfalto entre CPU y DML. Adoptar GPU solo si supera
claramente a la CPU en paralelo y la diferencia de m² es insignificante.

## No verificado
- VRAM real del equipo y qué `device_id` de DirectML corresponde a cada GPU.
- Rendimiento real de DML frente a CPU con este modelo; versión actual de onnxruntime-directml.
- Estado de `onnxruntime-windowsml` con RDNA2 móvil y de `torch-directml`.
- Cualquier workaround ROCm para gfx1031 móvil.

## Medición real en este equipo (2026-12-01, claude)
Python 3.12.10 (winget, usuario) + venv `%USERPROFILE%\platinus-dml` con `onnxruntime-directml` 1.24.4. Red conv **sintética** (5 capas, 512×512×3→7; **no es el modelo de PLATINUS**: no hay pesos ONNX en el repo), mediana de 8 corridas, CPU de 16 hilos lógicos:

| Proveedor | ms / tesela 512 px |
|---|---|
| CPU 1 hilo | 404 |
| CPU 8 hilos | 176 |
| DirectML (selección por defecto) | 12 |

- Diferencia máxima de salida DirectML vs CPU: 8e-8 (equivalente numéricamente).
- `device_id=0` es la gráfica integrada (74 ms); `device_id=1` es la RX 6800M (11 ms). El proveedor por defecto eligió la RX 6800M; si cambia el orden de adaptadores, fijar `device_id`.
- Falta repetir con el modelo ONNX real y medir la precisión de segmentación (la GPU no la cambia, pero hay que confirmarlo).

### Prueba de la API en Windows nativo con DirectML (2026-12-01, claude)
Servidor real (`uvicorn`, Python 3.12 + onnxruntime-directml) con modelo **sintético de pesos aleatorios** (cableado, no mide asfalto: devuelve 0 m²), ortofoto sintética 2400×400 px y vialidad sintética (Overpass sustituido por datos de prueba; arnés fuera del repo). `POST /api/medir`, tiempo total de la petición (3.ª repetición, ya en caliente):

| Configuración | s |
|---|---|
| CPU (`PLATINUS_ONNX_PROVIDERS=cpu`) | 0.82 |
| DirectML, `PLATINUS_DML_DEVICE=1` (RX 6800M) | 0.33 |
| DirectML, `PLATINUS_DML_DEVICE=0` (integrada) | 0.39 |

- Nueva variable `PLATINUS_DML_DEVICE=<n>` fija el adaptador (se ignora sin DirectML; valor no numérico → error).
- El tiempo de petición incluye recorte, vectorizado y demás; la mejora de la inferencia sola es mayor (ver tabla anterior). No se registró qué proveedor eligió el servidor, solo se infiere de los tiempos.
- Uso: ejecutar la API con ese Python (no Docker): `PLATINUS_SEGMENTADOR=onnx PLATINUS_MODELO_ONNX=... PLATINUS_ONNX_PROVIDERS=dml PLATINUS_DML_DEVICE=1`.
