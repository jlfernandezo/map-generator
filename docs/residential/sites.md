# Conjuntos residenciales a escala de calle

**Antes a la izquierda, después a la derecha.** Son simulaciones del mismo recorte OSM de 250 × 250 m con terreno Mapzen. La cámara de calle está 1,64 m sobre la superficie. Cada par usa la misma posición, focal, iluminación y tamaño de 960 × 620 por vista. Las referencias reales se enlazan bajo cada lugar, sin incorporar sus píxeles en el GLB. Para contrastar las fotos al lado de las vistas, abrir [comparison.html](comparison.html) en una copia local de la carpeta. El selector de archivos no sube la foto.

La comparación usa la revisión previa del PR, `84b353c`, con las mismas observaciones de torre y sin reclasificar los dos anexos de Marsella. Así se comparan las nuevas geometrías con la generación anterior del mismo conjunto. Las vistas reales tienen perspectivas aproximadas. No se dispone de extrínsecos ni de una calibración de cámara.

## Providencia · Torres de Tajamar

[Plaza real desde el interior](https://www.portalinmobiliario.com/MLC-3391715294-providencia2-dormitorios2-banos-_JM) · [Conjunto desde arriba](https://intranet.pogmacva.com/es/obras/85883) · [Plano y distribución de usos](https://wiki.ead.pucv.cl/Conjunto_Residencial_Torres_de_Tajamar_/_Providencia) · [Fachadas C y D](https://commons.wikimedia.org/wiki/File:Torres_de_Tajamar_-_Torres_C_y_D.jpg)

![Plaza de Tajamar desde el interior, antes y después](chile-walk.jpg)
![Torres y calles de Providencia, antes y después](chile-air.jpg)

Las cuatro plantas y sus giros proceden de las vías [25107311](https://www.openstreetmap.org/way/25107311), [25107309](https://www.openstreetmap.org/way/25107309), [25107300](https://www.openstreetmap.org/way/25107300) y [25107317](https://www.openstreetmap.org/way/25107317). Se mantienen los 28, 10, 19 y 15 niveles de OSM. La [identificación por letra de otra foto](https://commons.wikimedia.org/wiki/File:Torres_de_Tajamar_20171120_fRF02.jpg) difiere de OSM. Se prioriza la huella. La asociación de la torre más alta del par C/D a 25107300 sigue siendo una interpretación.

La foto aporta un tono neutro para la torre de 19 pisos. Las galerías porticadas, cierres parciales, casetas altas y cuatro toldos frente al cuerpo de diez pisos se interpretan a partir de las imágenes. Los toldos se sitúan por la orientación del frente hacia la plaza y se comprueban contra edificios y ejes de circulación. Distancias, mesas, jardineras y puertas se estiman. El pavimento sigue el relieve aproximado, sin modelar la sección constructiva de la plataforma ni los estacionamientos subterráneos. La cámara aérea no coincide con el azimut de la foto histórica.

## Berlín · Corbusierhaus

[Perspectiva desde el estacionamiento y pilotos, Federico Covre](https://divisare.com/projects/336972-le-corbusier-federico-covre-corbusierhaus) · [Fachada y pilares](https://www.denkmalschutz.de/denkmal/corbusierhaus.html) · [Vista elevada del lado opuesto](https://denkmaltag.berlin.de/denkmal/?id=6301) · [Historia y medidas](https://www.corbusierhaus-berlin.org/english/history.html)

![Estacionamiento y vestíbulo, antes y después](berlin-walk.jpg)
![Altura de las alas y relación con el parque, antes y después](berlin-air.jpg)

La [vía 8080757](https://www.openstreetmap.org/way/8080757) da 52,94 m. Se usan las 17 plantas de la asociación frente a 19 de OSM. Las alas [266772106](https://www.openstreetmap.org/way/266772106) y [966118870](https://www.openstreetmap.org/way/966118870) permanecen bajas. La cámara mira por el pasillo de [estacionamiento 236479608](https://www.openstreetmap.org/way/236479608). El acceso cartografiado al norte y el vestíbulo vidriado del eje central son distintos. El segundo se ajustó por foto y se comprueba contra las calles. Se estiman los 34 apoyos, sus dimensiones, el remate y la modulación. La muestra parcial de la cara oeste da 37 paneles de color asignados. No reproduce las dobles alturas, el dibujo diagonal de las barandas ni todos los corredores.

## Marsella · Cité Radieuse

[Acceso bajo cubierta, Kathrin Kluth](https://www.kathrin-kluth.de/la-cite-radieuse-le-corbusier-in-marseille) · [Perspectiva elevada, Denis Esakov](https://archeyes.com/es/la-unite-dhabitation-de-marsella-de-le-corbusier-redefiniendo-la-vida-urbana/) · [Cubierta y entorno](https://www.domusweb.it/en/architecture/gallery/2023/10/03/macro-architectures-or-micro-cities-lights-and-shadows-of-high-density-housing.html) · [Ficha DOCOMOMO](https://www.docomomo.fr/sites/default/files/2018-10/unite-habitation-marseille.pdf)

![Planta libre y acceso cubierto, antes y después](marseille-walk.jpg)
![Núcleo, calle interior y terraza, antes y después](marseille-air.jpg)

Se usan los 56 m de la [vía 5051212](https://www.openstreetmap.org/way/5051212), módulo documentado de 3,66 m y 18 niveles aproximados. La comparación permite contrastar la banda oscura de servicios y el núcleo vertical con la vista elevada. Se conservan la [cubierta 359360781](https://www.openstreetmap.org/way/359360781) y el [anexo 154572440](https://www.openstreetmap.org/way/154572440). Este último, etiquetado como puente, se interpreta como vestíbulo bajo la cubierta por el nodo de entrada y las fotos. Las alturas de ambos se estiman. El paso abierto se apoya sobre 32 pilares estimados. Las ventilaciones y la bóveda son aproximaciones. Persisten diferencias en la extensión del testero ciego, el perfil del alero, las escaleras, la densidad del arbolado y la distribución de las logias.

## Qué se automatiza

1. El flujo de [observaciones](../../mapgen/residential_observations.py) recibe un registro de la vía y una foto local con [metadatos de correspondencia](../../examples/residential_sources.json). Verifica tipo, identificador y punto de control dentro del polígono antes de leer la foto. Se indican manualmente el archivo, el cuadrilátero de la fachada en fracciones de imagen, su azimut, filas, columnas y el tramo visible. No se reconoce automáticamente la identidad del sujeto a partir de los píxeles.
2. La herramienta remuestrea cada celda, estima el color de fondo a partir de muestras neutras, separa paneles cromáticos y genera las [reglas numéricas](../../examples/residential.json). El módulo interpreta la matriz de abajo hacia arriba sobre el ancho proyectado del frente completo. Un corte por medianero no reinicia el patrón. Una muestra puede confundir vidrio, sombra o vegetación con pintura. Los puntos de la matriz indican falta de señal cromática. Por sí solos no prueban que exista un vano.
3. Las reglas de geometría observada codifican interpretaciones humanas. `mapgen:pilotis` y `mapgen:pier_spacing` indican altura y paso aproximado en metros. `mapgen:arcade` indica profundidad de la galería y `mapgen:penthouse` altura del remate. `mapgen:terrace` recibe azimut, número de toldos y distancia en metros. `mapgen:glazed_hall` y `mapgen:vertical_core` usan azimut, posición relativa y ancho en metros, con altura adicional para el núcleo. `mapgen:service_band` recibe azimut, planta inicial sobre la planta libre y dos fracciones de frente. `mapgen:roof_stacks` activa una o dos ventilaciones con sala abovedada. `mapgen:residential_annex` identifica el vestíbulo o el pórtico en su propia huella.
4. El motor selecciona accesos por nodo OSM cercano o, en su ausencia, estima una posición con los caminos. El contador de accesos cartografiados incluye proyecciones de hasta 10 m desde el anexo hacia la planta libre. Comprueba obstáculos para conectar senderos, colocar maceteros y proteger la circulación. Se mantienen los módulos comunes de árboles, suelo, mobiliario, red vial, peatones y estacionamientos. No se validaron lindes catastrales privadas. Sin datos de fachada se mantienen las variantes estimadas del motor.
5. El GLB incluye soportes en la capa de edificios para conservarlos con colisión y en el LOD lejano. Las barandas, toldos y demás adornos se agrupan en la capa de detalle. La planta libre no recibe el oclusor macizo de Godot.

## Repetición

Con las dependencias del proyecto, Blender y Godot instalados, desde la raíz del repositorio en Bash. El ejemplo conserva el XML de la API de OSM para ambos recorridos y adapta el transporte de Overpass. Añade el país de cada recorte, recupera relieve de Mapzen y deja sin conexión los servicios secundarios. No comprueba el servicio Overpass en vivo ni la interfaz gráfica. OSM y el relieve pueden cambiar en futuras descargas.

```bash
git worktree add --detach /tmp/resbefore 84b353c
PYTHONPATH=/tmp/resbefore python examples/residential_sites.py /tmp/grounds before
PYTHONPATH=. python examples/residential_sites.py /tmp/grounds final
blender -b -t 4 -P examples/residential_views.py -- /tmp/grounds before
blender -b -t 4 -P examples/residential_views.py -- /tmp/grounds final
python examples/residential_metrics.py /tmp/grounds/*-{before,final}.glb
python -m pytest -q tests/test_residential*.py tests/test_architecture.py tests/test_tipos_fachada.py tests/test_volumes.py tests/test_muros_continuos.py tests/test_realismo.py::test_scene_facade_details_can_be_switched_off tests/test_realismo.py::test_godot_import_turns_off_lod_for_foliage_and_soft_ground_only
mkdir -p /tmp/grgodot
echo 'config_version=5' > /tmp/grgodot/project.godot
cp examples/residential_{verify,runtime}.gd /tmp/grounds/*-{before,final}.glb* /tmp/grgodot/
cd /tmp/grgodot
godot --headless --editor --import
godot --headless -s residential_verify.gd -- *.glb
godot --headless -s residential_runtime.gd -- /tmp/grgodot/*.glb
```

Las reglas ya calculadas permiten reproducir los ejemplos sin fotos. Para volver a medir con copias locales autorizadas usar `PYTHONPATH=. python examples/residential_measure.py /tmp/grounds DIRECTORIO_DE_FOTOS /tmp/medidas.json`. El archivo de fuentes especifica los nombres locales y los recortes. Para usar los propios datos, llamar a `observe(element, spec, path)` e incorporar el resultado a `tags` de la vía correspondiente. En producción, por ejemplo, `mapgen generate 52.51022715 13.24388555 -r 125 --rules examples/residential.json --parked-cars --pedestrians -o output/berlin.glb`.

Geometría © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Relieve de [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/). Las personas, autos, ventanas y el paisaje de los renders son simulados.

## Coste de los seis GLB de referencia

Medición de los pares tras corregir los anexos y antes de la prueba sin reglas locales. Se cuentan los índices de las primitivas exportadas. Godot 4.7.2 importó e instanció cada escena en modo headless y también abrió los seis GLB directamente mediante `GLTFDocument`.

| Escena | Triángulos antes → después | Materiales | Primitivas | Superficies Godot | Árboles / autos / personas |
|---|---:|---:|---:|---:|---:|
| Providencia | 155.485 → 160.499 | 74 → 74 | 367 → 365 | 391 → 389 | 55 / 36 / 146 |
| Berlín | 572.444 → 573.735 | 55 → 55 | 272 → 273 | 270 → 271 | 598 / 63 / 13 |
| Marsella | 173.880 → 174.909 | 65 → 67 | 313 → 314 | 329 → 330 | 107 / 26 / 47 |

Los árboles y los vehículos son elementos del motor común. Las superficies aproximan el coste de dibujo. No se midieron draw calls de GPU, FPS, conducción, SMS2 ni Merval. La prueba de LOD comprueba la permanencia de los pilares y la retirada del detalle. El control automático terminó sin errores. Quedó un aviso de calle parcialmente tapada en [Rue Georges Moreau](https://www.openstreetmap.org/way/154573503), fuera de la torre, frente a dos avisos iniciales.
