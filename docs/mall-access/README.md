# Accesos de centros comerciales

[Nueva comparación con barrios completos, referencias y vistas a nivel de calle](../mall-district/README.md). Las vistas siguientes corresponden a la primera iteración.

La entrada se coloca sobre el perímetro registrado en OpenStreetMap. Antes se elegía un único paño por cercanía a la calle o por longitud. Ese criterio sigue disponible si faltan nodos utilizables. La altura, las alas, los patios y el estacionamiento de cubierta siguen el flujo de edificios de Map Generator.

## Comparación sobre huellas reales

Cada fila muestra la misma cámara de Blender a 720 × 405, con la misma luz y los mismos datos de entrada. Son reconstrucciones parciales generadas con la CLI. Se aisló la huella principal con sus nodos y se usó suelo plano, sin calles, fotografías, torres anexas ni edificios vecinos. En los planos, el norte está arriba, el cuadrado naranja marca la estimación anterior y los círculos verdes indican nodos de acceso. La escala cambia entre sitios.

| Sitio y planta | Antes · 4f2475f | Con accesos OSM |
|---|---|---|
| [Mall Marina, Viña del Mar](https://www.openstreetmap.org/way/27633392) ![Marina](marina.svg) | ![Marina antes](marina-antes.jpg) | ![Marina después](marina-despues.jpg) |
| [Cenco Costanera, Santiago](https://www.openstreetmap.org/way/159707319) ![Costanera](costanera.svg) | ![Costanera antes](costanera-antes.jpg) | ![Costanera después](costanera-despues.jpg) |
| [Mall of America, Bloomington](https://www.openstreetmap.org/relation/2240382) ![America](america.svg) | ![America antes](america-antes.jpg) | ![America después](america-despues.jpg) |

Geometría © [colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Versiones de las entidades principales 15, 22 y 14 respectivamente.

- **Viña del Mar.** El [nodo 303505045](https://www.openstreetmap.org/node/303505045) queda a 134,79 m del punto anterior. El vidrio se pliega en el quiebre de la planta. Los cinco pisos registrados se traducen en 16,6 m estimados. La [vista del operador](https://www.mallmarina.cl/sobre-mall-marina/) muestra paños vidriados de varias alturas y locales de esquina. La imagen es del complejo y no permite identificar la puerta exacta.
- **Santiago.** Dos accesos públicos y tres accesos vehiculares distintos sobre la planta. Se excluyeron los tres vehiculares. Se conserva la altura etiquetada de 45 m. La [referencia exterior](https://www.diarioestrategia.cl/texto-diario/mostrar/5657743/utilidades-cenco-malls-crecen-559-tercer-trimestre) muestra una marquesina sobre puertas de vidrio. Las columnas y el rótulo no se deducen de los nodos.
- **Bloomington.** Once entradas en un multipolígono compuesto por cinco vías. El plano conserva los retranqueos y seis pisos dan 19,8 m estimados. La [vista pública del acceso](https://www.businessinsider.com/biggest-malls-in-us-mall-of-america-american-dream-2023-3) muestra vidrio reflectante y cartelería de gran altura. La aproximación se limita a la planta baja.

La máxima distancia entre los 14 nodos utilizados y el perímetro simplificado fue 0,10 m redondeada. Es una comprobación geométrica respecto del mapa, sin verificación topográfica. Las fotos enlazadas se consultaron como referencia visual, sin redistribuirlas ni incorporarlas a materiales.

## Integración y límites

- `mapgen/mall_access.py` hace una consulta adicional de nodos por mapa con candidatos, con caché de Overpass y recuperación desde la respuesta general. Solo se activa para `shop=mall` o `building=mall`. Los supermercados independientes quedan fuera. Con `buildings.iconic.malls` desactivado se omite el paso.
- Se verifica el exterior original (5 cm) y el simplificado (18 cm). Se prioriza `main`, se agrupan puertas a menos de 8 m y se consideran hasta 12 por búsqueda de perímetro. Se excluyen entradas de servicio, privadas, vehiculares y niveles explícitos distintos de cero. En cuerpos separados se busca la parte a nivel de calle coincidente con el exterior del conjunto. Un mismo nodo se asigna una vez.
- `scene.generate` registra los identificadores en `stats.iconic_buildings[].entrance_nodes` y los totales en `stats.building_details`. El ancho etiquetado se acota a 1,2–6 m. A falta de ancho se estiman 3,4 m. Se estiman el material del vidrio, la altura de las puertas y el vuelo de la marquesina. Se evita el vuelo si el nodo indica `covered=no` o si se cruza con otro cuerpo. Los paños con cambios bruscos de dirección pueden quedar incompletos.
- No se infieren puentes, colores, anuncios ni marcas a partir del nombre. Se conservan los sistemas existentes de rótulos, pasos elevados, estacionamientos y preferencias regionales. No se reconstruyeron automáticamente las elevaciones superiores ni se comprobaron los puentes o los logos de estos recortes. Los tres ejemplos de CLI aíslan los accesos. La distribución entre cuerpos se cubre con una prueba sintética.

## Coste y reproducción

Godot 4.7.2 en modo sin interfaz cargó los seis GLB mediante GLTFDocument. Se sumaron los índices de las mallas Buildings y Details. Los seis casos mantuvieron **7 superficies** entre ambas. Las primitivas GLB sirven como indicador de llamadas de dibujo por pasada. No se midieron llamadas de GPU ni FPS en SMS2 o Merval.

| Sitio | Entradas antes → ahora | Triángulos antes → ahora | Materiales del GLB | Primitivas del GLB |
|---|---:|---:|---:|---:|
| Marina | 1 → 1 | 7 905 → 7 763 | 22 → 22 | 60 → 60 |
| Costanera | 1 → 2 | 11 671 → 11 589 | 19 → 19 | 16 → 16 |
| America | 1 → 11 | 53 794 → 54 216 | 19 → 19 | 29 → 29 |

Cada acceso nuevo usa como máximo 60 triángulos y reutiliza Iconic, IconicGlass y BuildingTrim. Se retiran los bolardos y pilares genéricos del acceso antiguo. Con `--tiles 620` Costanera produjo cuatro baldosas con 61 059 triángulos totales en la vista próxima y 60 093 en LOD distante, incluido el terreno. La reducción es pequeña en este recorte aislado.

Desde la raíz del proyecto, con las dependencias instaladas, se puede repetir la comparación. Los XML se reutilizan entre ejecuciones. Si OSM cambia, las cifras y la posición de las cámaras respecto del edificio pueden variar.

```bash
python -m pytest -q tests/test_mall_access.py tests/test_iconic.py tests/test_architecture.py tests/test_frontages.py tests/test_typology.py
git worktree add --detach /tmp/mall-base 4f2475f6feef82054fc2ff6cf559b3e6af99fe47
script="$PWD/examples/mall_osm.py"
(cd /tmp/mall-base && PYTHONPATH=. python "$script" /tmp/antes /tmp/mallxml)
PYTHONPATH=. python examples/mall_osm.py /tmp/despues /tmp/mallxml
PYTHONPATH=. python examples/mall_plan.py /tmp/despues
blender -b -t 4 -P examples/mall_render.py -- /tmp/antes
blender -b -t 4 -P examples/mall_render.py -- /tmp/despues
godot --headless --script examples/mall_check.gd -- /tmp/antes/*.glb /tmp/despues/*.glb
```
