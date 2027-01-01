# Qué respaldan las fotografías

[Control internacional, perturbaciones de pose y coste de descarga](control.md)
[Ensayo multivista con cámara reservada y alternativa de alturas láser](multiview.md)
Este borrador añade trazabilidad a la estimación de color y ritmo de fachada de `mapgen generate`. La primera intersección de la planta sigue siendo una hipótesis. No hay segmentación semántica ni ajuste de geometría por fotos. La cobertura baja en los tres ensayos y aún se confunden fondo, sombras y vehículos. Se mantiene pendiente la reconstrucción de cubiertas, incluidas las bencineras.

## Estrasburgo con la misma cámara

![Panorama rectificado con rayos, modelo anterior y modelo con filtro de evidencia](strasbourg.jpg)

Arriba, [captura Panoramax](https://api.panoramax.xyz/api/collections/04ad7281-f509-4451-a6a7-3bd8e4dde84d/items/11961655-f2d0-4dd8-bf69-769f758d5360) © Eurométropole de Strasbourg, 26 de noviembre de 2020, [Licence Ouverte 2.0](https://alliance.numerique.gouv.fr/licence-ouverte-open-licence/). Recorte en perspectiva con marcas superpuestas. Centro y abajo, renders propios de main 43e3549 y del borrador con geometría © [colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Cámara nivelada, altura supuesta 2,2 m, azimut norte y campo horizontal 90°. Terreno plano.

Las marcas naranjas indican muestras rechazadas. Los dos rayos de cubierta intersectan la huella, pero en la imagen pasan por debajo del alero. Estimar un muro con esos píxeles contaminaría el color con el fondo. La cubierta generada queda demasiado baja. Ni la altura ni la posición de sus apoyos están verificadas. Los árboles procedurales también difieren de la foto.

## Medición de desarrollo

Se comparó el observador de 43e3549 y el actual, con tope de 48 fotos por lote de entrada y el mismo catálogo para ambos. El control usa el observador actual sobre otras secuencias, excluyendo toda colección vista en la entrada. El MAE es la media absoluta por canal sRGB de las estimaciones por huella sobre la intersección de los tres conjuntos. Mide consistencia interna con sesgo hacia el proyector nuevo. No mide el color físico ni la exactitud del GLB.

| Zona | Color antes → ahora / huellas | Sin color ahora | Comunes | MAE antes → ahora | Color asignado sin muro antes → ahora | MB de entrada antes → ahora |
|---|---:|---:|---:|---:|---:|---:|
| Estrasburgo | 12 → 10 / 53 | 43 | 3 | 56,83 → 56,06 | 3 → 0 | 1,32 → 2,37 |
| Nantes norte | 60 → 50 / 109 | 59 | 44 | 57,09 → 56,00 | 4 → 0 | 1,39 → 16,30 |
| Euralille | 6 → 4 / 56 | 52 | 0 | sin control | 1 → 0 | 1,46 → 2,97 |

- El falso positivo comprobable es asignar color de fachada a una huella marcada sin pared, incluso una marquesina. La tasa de confusión entre vecinos reales queda sin medir. En pruebas sintéticas la segunda huella queda excluida y dos huellas coincidentes causan abstención. La prueba mueve la cámara ±1 m y ±3°.
- En Estrasburgo se excluyó una de tres tomas de control por repetir colección. En Nantes el [ensayo anterior de casas](https://github.com/jlfernandezo/map-generator/blob/f5c2b154e78f319d2561f115bbcc48141cb5f218/docs/casas/auditoria/README.md) tenía 19 frentes, cobertura 12 → 6 y MAE 49,78 → 53,13 en cinco comunes. Aquí se evalúan huellas completas con otra métrica. No se ha resuelto esa regresión.
- En Euralille solo una colección aportaba campo de visión utilizable. Con `--parts` se obtuvieron 12 → 6 estimaciones sobre 120 cuerpos. Ninguna versión estimó color para [la torre del hotel](https://www.openstreetmap.org/way/292179887). El filtro no certifica el uso comercial de ningún cuerpo. La asociación errónea de #29 queda como riesgo abierto.
- Se reservaron los sitios nuevos y otros países. No se afirma generalización. La pérdida de cobertura, el coste SD y la falta de etiquetas independientes impiden justificar cambios geométricos con estos datos.

La CLI completa en Estrasburgo procesa 61 edificios tras la preparación de escena, con 6 → 10 fotos usadas, 12 → 10 edificios con color y 121261 → 120729 triángulos. Metadatos de 37 a unos 121 KiB. Godot 4.7.2 sin interfaz cargó ambos GLB con 68 mallas y 78 nodos. Blender 4.3.2 produjo imágenes fijas. No se midieron FPS en tiempo real.

## Contrato de salida

En el JSON contiguo al GLB, `photo_evidence.frames` incluye rechazos y `photos` mantiene las capturas seleccionadas. `building` indexa `photo_evidence.footprints` y `edge` une dos vértices consecutivos de `outline_m` en metros este/norte. `colour_support` indica si se pudo estimar un color. Otros materiales y detalles pueden proceder de reglas, etiquetas o datos aéreos. Cada cara guarda un rayo representativo, filas y columna, y el recuento de rayos útiles. `behind_first_hit` enumera huellas posteriores en al menos un rayo. Pueden quedar expuestas en otros rayos.

El catálogo de Panoramax aporta colección, autor, fecha, licencia, precisión horizontal cuando existe y orientación. La altitud GPS no es la altura sobre el suelo. El contrato admite altura medida explícita y en su ausencia declara la suposición. El azimut procede del catálogo y se supone nivelación. Se comprueban campo, proyección declarada y proporción de los píxeles. Se rechazan las miniaturas esféricas de recorte incierto. La calidad suma píxeles útiles ponderados por incidencia, distancia y precisión declarada. Por cara se conserva como máximo una imagen por colección con separación mínima de 8° hacia su centro. Una secuencia desconocida no cuenta como apoyo independiente. Varias vistas tampoco prueban visibilidad ni acuerdo cromático. El color sigue agregado por edificio.

## Reproducción

Con las dependencias de desarrollo instaladas, desde la raíz y con caché temporal exclusiva para estos metadatos públicos.

```bash
python -m pytest -q tests/test_photo_evidence.py tests/test_photo_pipeline.py
work=$(mktemp -d)
mkdir "$work/base"
git archive 43e3549 mapgen | tar -C "$work/base" -x
git fetch origin refs/pull/35/head
for file in context/eni.json photo/eni.geojson photo/eni.check.geojson; do
  git show "e0c9e154d98a27cbe938b392ca13d7c066fcc624:examples/forecourts/$file" > "$work/${file##*/}"
done
args=("$work/eni.json" "$work/eni.geojson" "$work/eni.check.geojson" "$work/cache")
PYTHONPATH="$work/base" python examples/photo_benchmark.py "${args[@]}" "$work/old.json"
PYTHONPATH=. python examples/photo_benchmark.py "${args[@]}" "$work/new.json" --baseline "$work/old.json"
for version in before after; do
  code=.
  if [ "$version" = before ]; then code="$work/base"; fi
  (cd "$code" && PYTHONPATH=. python "$OLDPWD/examples/photo_replay.py" "$work/eni.json" "$work/eni.geojson" "$work/cache" "$work/$version.glb")
done
id=11961655-f2d0-4dd8-bf69-769f758d5360
blender -b -t 3 -P examples/photo_render.py -- "$work/after.json" "$id" "$work/before.glb" "$work/after.glb"
curl -fsSL https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/11/96/16/55/f2d0-4dd8-bf69-769f758d5360/sd.jpg -o "$work/sd.jpg"
python examples/photo_reprojection.py "$work/after.json" "$id" "$work/sd.jpg" "$work/before.png" "$work/after.png" "$work/check.jpg"
```

Para las consultas vivas de Nantes (47.231, -1.569, 70 m) y Lille (50.63758, 3.07283, 180 m), se usó la primera página de Panoramax, límite 1000, reservando la colección más numerosa. Se usaron vías etiquetadas del endpoint map.json de OSM con 30 m de margen, convertidas a elementos con geometría explícita. Se excluyen relaciones. Los catálogos vivos cambian. Conservar las respuestas locales al comparar revisiones.
