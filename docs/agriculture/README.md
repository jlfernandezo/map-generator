# Parcelas e invernaderos
[Verificación de tono de cubiertas y continuidad del peral sobre #52 y #55](revision/verification/README.md)

[Segunda revisión sobre #52 con 14 escenarios, ortofotos y control de densidad](revision/README.md). Esta página conserva la primera comparación con main.


El modo de suelo predeterminado (`tiled`) distingue pradera, terreno agrícola genérico, huerto, viña,
surcos, arado y área de horticultura protegida. Solo una huella `building` o `building:part` con valor
`greenhouse` o `polytunnel` levanta un invernadero. Se conserva el modo de suelo fotográfico o de catálogo
si se eligió uno de ellos. `--no-buildings` omite las estructuras.

```sh
mapgen generate -32.981236 -71.300859 --radius 160 -o huerto.glb
mapgen generate 52.0068 4.3045 --radius 160 --agriculture nl.json -o cubiertas.glb
```

### Datos, alcance y contrato

- OSM aporta los polígonos y etiquetas. Una parcela `farmland` sin más datos se queda genérica. Los valores
  de `crop` y `trees` se transcriben solo si existen. El patrón en filas se activa con `rows=yes`,
  `row_spacing` o algunas etiquetas de cultivos habitualmente en filas. `state=ploughed` o
  `surface=ploughed|plowed` activa el relieve arado. No se deduce la cosecha a partir del mes.
- Para complementar OSM, `--agriculture` recibe un GeoJSON FeatureCollection WGS84 con `source` y
  `license` en la raíz. Cada Polygon o MultiPolygon debe llevar en properties un `landuse` de
  `farmland`, `meadow`, `orchard`, `vineyard` o `greenhouse_horticulture`. Pueden añadirse `year`,
  `crop`, `row_direction` (grados desde el norte), `row_spacing` y `crop_height` (metros).
  [brp.py](brp.py) muestra una conversión local. No se consultan catastros automáticamente.
- Se acepta un objeto opcional `ortho` con `source`, `license`, `file` (imagen RGB contigua al JSON,
  norte arriba) y `bbox` [oeste, sur, este, norte]. Se toma la mediana de muestras interiores para el
  color. Si la resolución de trabajo es de 55 cm/píxel o mejor, en las huellas de invernadero se busca
  periodicidad de 3 a 12 m en los dos ejes principales. Se requieren cinco repeticiones, contraste y
  una dirección dominante. Puede medir líneas de ventilación. El módulo se ajusta para cerrar la huella.
  Tienen prioridad las etiquetas explícitas de orientación y ancho. Sin señal se usa el eje largo y un
  módulo aproximado de 6,4 m, o 7,5 m para túneles. `roof:shape=flat|round|barrel`, `roof:height`,
  `height`, `roof:direction`, `bay_width` y material de vidrio permiten corregir el modelo.
  La cubierta queda en `unknown` sin material explícito. El tono procede de la mediana interior
  de la ortofoto cuando la señal es suficiente. `ortho.year` opcional corresponde a la campaña.
  La pantalla interior queda sin determinar. Altura, módulos y marcos son aproximados sin medidas.
  No se inventan túneles individuales dentro de un área agregada.
- Solo se admiten declaraciones CC0-1.0, PDM-1.0, CC-BY-4.0 u ODbL-1.0. Comprobar procedencia,
  atribución y obligaciones de redistribución antes de importar. El código verifica la declaración,
  no puede acreditar derechos. Se propagan las fuentes utilizadas al GLB y al JSON.
- Las huellas tienen prioridad sobre parcelas locales y estas sobre el suelo OSM. En igualdad de
  fuente manda el polígono menor. Se recortan agua, transporte, construcciones y otras superficies
  reservadas. El suelo se apoya en los triángulos del relieve a 4,6 cm para evitar superposición visual.
  El invernadero tiene cubierta nivelada y arranques ajustados al suelo. Las pendientes extremas
  requieren inspección. La estación de una fecha explícita ajusta tonos fuera de los trópicos cuando
  falta color observado. No se supone especie, fenología ni edad.
- La capa agrícola es dueña de `Crop_orchard*` dentro de sus polígonos recortados. Las capas de árboles
  pueden consultar `agriculture.classify(tags) == "orchard"` para evitar duplicar plantación
  sintética. Agricultura recibe los troncos ya colocados y reserva un metro alrededor de cada uno
  antes de colocar copas en el huerto. No se tocan sus objetos, individuos cartografiados ni su generador global. Posiciones
  locales en metros este/norte/arriba. `stats.agriculture` lista procedencia, referencia, área visible,
  centroide, orientación y aproximaciones. Un centroide puede caer en un hueco.
- LOD estático según distancia al ferrocarril o, en su ausencia, al centro (65 m, 120 m en ultra).
  Las instancias distantes usan menos caras. Presupuesto por generación de 4.000 copias, 8.000 en high,
  12.000 en ultra y ninguna en low. Si la superficie de un huerto excede la capacidad restante,
  las hileras lejanas pasan a malla continua con otro límite igual de segmentos. Si tampoco caben
  las copas cercanas se simplifica la parcela completa. Hasta 3.500 segmentos de caballón cercanos. Cuando el presupuesto
  se agota queda el suelo PBR. `--instancing` usa el mecanismo EXT_mesh_gpu_instancing del proyecto.
  La prueba normal utiliza las copias horneadas compatibles con el importador estándar de Godot.

## Comparación con c0a1646

Cada lámina tiene **antes arriba, después abajo**, cámara a altura de cabina a la izquierda y aérea
al norte a la derecha. Escenas de 320 × 320 m. Cámara fija a 3 m sobre el datum local, no una medición
de la altura de una locomotora. En Países Bajos se mira desde una carretera. En Chile y Liechtenstein
el origen se eligió sobre el eje ferroviario de OSM. Fecha de simulación fijada al 1 de julio de 2025,
sin afirmar que las fuentes sean simultáneas.

### Chile · [huerto 257136769 junto a la vía](https://www.openstreetmap.org/way/257136769)

Se distinguen 10.709,90 m² de huerto (445 copas ilustrativas) y 67.302,55 m² agrícolas sin especie.
La barrera y el poste ocultan parte del primer plano. No se ha medido la separación real de las copas.

![Chile, huerto junto a la vía](cl.jpg)

### Países Bajos · [Westland](https://www.openstreetmap.org/way/267820488)

Seis huellas recortadas ocupan 65.063,34 m². En tres se detectó trama en la
[ortofoto de Beeldmateriaal.nl, 2025](https://service.pdok.nl/hwh/luchtfotorgb/wms/v1_0?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap&LAYERS=2025_ortho25&STYLES=&SRS=EPSG:4326&BBOX=4.30215,52.00536,4.30685,52.00824&WIDTH=1280&HEIGHT=1280&FORMAT=image/jpeg).
La vía diagonal y los grupos de cubiertas se reconocen en ambas vistas aéreas. La foto muestra cambios
de opacidad y paños blancos más marcados. Los 8.051,19 m² restantes de horticultura protegida sin
huella quedan como suelo. Del polígono BRP de 3.250,87 m² solo quedan visibles 94,39 m² tras los recortes.

![Westland, invernaderos](nl.jpg)

### Liechtenstein · [parcela 481455418](https://www.openstreetmap.org/way/481455418)

Caso ciego respecto a cultivo, color y elevación. Con geometría OSM y terreno plano se conservan
54.948,17 m² de terreno genérico y 1.404,50 m² de pradera. No se generaron filas ni especies.

![Liechtenstein, sin datos complementarios](li.jpg)

### Coste observado

Godot 4.5.1 estable, Forward+, Vulkan llvmpipe, 960 × 540. Llamadas de dibujo de toda la escena
por fotograma, incluida la iluminación. CPU de generación (usuario + sistema) y RSS máximo
del proceso de CLI en Linux. Una ejecución por modelo, con carga compartida. Son muestras,
no una prueba de FPS ni de memoria en GPU dedicada.

| Lugar | Triángulos antes → después | Dibujo cabina | Dibujo aérea | RSS KiB | CPU s | GLB MB |
|---|---:|---:|---:|---:|---:|---:|
| Chile | 58.385 → 98.724 | 103 → 133 | 99 → 121 | 117.912 → 120.568 | 5,90 → 5,74 | 3,66 → 5,03 |
| Países Bajos | 131.270 → 152.942 | 355 → 324 | 598 → 527 | 256.120 → 241.072 | 29,15 → 24,98 | 11,48 → 13,17 |
| Liechtenstein | 134.040 → 142.686 | 509 → 519 | 535 → 545 | 256.548 → 257.080 | 24,96 → 25,27 | 13,10 → 13,44 |

[Auditoría por clase y parcela](audit.json). [check.py](check.py) vuelve a leer el GLB y proyecta los
triángulos de suelo y cubiertas sobre el plano. El exceso máximo fuera de la unión de polígonos fuente
de una clase fue 0,00121 m² por redondeo de coordenadas. Se comprueba área contra el informe con tolerancia
de 0,1 m². Esto comprueba la exportación, no la precisión geográfica absoluta. Los ejemplos reales no
cubren viñas, túneles curvos, arado ni cultivos en surcos. Esas clases se prueban con geometría sintética.

### Fuentes y reproducción

- © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL 1.0.
  Extractos [Geofabrik](https://download.geofabrik.de/). Entradas filtradas a líneas y polígonos,
  sin puntos ni consultas auxiliares. La caché reproduce una entrada parcial de Overpass.
- [RVO BRP 2025 vía PDOK](https://api.pdok.nl/rvo/gewaspercelen/ogc/v1/collections?f=json),
  Public Domain Mark 1.0. [Beeldmateriaal.nl vía PDOK](https://www.nationaalgeoregister.nl/geonetwork/srv/api/records/7b424340-25c5-4c95-8dbf-bf1d87888566/formatters/xml),
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Se extrajeron tonos y periodicidad.
- [Terrain Tiles de Mapzen](https://registry.opendata.aws/terrain-tiles/), con
  [atribución por fuente](https://github.com/tilezen/joerd/blob/master/docs/attribution.md).
  Europe terrain data produced using Copernicus data and information funded by the European Union –
  EU-DEM layers. Global GMTED2010 and SRTM terrain data courtesy of the U.S. Geological Survey.
  Global ETOPO1 terrain data U.S. National Oceanic and Atmospheric Administration.

Desde un directorio de trabajo independiente, con mapgen instalado, Osmium Tool, curl y Git,
definir ROOT como ruta absoluta del checkout. Los servicios actualizan sus datos. El archivo
[inputs.sha256](inputs.sha256) identifica los originales de esta prueba. La respuesta BRP incluye
una marca temporal y puede cambiar de hash incluso para las mismas parcelas.

```sh
QA="$ROOT/docs/agriculture"
git -C "$ROOT" worktree add --detach "$PWD/base" c0a1646
curl -fsSL https://download.geofabrik.de/south-america/chile-latest.osm.pbf -o chile.pbf
curl -fsSL https://download.geofabrik.de/europe/netherlands/zuid-holland-latest.osm.pbf -o zuid-holland.pbf
curl -fsSL https://download.geofabrik.de/europe/liechtenstein-latest.osm.pbf -o liechtenstein.pbf
osmium extract -b -71.36,-33.1,-71.14,-32.92 chile.pbf -o cl.osm.pbf
osmium extract -b 4.17,51.95,4.32,52.04 zuid-holland.pbf -o nl.osm.pbf
osmium extract -b 9.46,47.1,9.57,47.24 liechtenstein.pbf -o li.osm.pbf
curl -fsSL 'https://api.pdok.nl/rvo/gewaspercelen/ogc/v1/collections/brpgewas/items?bbox=4.29,52.001,4.31,52.015&f=json&limit=100' -o brp
curl -fsSL 'https://service.pdok.nl/hwh/luchtfotorgb/wms/v1_0?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap&LAYERS=2025_ortho25&STYLES=&SRS=EPSG:4326&BBOX=4.30215,52.00536,4.30685,52.00824&WIDTH=1280&HEIGHT=1280&FORMAT=image/jpeg' -o nl.jpg
python "$QA/brp.py"
for point in 'cl -32.981236 -71.300859' 'nl 52.0068 4.3045' 'li 47.165236 9.500579'
do
  set -- $point
  osmium export "$1.osm.pbf" -a id,type -f geojsonseq -o "$1.seq"
  PYTHONPATH="$PWD/base" python "$QA/cache.py" "$@"
  flags="--radius 160 --offline --cache-dir $1-cache --no-download-textures --date 2025-07-01"
  if [ "$1" = li ]; then flags="$flags --flat"; fi
  PYTHONPATH="$PWD/base" mapgen generate "$2" "$3" $flags -o "${1}before.glb"
  if [ "$1" = nl ]; then flags="$flags --agriculture nl.json"; fi
  PYTHONPATH="$ROOT" mapgen generate "$2" "$3" $flags -o "${1}after.glb"
done
PYTHONPATH="$ROOT" python "$QA/check.py" clafter liafter nlafter
echo 'config_version=5' > project.godot
godot --rendering-method forward_plus --resolution 960x540 --script "$QA/render.gd" -- \
  "$PWD/clbefore" "$PWD/clafter" "$PWD/nlbefore" "$PWD/nlafter" "$PWD/libefore" "$PWD/liafter"
```

El coste de CPU y RSS se recogió con `resource.getrusage(resource.RUSAGE_CHILDREN)` en un proceso
Python nuevo por comando. Los triángulos salen de `stats.triangles` del JSON y las llamadas del
monitor `RENDER_TOTAL_DRAW_CALLS_IN_FRAME` tras tres fotogramas.

### Integración con el inventario regional

Las parcelas GeoJSON se leen antes de estimar árboles. Dentro de un huerto se conservan
los troncos observados y se excluye el relleno. El suelo de la parcela sigue siendo continuo.
Las hileras simplificadas reservan un metro y los centros de las copas individuales se separan
al menos tres metros de cada tronco después de la variación de posición, antes del reparto
por nivel de detalle. El recuento de instancias ya descuenta las exclusiones.
