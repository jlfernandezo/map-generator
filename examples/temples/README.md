# Iglesias, sinagogas y mezquitas

[Ver la segunda evaluación con recintos completos, fotos y vistas peatonales y aéreas](grounds/README.md). Esta página conserva la primera comparación aislada.

[![Plantas y pares de vistas](comparison.jpg)](comparison.jpg)

Son **aproximaciones procedurales sobre plantas reales**. Cada fila compara el commit `4f2475f` con la rama de templos en Blender 4.3.2, cámara ortográfica idéntica, 600 × 450 por vista, mismos datos de entrada. El entorno es ficticio. La línea naranja es la arista elegida para el acceso, no una puerta medida. No se redistribuyen fotos.

## Datos y contraste

`footprints.json` es un extracto reducido a geometría y etiquetas de identificación, uso y religión de tres vías de la API OSM. © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Las versiones identifican la vía, no fijan las versiones de todos sus nodos. `rules.json` contiene **anotaciones manuales separadas**, aplicadas por igual a ambas versiones con `--rules`. La API de reglas etiqueta esos colores como OSM en los metadatos. La procedencia de cada valor se explica aquí. No se midieron alturas en terreno.

* **San Francisco, Castro, Chile** · [OSM 264791850](https://www.openstreetmap.org/way/264791850) · [ficha de Chiloé](https://www.iglesiasdechiloe.cl/castro/) · [foto del Obispado, pág. 7](https://www.obispadodeancud.cl/wp-content/uploads/2019/08/Boletin-agosto.pdf#page=7). Dos torres de 42 m y colores amarillo y violeta según ficha. La descripción de OSM indica 32 m para la cúpula. Se anotaron tres accesos, óculo y vanos apuntados a partir de la referencia. Antes aparecía una torre trasera, ahora hay dos al sur con las cruces incluidas en los 42 m. Se estimaron nave de 19 m, subida de cubierta de 5 m, dirección y tonos. El tambor circular simplifica el octógono y el ritmo de vanos es estimado. Se conserva la huella OSM aunque su extensión difiere de la longitud publicada.
* **Bevis Marks, Londres, Reino Unido** · [OSM 225077614](https://www.openstreetmap.org/way/225077614) · [Historic England 1064745](https://historicengland.org.uk/listing/the-list/list-entry/1064745). Constan ladrillo rojo, piedra clara, puerta occidental y dos niveles de ventanas. Se sustituyen las franjas de ventanas genéricas por dos series de arcos, sin torre. Ambas usan medio punto, aunque los inferiores son rebajados en el edificio real. Se estimaron orientación NO según la planta, altura de 11 m, cubierta a cuatro aguas de 2 m y color. Faltan el parapeto y el frontón.
* **Al Noor, Christchurch, Nueva Zelanda** · [OSM 102298567](https://www.openstreetmap.org/way/102298567) · [vista desde la calle, informe de Stephen Robinson, pág. 19](https://www.nswact.uca.org.au/media/0dbjxa1y/churchill-fellowship-report-stephen-robinson.pdf#page=19). La foto muestra una cúpula dorada y un minarete blanco rematado en punta. La base infiere dos minaretes del área. La anotación reduce a uno y orienta el portal al este. Son estimaciones el lado preciso del minarete, ventanas, tonos y alturas de cuerpo, cúpula y minarete (5,5, 12 y 16 m). No se modeló el cerco.

## Integración

`mapgen/scene.py` selecciona `mapgen/temples.py` dentro de los iconos existentes. El recorrido normal funciona con `mapgen generate` y el servidor. Una iglesia o capilla sin familia estilística y una sinagoga reciben vanos sencillos siguiendo el perímetro. La orientación usa `entrance:direction` (grados desde el norte u ocho rumbos), después el extremo del eje largo más próximo a la calle y finalmente la convención de `iconic.front_sign`. Solo se consideran tramos exteriores de al menos 3 m. Las fachadas observadas tienen prioridad, las referencias de color evitan superponer ventanas y las torres ya modeladas como partes inhiben las nuevas. La corrección de `iconic.arch_opening` calcula la clave apuntada respecto a la base local incluso con desnivel.

Se mantienen los generadores regionales existentes para otras tradiciones y para estilos reconocidos sin anotaciones. En mezquitas esta ruta se activa con ausencia explícita de torre o minarete, altura de torre, techo de cúpula o bulbo, o anotaciones. Sin esas señales sigue vigente la estimación regional anterior. Los siguientes campos se añaden dentro de `tags["way/ID"]` en las reglas locales. No subir las estimaciones a OSM.

| Campo | Interpretación |
|---|---|
| `mapgen:windows` | `rect`, `round` o `pointed`. En ausencia de estilo se usa dintel recto. |
| `mapgen:tiers`, `mapgen:portals` | Uno o dos niveles y de una a tres puertas si caben. |
| `mapgen:towers`, `tower:height` | 0, 1 o 2 remates y cota sobre terreno en metros. En iglesias sin recuento, altura o torre afirmativa sugieren una. `tower=no` y `minaret=no` prevalecen. |
| `mapgen:dome_height`, `mapgen:dome_colour` | Cota de la cúpula desde el terreno y tono de los remates. Si el techo ya es `dome` u `onion` no se duplica. |
| `mapgen:oculus=yes` | Óculo central entre campanarios cuando hay espacio. |

Las anotaciones complementan la huella. No hay detección automática de detalles desde fotografías ni ajuste fotogramétrico. Las torres que no caben se omiten. Los muros muy fragmentados y medianeras requieren revisión. Sin altura de cuerpo fiable, una altura máxima importada como altura de nave puede impedir generar el remate. Se omite la cúpula si el centro propuesto cae en un patio.

## Coste y reproducción

Godot 4.7.2 en modo headless cargó los seis GLB mediante GLTFDocument. Las superficies son una aproximación a las llamadas de dibujo por pasada. No se midieron GPU, FPS ni el proyecto SMS2/Merval. Los materiales son entradas glTF, incluidas las que no se dibujan. Planta y detalles se refieren a los nodos Buildings y Details, sin terreno ni vegetación.

| Caso | Triángulos escena | Materiales | Superficies escena | Triángulos Buildings | Triángulos Details |
|---|---:|---:|---:|---:|---:|
| Castro | 2661 → 4397 | 16 → 16 | 15 → 14 | 204 → 526 | 142 → 1556 |
| Londres | 11646 → 12819 | 15 → 16 | 13 → 13 | 131 → 131 | 11 → 1184 |
| Christchurch | 13716 → 13321 | 17 → 18 | 15 → 15 | 1798 → 758 | 235 → 880 |

Se reutilizan los materiales agrupados y la distancia de visibilidad de Details (`mapgen_range=350` m en estos archivos, si el consumidor la aplica). Las siluetas permanecen en Buildings. Máximo 36 ventanas de fachada y 12 tramos por inmueble. `--no-facade-details` elimina las series de vanos, conservando los remates y sus aberturas. Las pruebas acotan la geometría adicional de cada ejemplo a menos de 2200 triángulos, sin contar muros añadidos por el exportador.

Desde la raíz con dependencias instaladas, Blender, Godot y DejaVu Sans disponibles, usar directorios temporales nuevos. El script carga una caché mínima para el comando generate sin red. No incluye calles, vecinos, Wikidata ni otras partes del barrio.

```bash
root=$PWD
git worktree add --detach /tmp/temple-base 4f2475f
(cd /tmp/temple-base && PYTHONPATH=. python "$root/examples/temples/run.py" /tmp/before)
PYTHONPATH=. python examples/temples/run.py /tmp/after
blender -b -P examples/temples/render.py -- /tmp/before /tmp/after
PYTHONPATH=. python examples/temples/compare.py /tmp/before /tmp/after
mkdir -p /tmp/temple-check
echo 'config_version=5' > /tmp/temple-check/project.godot
godot --headless --path /tmp/temple-check --script "$root/examples/check_elevations.gd" -- /tmp/{before,after}/??.glb
python -m pytest -q tests/test_temples.py tests/test_iconic.py tests/test_architecture.py tests/test_typology.py
```
