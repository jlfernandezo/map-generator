# Bencineras a partir de huellas y columnas observadas

El generador usa la cubierta dibujada en OpenStreetMap. La reconoce por su propia etiqueta `amenity=fuel`, un único punto de estación dentro de la cubierta o un recinto que la contiene por completo. Conserva la orientación de los bordes, los entrantes y los huecos. Omite asociaciones ambiguas, tiendas, andenes y marcas incompatibles. Un recinto puede tener varias cubiertas. Una cubierta auxiliar sin uso etiquetado dentro de ese recinto todavía podría clasificarse mal.

## Cuatro comparaciones

Cada par usa los mismos elementos OSM, cámara, resolución y terreno plano. Izquierda, `4f2475f`. Derecha, esta rama. Son **reconstrucciones parciales**, con recortes de 80 × 80 m y contexto incompleto. Las texturas del suelo, los anchos de carretera y el entorno de fondo no se verificaron en terreno. El visor permite girar las dos cámaras juntas. Las fotos enlazadas sirven de referencia y no se distribuyen aquí.

### Copec · San Pablo con Manuel Rodríguez, Santiago

[Estación](https://www.openstreetmap.org/node/9587694423) y [cubierta](https://www.openstreetmap.org/way/447523621) de 220,6 m². La [foto de Carlos yo, 2023](https://commons.wikimedia.org/wiki/File:Copec_San_Pablo_con_Manuel_Rodr%C3%ADguez,_Santiago_20230416.jpg) ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)) permite estimar dos pilares y comparar el frente azul y blanco. La franja simplifica el retranqueo. Las tres vías de servicio proceden de OSM. El punto Pronto y el cartel visible no bastan para fijar sus volúmenes. La foto muestra surtidores, pero faltan sus posiciones en planta.

![Copec, misma cámara antes y después](scl.jpg)

### Shell · Old Street, Londres

[Recinto](https://www.openstreetmap.org/way/724787115), [cubierta](https://www.openstreetmap.org/way/155366264) de 298,3 m² y [tienda independiente](https://www.openstreetmap.org/way/724787114). La [foto de Oxyman, 2009](https://commons.wikimedia.org/wiki/File:Shell_petrol_station,_Old_Street_-_geograph.org.uk_-_1248724.jpg) ([CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/)) muestra la franja roja bajo el amarillo y dos pilares rojos identificables. Es una referencia histórica. La fachada estimada de la tienda conserva las ventanas superiores del motor base, ausentes en la vista de referencia. No se extrapoló la fila de columnas parcialmente oculta.

![Shell, misma cámara antes y después](lon.jpg)

### Petrobras · Río de Janeiro

[Punto de estación](https://www.openstreetmap.org/node/2977335333) y [cubierta](https://www.openstreetmap.org/way/920190062) de 523,9 m². OSM indica 5,46 m de altura. El motor conserva el contorno irregular y elimina el parapeto residencial. La [foto de Wilfredor, 2023](https://commons.wikimedia.org/wiki/File:BR_fuel_station_in_Rio_de_Janeiro,_Brazil.jpg) orienta el verde y amarillo de la cadena en la ciudad. No se verificó que corresponda a esta estación. La cubierta queda suspendida por falta de coordenadas de pilares.

![Petrobras, misma cámara antes y después](rio.jpg)

### Tesco · Cranbrook Road, Ilford

[Estación](https://www.openstreetmap.org/node/10100812926), [localizador oficial](https://www.tesco.com/store-locator/ilford/796-cranbrook-road/petrol-filling-station), [cubierta](https://www.openstreetmap.org/way/1103805960) de 433,6 m² y seis nodos de surtidor [12018287859](https://www.openstreetmap.org/node/12018287859) a [12018287864](https://www.openstreetmap.org/node/12018287864). Se verifica el centro de cada cuerpo contra su nodo. La orientación sigue el eje largo de la cubierta por falta de rumbo individual. La paleta es aproximada, sin foto local calibrada. No se añadieron soportes.

![Ilford, misma cámara antes y después](uk.jpg)

## Evidencia y reglas

* Las áreas se calculan en la proyección local antes de simplificar. Una etiqueta de altura no acredita un levantamiento topográfico. Sin altura, niveles ni gálibo explícitos se estiman 5,5 m y 0,4 m de espesor. Se respeta el gálibo ferroviario.
* Se admiten [man_made=fuel_pump](https://wiki.openstreetmap.org/wiki/Tag:man_made%3Dfuel_pump) y [fuel_column](https://wiki.openstreetmap.org/wiki/Tag:man_made%3Dfuel_column) como surtidores. Los nodos `column` y `pillar` son soportes. Los tótems requieren `advertising=totem`, marca coincidente y ubicación dentro del recinto, fuera de la cubierta. Se estima su altura si falta. No se generan precios ni logos. El tamaño de cada equipo es aproximado. Las vías y tiendas siguen sus generadores habituales.
* El resumen JSON en `stats.building_details` contabiliza la asociación (`fuel_direct`, `fuel_node`, `fuel_area`), la altura y el color (`tagged`, `estimated` o, para el color, `missing`), equipos, pilares estimados por foto y ausencias. Las paletas son aproximaciones de cadena, sin selección por país. Se puede especificar `mapgen:fascia` o `building:colour` mediante `--rules`. No se infiere una marca por cercanía.
* [Calibración](../../examples/forecourts/calibrate.py) opcional. En [controls.json](../../examples/forecourts/photo/controls.json), cada terna contiene el índice del vértice de la vía OSM original y su píxel x,y en la cara inferior de la cubierta. Se necesitan cuatro esquinas bien distribuidas como mínimo. La homografía inversa proyecta únicamente las cabezas de pilares en ese mismo plano. Los errores de perspectiva, la fecha de la foto, las esquinas ocultas y el trazado OSM limitan la precisión. No se conoce el error en metros. Las reglas generadas guardan latitud y longitud en `mapgen:photo_pillars`, separando pares con punto y coma. Se descartan puntos fuera de la cubierta o pegados al borde. Si hay soportes OSM, se omite la estimación fotográfica. El generador no descarga estas referencias ni calibra automáticamente nuevas fotografías.
* La consulta principal de Overpass incorpora las geometrías de estaciones y nodos de equipo. Cambia la clave de caché de esa consulta. Para uso sin conexión hay que generar primero la zona con la nueva versión o usar los recortes incluidos.

## Coste y validación

Importación con Godot 4.7.2 en modo headless. Triángulos, materiales utilizados y superficies se refieren al GLB completo. Las superficies aproximan las llamadas de dibujo para una pasada sin instancias. Sombras, oclusión y agrupación del motor pueden cambiar el número real. La última columna mide solo las piezas del módulo, con detalle normal y con `--no-facade-details`. La losa inferior y la franja se agrupan con los sólidos. En detalle reducido se mantiene una franja y se omiten pantallas y remates. Se usa el LOD del exportador existente. No se midieron FPS, transiciones de distancia ni ejecución en SMS2/Merval.

| Caso | Triángulos antes → después | Materiales | Superficies | Piezas en triángulos, normal / reducido |
|---|---:|---:|---:|---:|
| Santiago | 4150 → 4190 | 7 → 7 | 7 → 7 | 68 / 48 |
| Londres | 1290 → 1328 | 13 → 13 | 14 → 14 | 48 / 36 |
| Río | 1311 → 1287 | 5 → 5 | 5 → 5 | 28 / 16 |
| Ilford | 1546 → 1742 | 5 → 6 | 5 → 6 | 218 / 82 |

### Reproducción desde la raíz

Con las dependencias del proyecto instaladas, este flujo usa la CLI real y cachés temporales independientes. Solo se inyectan los extractos OSM. El script de Godot lee las mallas de GLTFState, incluso cuando Godot genera nodos ImporterMeshInstance3D.

```sh
python -m pytest -q tests/test_forecourts.py tests/test_architecture.py tests/test_typology.py
export PYTHONPATH=.
case_dir="$PWD/examples/forecourts"
python "$case_dir/calibrate.py"
git worktree add --detach ../mapgen-fuel-before 4f2475f6feef82054fc2ff6cf559b3e6af99fe47
(cd ../mapgen-fuel-before && python "$case_dir/export.py" "$case_dir/pre")
python "$case_dir/export.py" "$case_dir/post"
godot --headless --script "$case_dir/check.gd" -- "$case_dir"/pre/*.glb "$case_dir"/post/*.glb
python -m http.server 8000 --bind 127.0.0.1
```

Abrir [el visor local](http://127.0.0.1:8000/examples/forecourts/compare.html). Los GLB se generan localmente. Las capturas del visor están en esta carpeta.

Los extractos JSON de [examples/forecourts](../../examples/forecourts/) contienen una selección de etiquetas y geometrías de [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright), disponibles bajo [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Esta atribución también se aplica a los mapas de las capturas.
