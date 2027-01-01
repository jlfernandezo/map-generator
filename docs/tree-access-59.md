# Arbolado y paso lateral en el candidato #59

Base `e3a5f9f`. La poda y el follaje bajo se corrigen en `1a29a83`. Esta comparación aísla el cambio posterior de acceso con las mismas entradas y cámaras.

En Padang, Singapur, se conservan **9 de 16** registros patrimoniales de [NParks](https://data.gov.sg/datasets/d_644ff187b6d14d6316f47284a4a6c81f/view) (Singapore Open Data Licence). Antes se conservaban cinco. Los cuatro recuperados mantienen la coordenada original. Cambia el itinerario a pie sobre el paseo de 5 m [256153667](https://www.openstreetmap.org/way/256153667). En Melbourne se recupera un registro adicional de [City of Melbourne](https://data.melbourne.vic.gov.au/explore/dataset/trees-with-species-and-dimensions-urban-forest/) (CC BY 4.0), de 64 a 65. Datos cartográficos e imágenes generadas con datos de [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL.

| Registro | Distancia al eje inicial (m) | Arista | Ancho libre cercano (m) | Lejano (m) |
| --- | ---: | ---: | ---: | ---: |
| HT 2015-263 | 0,703 | 13 | 1,300 | 1,300 |
| HT 2015-264 | 0,208 | 13 | 1,889 | 1,889 |
| HT 2015-265 | 0,704 | 14 | 1,899 | 1,899 |
| HT 2015-266 | 0,161 | 15 | 1,894 | 1,894 |
| 1808998 | 0,645 | 8 | 1,392 | 1,392 |

**Siete exclusiones por ancho insuficiente** en [843399102](https://www.openstreetmap.org/way/843399102), Connaught Drive. Los ejemplares de Samanea saman HT 2015-251, 252, 253, 255, 256, 257 y 258 distan respectivamente 0,218, 0,005, 0,355, 0,431, 0,046, 0,640 y 0,659 m del eje. El sendero modelado mide 2 m. Incluso por el lado más ancho, al descontar el radio que contiene el colisionador cuadrado del tronco queda menos del mínimo de diseño de 1,25 m. Las dimensiones del árbol se estiman cuando el inventario carece de ellas. Revisar el ancho y el tronco en terreno antes de reinterpretar estos casos. Se registra cada rechazo en `tree_passages` con la causa `insufficient_width`.

## Procedimiento y límites

* Se mantienen las exclusiones de puertas, portones y cruces ambiguos. Solo se intenta rodear observaciones a 72 cm o menos del eje, sobre una arista peatonal sin vehículos, puente ni túnel. El resto de la vegetación de relleno sigue sujeto al filtro anterior.
* Se prueban ambos lados y distintas transiciones. El corredor de radio 0,625 m debe caber íntegro sobre las caras horizontales de Paths, fuera de las máscaras y obstáculos. Los extremos quedan fijos. Se conserva el trazado anterior en `mapped_points`, tanto en `roads` como en el grafo. `clear_width` indica el objetivo de 1,20 m. El ancho medido en la tabla es dos veces la distancia mínima desde la polilínea del desvío al borde del pavimento, elementos construidos, colisionadores o vegetación recortada a 2,50 m. Se comprueban las dos representaciones de ruta en el GLB ya importado en Godot.
* Se auditan mallas estáticas con suelo plano. Los roces coplanares y cruces de menos de 1 mm se excluyen de la comprobación de fachadas. Se registran por separado bases en pavimento, alcorques, madera baja y copas. Una base lateral puede ocupar pavimento y permitir el paso. La prueba de ejes revisa cada segmento peatonal cartografiado fuera de puentes. La ferroviaria usa los ejes de Melbourne, con toda la copa proyectada. Esto no certifica pendientes, accesibilidad en terreno, navegación dinámica ni anchos de veredas sin eje. No se repite la simulación de 18.956 poses del equipo de tráfico.
* El ensayo de paso mide los tramos modificados. El grafo debe mantener todas las aristas para coches sin cambio. Godot 4.5.1 Forward+ con llvmpipe sirve para verificar geometría y comparar imágenes. No se mide rendimiento de GPU.

## Comparación con cámaras fijas

| Vista | 1a29a83 | Con paso lateral |
| --- | --- | --- |
| ground-near | ![Antes](tree-access-59/before-ground-near.jpg) | ![Después](tree-access-59/after-ground-near.jpg) |
| ground-far | ![Antes](tree-access-59/before-ground-far.jpg) | ![Después](tree-access-59/after-ground-far.jpg) |
| aerial-near | ![Antes](tree-access-59/before-aerial-near.jpg) | ![Después](tree-access-59/after-aerial-near.jpg) |
| aerial-far | ![Antes](tree-access-59/before-aerial-far.jpg) | ![Después](tree-access-59/after-aerial-far.jpg) |

## Reproducción

Usar el entorno del proyecto con la CLI instalada, Godot 4.5.1 en PATH y un servidor gráfico. FCL solo se necesita en la auditoría. Las fuentes en línea cambian, por lo que hay que reutilizar la misma caché en ambos commits. Los identificadores esperados de Singapur corresponden a este recorte. Ver [origen de las entradas](regional-trees-review.md).

```bash
python -m pip install python-fcl==0.7.0.11
python -m pytest tests/test_tree_passages.py tests/test_tree_buildings.py
python examples/regional_trees.py /tmp/inputs /tmp/prepare --inventory
python examples/regional_inventory.py /tmp/inputs /tmp/prepare --inventory
git worktree add --detach /tmp/base59 1a29a83
script="$PWD/examples/tree_access_export.sh"
(cd /tmp/base59 && PYTHONPATH="$PWD" bash "$script" /tmp/inputs /tmp/before59)
PYTHONPATH="$PWD" bash "$script" /tmp/inputs /tmp/after59
bash examples/tree_access_audit.sh /tmp/inputs /tmp/before59 /tmp/after59
```

Para exportar también con tráfico, ejecutar las dos exportaciones con `export TRAFFIC_FLAG=--traffic` en carpetas nuevas.

## Evidencia de QA

Los [hashes de entrada](tree-access-59/inputs.sha256) identifican los recortes. El [registro geométrico](tree-access-59/audit.txt) incluye conteos por superficie, distancias y anchos. La exportación adicional en Padang con `--traffic` mantiene los 22 vehículos, posiciones y rutas del archivo de referencia, sin cruces de caras en la pose exportada. Se conservan posición, altura, tipo y evidencia de las 49 entradas previas de vegetación en Padang con CSV y de las 386 de Melbourne con CSV.

En Melbourne permanecen excluidos 1546377 y 1808997 por falta de desvío verificable sobre el paseo y 1040177 por ancho insuficiente. Siguen presentes dos avisos de calidad ajenos al arbolado, iguales a la referencia. Un edificio [24964134](https://www.openstreetmap.org/way/24964134) cubre unos 53 m² de vereda en Plaza de Armas, Santiago. Otro [131724920](https://www.openstreetmap.org/way/131724920) cubre unos 4 m² de calzada en Melbourne. Santiago se comprobó con OSM, sin inventario municipal en esta muestra.
