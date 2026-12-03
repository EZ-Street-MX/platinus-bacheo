# Modelos fundacionales para segmentar carpeta asfáltica a 1 m (INEGI 2010): SAM2, DINOv2, SegFormer

Banco: los 6 recortes 400x400 m de `data/bench_vision/` (mismo prior eje OSM ±4 m, corredor ±18 m y métricas de
`vision_banco`, 2026-12-02). CPU 2 hilos, sin GPU. Sin verdad de campo: las cifras son de COHERENCIA, no de
exactitud. Código: `platinus/vision_fundacional.py` (apagado: `PLATINUS_VISION_FUNDACIONAL=1`), tests sintéticos
sin pesos en `tests/test_vision_fundacional.py`. Pesos en `models/hf` (fuera de git).

## Modelos probados
| Modelo (licencia) | Uso | Resultado |
|---|---|---|
| SAM2.1-tiny (Apache-2.0), prompts desde el prior | + 3 puntos sobre el eje, 2 negativos a 6 m | ver abajo; **sin ajuste lateral del eje falla** |
| DINOv2-small (Apache-2.0) + regresión logística auto-supervisada | positivos = eje ajustado, negativos = anillo a 12-20 m | sobreestima (parche ~5 m, incluye acotamiento) sin refinar color |
| SegFormer-B2 LoveDA (clase Road) | aéreo preentrenado, x3 | no ve las vías a 1 m/2010: 0 px en 4 de 6 recortes, 5273 en Periférico |
| SegFormer-B0 ADE20K (clase road) | genérico | 0 px en los 6 recortes (dominio incorrecto) |
No se probaron MobileSAM/EfficientSAM (no hay pesos en HF accesibles sin paquete propio; SAM2-tiny ya es el más ligero).

## Hallazgo principal: el desfase eje OSM <-> ortofoto rompe cualquier prompt
En Solidaridad el eje OSM cae 7-9 m al lado del pavimento (sobre el acotamiento claro). SAM con prompts sobre el eje
segmenta el acotamiento (máscara = todo el corredor, igual que el clásico: 20.5k px). `coreg_eje.alinear_prior` del motor
no lo corrige aquí (primeros 3 tramos de cada recorte: `movido=False`, "sin pavimento candidato"). Se añadió un ajuste
lateral por tramo (franja de 5 m más oscura en ±14 m; contraste con flancos >= 6 niveles, si no, el tramo es INCIERTO).
Con él SAM pasa de 20.5k px a 3.6k px en Solidaridad (≈ 7 m x 590 m, coherente con la franja oscura visible a ojo).

## Resultados (px de 1 m dentro del corredor; "no-asf." = criterio de color de vision_banco; inc. = % del corredor)
| Calle | clásico | SAM2 prompts | DINOv2+LR | consenso (ambos) | SegFormer LoveDA |
|---|---|---|---|---|---|
| Solidaridad | 20649 / 1.0 % / 0 % | 3553 / 0.3 / 11.1 | 5156 / 0.3 / 17.4 | 3508 / 0.1 / 30.9 | 0 |
| Periférico Sur | 12547 / 2.8 / 0 | 10134 / 2.8 / 19.7 | 11787 / 1.7 / 10.1 | 9624 / 0.8 / 31.8 | 5273 / 5.3 / 11.6 |
| Quiroga (vía ausente en 2010) | 23658 / 42.2 / 0 | **0** / - / 73.4 | **0** / - / 100 | 0 / - / 100 | 0 |
| Fco. Serna (vía ausente) | 3525 / 79.0 / 0 | 111 / 45.9 / 74.5 | **0** / - / 100 | 0 / - / 100 | 0 |
| Benito Juárez | 13202 / 1.2 / 0 | 1434 / 6.0 / 56.8 | 10713 / 1.6 / 3.4 | 1298 / 4.5 / 79.2 | 97 |
| L. P. Gaxiola | 13744 / 2.6 / 0 | 1475 / 11.2 / 67.4 | 10803 / 3.0 / 5.3 | 1212 / 5.1 / 83.5 | 0 |
Acuerdo (IoU asfalto en corredor): SAM~DINO 0.67 Solidaridad, 0.78 Periférico; SAM ⊂ DINO en 82-99 % de sus px (en
las 4 vías visibles). Tiempo por recorte de 0.16 km² (2 hilos, CPU compartida): clásico 0.14 s; SAM 8-12 s (~60 s/km²);
DINO 13-30 s (~80-190 s/km²); SegFormer-B2 17-23 s. Consenso = suma de SAM y DINO.

## Lectura honesta
- Gana: el clásico marca "asfalto" ~97 % del corredor en Solidaridad (incluye acotamientos) y 23.6k px donde la vía
  NO existe en la imagen (Quiroga; en Serna 79 % no-asfalto). SAM y DINO con ajuste dan ~0 px ahí y lo reportan como
  incierto: eso evita falsas mediciones. En Periférico Sur SAM no desborda a lotes/techos como el clásico.
- No cumple "menos incierto": el clásico declara 0 % incierto porque no sabe dudar; los modelos hacen visible la
  incertidumbre real (11-80 %). En calles arboladas de bajo contraste (Benito Juárez, Gaxiola) SAM solo cierra 1.4k px
  (~10 %) y el resto es incierto; DINO marca ~10.7k px pero con ancho similar al del clásico (el color no distingue
  calzada de lotes vecinos): no es una mejora creíble ahí. Sin verdad de campo no se afirma cuál ancho es correcto.
- Falla/riesgo: ancho de calzada solo es verificable a ojo; vehículos, sombras y camellones no se separan (a 1 m una
  sombra < 0.5 %); concreto no se modela (solo asfalto/incierto/otro).

## Recomendación de fusión
1. Prioridad real: el ajuste lateral del eje (`ajustar_tramos`) es lo que cambia el resultado; llevarlo/compararlo con
   `coreg_eje` (hoy no mueve en estos recortes) antes de cualquier modelo.
2. Usar SAM2+ajuste como COTA INFERIOR de asfalto (alta precisión aparente) y DINO como cota superior: diferencia = incierto.
   Fusión sugerida en el motor: asfalto = `consenso`; incierto = unión; nunca promover incierto a m² sin otra evidencia.
3. Dejar apagado por defecto (costo 100-250 s/km² en CPU, dependencias torch/transformers); activarlo solo en tramos
   que el clásico marque con no-asfalto alto o vía ausente (prueba de existencia) o para auditoría.
4. Pendiente: verdad independiente (trazado humano/campo) para medir exactitud; mayor resolución (OAM/Maxar) donde exista.

## Piloto de autoetiquetado a 1 m (#139)

`scripts/autoetiquetar_1m.py` ajusta una cabeza lineal sobre DINOv2
congelado. Los positivos INEGI requieren acuerdo de clásico y SAM2 dentro
del corredor. Los negativos requieren acuerdo fuera del corredor. Los
píxeles sin datos, los desacuerdos y el resto del corredor se excluyen
de la pérdida. OpenEarthMap aporta vialidad como clase aproximada
y deja el pavimento genérico fuera del entrenamiento.

En la copia con el índice OSM, las ortofotos del banco, las referencias
del banco y los pesos ya disponibles localmente, ejecutar:

```sh
python -m scripts.autoetiquetar_1m --oem data/oem/train.jsonl \
  --oem-gsd <GSD_NATIVO_M_VERIFICADO> --cpu-min 120
```

El manifiesto externo debe tener un solo GSD nativo conocido. El método
respeta la partición congelada: ajuste solo para entrenar y evaluación
solo para medir. Se guardan métricas del banco. Los pesos de la cabeza
quedan en memoria y no se agregan al repositorio. La comprobación local
confirmó el filtro y la separación de particiones con sustitutos
sintéticos. La corrida real se detuvo en la comprobación previa por
ausencia de las ocho hojas identificadas en la partición. Queda
pendiente medir el desempeño y el tiempo de CPU sobre el banco real.
