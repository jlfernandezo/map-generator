# Control de pose y asociación

**La prueba no habilita nueva geometría.** Cinco de 18 muestras manuales apuntaron a un inmueble vecino con la pose del catálogo. La correlación de verticales rechazó las cuatro cámaras nominales. Las estimaciones de color de la CLI siguen sin certificar. El ajuste angular y la máscara solo se ensayan en los programas de diagnóstico.

El [protocolo](../../examples/photo_control/protocol.md) y las cuatro capturas se fijaron en `47359b3` por ubicación y disponibilidad, antes de ver los píxeles. Las [etiquetas](../../examples/photo_control/labels.json) y las plantas quedaron en `c3968c1` antes de calcular errores. Las etiquetas se leen para puntuar y nunca corrigen la pose. [Resultados por punto](../../examples/photo_control/results.csv).

## Comparación independiente

Se identificaron a mano fachadas y esquinas en la panorámica SD con ayuda de la planta, sin superponer predicciones. La referencia es visual, de un solo anotador y sin levantamiento topográfico. Las dos imágenes de cada ciudad provienen de colecciones diferentes del mismo productor. No equivalen a cuatro sitios independientes. En Lyon las relaciones multipolígono completas son necesarias para representar las fachadas.

Cada fila de etiquetas contiene el identificador OSM, los tramos consecutivos de una cara, el vértice, su columna y fila de pie y la coordenada de una muestra manual de pared. Un pie desconocido queda vacío. Se selecciona el rayo más cercano a la columna manual hasta medio intervalo de muestreo más un píxel. Se distingue otro tramo de otra huella. El error de color compara la mediana de un parche 5×5 con la estimación del tramo correcto, no el color físico. Las huellas y las fotos son datos de control y no se cargan en la CLI.

| Ciudad | Correctas / muestras | Otro inmueble | Otra cara | Sin rayo | Mediana horizontal / vertical en px | MAE nominal sRGB |
|---|---:|---:|---:|---:|---:|---:|
| Bruselas | 2/12 | 3 | 1 | 6 | 58,38 / 28,11 | 52,83 en 2 |
| Lyon | 2/6 | 2 | 1 | 1 | 87,93 / 54,26 | 9,50 en 2 |

Las medianas horizontales usan 12 y 4 observaciones de esquina. Las verticales usan solo cuatro y dos pies identificables, respectivamente. Una esquina compartida se cuenta una vez por imagen. Las caras repetidas entre tomas no son observaciones independientes. En Bruselas hay tramos fuera del alcance de 45 m. Los dos controles nominales rechazados en Bruselas dieron desplazamientos incompatibles entre grupos de esquinas. En Lyon faltó contraste estable. **Cero caras comunes tras exigir ajuste**, así que no hay MAE antes/después nominal comparable.

El ensayo explora ±8° de azimut y contrasta dos grupos de esquinas alternadas. Conserva las columnas SD y muestrea una de cada cuatro filas sobre el horizonte. Con ±5° impuestos los errores horizontales medianos de la proyección sin corregir fueron 75,23 y 82,56 px en Bruselas, 59,48 y 116,37 en Lyon. Con ±2 m por eje variaron entre 59,67 y 73,11 px en Bruselas y entre 64,14 y 115,18 en Lyon. Con ±0,5 m de altura los errores verticales fueron 27,63 y 27,20 px, y 47,30 y 61,20 px. De 32 poses perturbadas solo una produjo una hipótesis angular. Al desplazar la primera cámara de Lyon 2 m al sur, el ajuste de +6,68° **empeoró** la mediana horizontal de 96,09 a 134,09 px. El único parche común bajó de 3,67 a 3,33 y persistió un vecino equivocado. El color solo no permite seleccionar la pose.

## Oclusión y estación

En la [foto de desarrollo de Estrasburgo](README.md) se ensayó una máscara de bandas verticales contrastadas a media resolución. Los porcentajes indican píxeles marcados dentro de rectángulos manuales, no precisión semántica.

| Región | Marcado | Límite |
|---|---:|---|
| Techumbre | 0 % | Borde visible, altura sin verificar |
| Soporte | 73 % | El filtro lo confunde con un obstáculo |
| Zona de surtidor | 0,8 % | Equipo parcialmente visible, sin posición ni cantidad verificadas |
| Frente de tienda | 0 % | Fondo visible a través de la cubierta, entrada sin medir |
| Tronco / poste / auto | 67 / 7,8 / 0 % | Omite oclusiones anchas |

La siguiente prueba debe usar esquinas y líneas de suelo identificables desde varios puntos, resolver inclinación y posición conjuntamente y comprobar la solución en correspondencias excluidas del ajuste. Se necesitan etiquetas independientes de soporte, surtidor y obstáculos antes de convertir una máscara en geometría.

## Descarga de desarrollo en Nantes

La opción experimental `--photo-coverage --max-photos 32` prioriza caras y secuencias con poca representación antes de descargar. No reduce la resolución de las mediciones ni sustituye SD por miniaturas. Se reutiliza la caché de Fetcher. Las fotos de control se contabilizan aparte. Con la misma entrada y 44 huellas comunes, usando como referencia otra secuencia procesada por el mismo observador, se obtuvo lo siguiente.

| Selección | MB de imágenes en frío | Huellas con color / 109 | MAE común |
|---|---:|---:|---:|
| b85df9b, 48 | 16,30 | 50 | 56,00 |
| Cobertura, 24 | 7,70 | 49 | 62,76 |
| Cobertura, 32 | 10,43 | 50 | 54,90 |
| Cobertura, 36 | 11,80 | 51 | 54,74 |
| Cobertura, 40 | 12,80 | 51 | 55,82 |
| Cobertura, 44 | 14,25 | 51 | 57,29 |
| Cobertura, 48 | 15,94 | 51 | 58,95 |

Con 32 fotos se conservaron las mismas 50 huellas. En frío se descargaron 10 426 112 bytes de imagen frente a 16 302 455 y en caliente 32 aciertos de caché con cero descargas. No se incluyen cabeceras ni catálogo. El valor de 32 se eligió tras explorar este sitio. Las 51 huellas con 36 fotos no prueban una recuperación fiable. El límite predeterminado y el orden habitual se mantienen porque hay regresiones con otros presupuestos.

## Reproducción

Las fichas y licencias constan en [Bruselas](../../examples/photo_control/brussels.geojson) © RaphaelPasloin, CC BY-SA 4.0, y [Lyon](../../examples/photo_control/lyon.geojson) © ecartip, Licence Ouverte 2.0. Plantas derivadas de [OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). No se redistribuyen las cuatro fotos. El catálogo de Nantes es vivo y puede cambiar. Para la evaluación se usaron 230 entradas y 58 controles de la colección 0d92d648-4a3c-43f1-8cd4-720e4997ddf6.

```bash
export PYTHONPATH=.
work=$(mktemp -d)
python examples/photo_control/evaluate.py "$work/cache" "$work/results.csv"
diff examples/photo_control/results.csv "$work/results.csv"
curl -fsSL https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/11/96/16/55/f2d0-4dd8-bf69-769f758d5360/sd.jpg -o "$work/sd.jpg"
python examples/photo_control/occlusion.py "$work/sd.jpg"
python examples/photo_control/catalog.py 47.231 -1.569 70 "$work/nantes"
args=("$work/nantes/context.json" "$work/nantes/train.geojson" "$work/nantes/control.geojson")
mkdir "$work/base"
git archive b85df9b mapgen | tar -C "$work/base" -x
PYTHONPATH="$work/base" python examples/photo_benchmark.py "${args[@]}" "$work/original" "$work/before.json"
for run in cold warm; do
  python examples/photo_benchmark.py "${args[@]}" "$work/reduced" "$work/$run.json" --baseline "$work/before.json" --limit 32 --coverage
done
python -m pytest -q
```
