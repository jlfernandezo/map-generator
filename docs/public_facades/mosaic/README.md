# Reconstrucción parcial de fachadas públicas

Se eligen dos vistas georreferenciadas y se proyectan en el plano de un tramo OSM. La franja del 52 % central sirve para seleccionar el par. Ahora el mosaico evalúa todo el tramo, descarta zonas sin respaldo y transiciona hacia un color local estimado. Extrae huecos con apoyo en ambas vistas y crea marcos, dinteles, antepechos y vidrio con el tinte observado. La profundidad de estas piezas es estimada. Un vano hasta el suelo se registra como posible acceso, sin inferir su función.

**Alcance.** El porcentaje indica la fracción de píxeles aceptados dentro de la banda vertical evaluada de un solo tramo. No mide el porcentaje del edificio ni certifica que cada píxel provenga de esa pared. La vegetación, las sombras y los reflejos persistentes aún pueden entrar en el mosaico. Los extremos, el relleno de las oclusiones, el resto de la fachada y el entorno sin datos son aproximaciones. No se interpolan ventanas en las zonas sin evidencia.

| Escuela | Tramo y banda estimada | Área aceptada | Vanos candidatos | Correlación central de control | Error RGB en la ampliación, antes → ahora |
|---|---|---:|---:|---:|---:|
| Sophie Germain | 27,70 m × 0,75–12 m | 64,3 % | 9 | 0,798 | 50,70 → 34,72 |
| Saint-Sauveur et Saint-Eubert | 16,14 m × 0,75–10,44 m | 75,2 % | 4 | 0,828 | 11,95 → 10,42 |
| Cavenne | 40,44 m × 0,75–6,15 m | 69,1 % | 13 | 0,624 | 65,97 → 53,23 |

El control usa una toma reservada antes de elegir el par. Es de la misma secuencia, por lo que puede compartir errores de GPS. El error es la media absoluta por canal de 0 a 255 frente al control rectificado sin realinearlo. Se mide exclusivamente en píxeles aceptados fuera del 52 % central, comparando la mediana RGB plana anterior con el mosaico. No mide la imagen final iluminada ni la precisión geométrica. Los valores de confianza son heurísticos. Lyon sigue con confianza baja.

## Comparativas

En cada primera fila se ven las dos vistas reales rectificadas y la toma reservada a la derecha. El ancho aparente está normalizado al mismo raster de 384 × 128. Las filas siguientes muestran a la izquierda la versión d0f7e25 y a la derecha el nuevo modelo desde idéntica cámara. Las vistas aéreas solo comparan renders. No se dispone de una referencia aérea calibrada.

### [École élémentaire internationale Sophie Germain](https://www.openstreetmap.org/way/42463182) · [informe](germain-report.json)

Caso nuevo de Lille, fuera del ajuste de umbrales. Se observaron ocho ventanas candidatas y un posible acceso. Los árboles de vereda ocultan la fachada desde el eje de la calle. Se conserva ese resultado junto a una segunda cámara entre los árboles con luz de inspección idéntica en ambas versiones. Los recortes publicados omiten la franja inferior de la calle. Sombras y troncos dejan huecos en la evidencia, en particular a ambos lados. Los cuatro niveles proceden de OSM. Se observan falsos positivos en la parte inferior derecha, donde algunos marcos siguen manchas de sombra y el vidrio opaco cubre detalles. Los nueve candidatos no equivalen a nueve huecos verificados.

![Par y control](germain-views.jpg)
![Desde la calle](germain-walk.jpg)
![Desde la vereda](germain-sidewalk.jpg)
![Desde el aire](germain-air.jpg)

### [Saint-Sauveur et Saint-Eubert](https://www.openstreetmap.org/way/61669850) · [informe](lille-report.json)

Se conserva el acceso de ladrillo. Los marcos detectados cubren solo parte de las ventanas horizontales. El borde derecho corresponde a un cambio de material y sigue siendo incierto.

![Par y control](lille-views.jpg)
![Desde la calle](lille-walk.jpg)
![Desde el aire](lille-air.jpg)

### [Cavenne](https://www.openstreetmap.org/way/52438084) · [informe](lyon-report.json)

La repetición de pilares y la banda inferior de ventanas se distinguen a nivel de calle. Persiste la sombra en la entrada derecha. El registro de los extremos es peor que en Lille, y algunas sombras no se separan del color de muro.

![Par y control](lyon-views.jpg)
![Desde la calle](lyon-walk.jpg)
![Desde el aire](lyon-air.jpg)

## Método y reproducción

Se mantiene la [asociación geográfica previa](../survey/README.md). Cada vista se rectifica con rumbo y altura de cámara estimada. Se busca el desplazamiento local de menor error truncado y se suaviza por columnas. Se rechazan discrepancias de color locales, vegetación, cielo y extremos inciertos. Una máscara suavizada mezcla las áreas aceptadas con color difuso de confianza baja. Por cada contorno se comprueba tamaño métrico, contraste en ambas tomas y al menos 80 % de área respaldada. Las piezas de vidrio y marco comparten materiales del generador, sin colisión adicional. Si OpenCV no está instalado se omite la extracción de vanos y queda indicado en el informe.

```sh
python -m pip install -e '.[recognition]'
python examples/public_facades/generate.py /tmp/nuevo --survey
git worktree add --detach /tmp/mapgen-anterior d0f7e25
script="$PWD/examples/public_facades/generate.py"
(cd /tmp/mapgen-anterior && python "$script" /tmp/anterior --survey)
blender -b -t 6 -P examples/public_facades/render_context.py -- /tmp/anterior /tmp/nuevo
godot --headless -s "$PWD/examples/public_facades/check.gd" -- /tmp/{anterior,nuevo}/*.glb
python -m pytest -q tests/test_public_mosaic.py tests/test_public_views.py tests/test_public_grounds.py tests/test_public_facades.py tests/test_architecture.py tests/test_typology.py tests/test_recognize.py tests/test_datos.py tests/test_tipos_fachada.py tests/test_color_fachadas.py
```

Para otro lugar usar un extracto OSM con geometría y vecinos. La primera orden busca panorámicas, sin anotar ID, ciudad ni posición de cámara por edificio. La segunda aplica las reglas generadas a una escena con las mismas huellas. Conservar report.json y su atribución junto al GLB. Los catálogos congelados necesitan red o caché para las imágenes. Revisar los derechos y posibles datos personales antes de publicar.

```sh
python -m mapgen.public_views extracto.json /tmp/vistas
python -m mapgen generate LAT LON -r 90 --rules /tmp/vistas/rules.json -o mapa.glb
```

## Coste en escenas completas de 180 m

| Escena | Triángulos antes → ahora | Superficies Godot antes → ahora |
|---|---:|---:|
| Sophie Germain | 79 919 → 80 285 | 96 → 96 |
| Saint-Sauveur | 57 790 → 57 946 | 146 → 146 |
| Lyon, dos frentes | 104 273 → 105 371 | 185 → 185 |

Superficies importadas con Godot 4.7.2 headless. No medí FPS ni llamadas GPU, transiciones LOD o ejecución en SMS2/Merval. Los detalles se omiten con --no-facade-details. No hay avisos de calzada en las tres escenas ni avisos de vereda en las huellas objetivo. Permanecen siete avisos de vereda en vecinos de Lyon.

© colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), extractos ODbL. Panoramax, imágenes transformadas bajo [Licence Ouverte 2.0](https://alliance.numerique.gouv.fr/licence-ouverte-open-licence/). Métropole Européenne de Lille, 22 y 23 de septiembre de 2026 según catálogo. Grand Lyon, 15 de abril de 2021. Los IDs y enlaces figuran en los informes y [catálogos](../../../examples/public_facades/survey).
