# mapgen

*[English](README.md) · Español*

Eliges un punto del mapa y un radio, y mapgen arma un modelo 3D de ese lugar listo para Godot:
terreno con relieve, edificios, calles, agua y árboles, en un solo archivo `.glb`. Funciona en cualquier
lugar del mundo: los datos son abiertos y de cobertura global.

![Plaza de Armas de Santiago generada con mapgen y vista en Godot 4.5](docs/preview.jpg)

*Plaza de Armas de Santiago: 600 × 600 m generados con un solo comando, tal como se ven en Godot 4.5.*

## Primeros pasos

mapgen es un programa que corre en tu propio computador. Descarga los datos del lugar (OpenStreetMap,
relieve, imagen satelital) y escribe el modelo en una carpeta tuya. No hay que crear cuentas ni subir nada.

**1. Instálalo.** Elige una de estas dos formas:

- **Sin Python:** descarga `mapgen-windows-x64.zip` o `mapgen-linux-x64.tar.gz` desde la página de
  [versiones publicadas](https://github.com/jlfernandezo/map-generator/releases), descomprímelo y usa el
  programa `mapgen` que trae (en Windows, `mapgen.exe`).
- **Con Python 3.10 o superior:** en la carpeta de este proyecto, ejecuta `pip install .` (más detalles en
  [Instalación](#instalación)).

**2. Genera un lugar.** También hay dos formas:

- **Con un mapa, en el navegador.** Abre una terminal y ejecuta:

  ```bash
  mapgen serve
  ```

  Se abre el navegador con un mapa del mundo. Acércate al lugar y haz clic en él (o escribe su latitud y
  longitud en el panel), ajusta el radio y pulsa
  **Generar modelo**. Verás el avance y, al terminar, el modelo en 3D en la pestaña **Vista 3D**, con un
  botón para descargar el `.glb`. Los archivos quedan además en la carpeta `output/`, junto a donde
  ejecutaste el comando.

  La página la sirve mapgen desde tu propio equipo: la dirección que muestra la terminal
  (`http://localhost:8765`) solo funciona en ese computador y no publica nada en internet. Si el navegador
  no se abre solo, pega esa dirección en él. Deja la terminal abierta mientras uses el mapa y ciérrala, o
  pulsa Ctrl+C, al terminar.

- **Con un comando**, si ya sabes las coordenadas (latitud y longitud, como las copias de cualquier mapa):

  ```bash
  mapgen generate -33.4372 -70.6506 --radius 300 -o output/santiago.glb
  ```

  El progreso se muestra en la terminal y el modelo queda en `output/santiago.glb`.

**3. Ábrelo en Godot 4.** Copia el `.glb` y el `.glb.import` que va a su lado dentro de tu proyecto y
arrastra el `.glb` a una escena. El punto que elegiste queda en el origen y 1 unidad es 1 metro. Ver
[En Godot 4](#en-godot-4); si prefieres generar los mapas sin salir del editor, está el
[complemento para Godot](#complemento-para-godot).

Si algo no funciona, `mapgen doctor` revisa la instalación y la conexión con cada fuente de datos.

## Qué genera

| Capa | De dónde sale | Cómo queda |
|---|---|---|
| Terreno | Elevación abierta (Mapzen Terrain Tiles) | Malla con relieve, cortada en baldosas |
| Suelo | OpenStreetMap + imagen satelital como referencia | Texturas de catálogo (pasto, tierra, arena, roca, pavimento…) según el material de cada punto; sin árboles, autos ni sombras impresos |
| Imagen satelital | Esri World Imagery | No va en el modelo: solo se lee para saber qué suelo hay y de qué color son los techos |
| Edificios | OpenStreetMap + fotos de calle | Plantas extruidas a su altura; techo de catálogo (tejas, zinc, pizarra, tejuela, losa, paja, vidrio o plano) con el color que se ve desde arriba; fachadas con ventanas y, donde hay fotos, su color real |
| Edificios emblemáticos | OpenStreetMap + Wikidata + Wikimedia Commons | Iglesias, hospitales, universidades, centros comerciales, terminales y otros con fachada propia de su tipo, altura y color tomados de su ficha y su foto de referencia, y techos con forma |
| Aeropuertos y puertos | OpenStreetMap e imagen satelital | Pistas y calles de rodaje con demarcación; muelles elevados sobre el agua; barcos, contenedores y grúas pórtico |
| Calles | OpenStreetMap + [reglas](docs/reglas.md) | Calzada, veredas con solera y rebajes, pistas demarcadas, flechas de viraje, líneas de detención, pasos peatonales al estilo del país, ciclovías, pistas de bus, estacionamientos y bandejones |
| Ferrocarril | OpenStreetMap + reglas | Balasto, durmientes y dos rieles por vía a su trocha; tranvía a ras de la calzada; andenes con franja de seguridad; puentes y viaductos |
| Mobiliario | OpenStreetMap + reglas | Faroles, semáforos, bancas, paraderos, bolardos y señales (PARE, ceda el paso, velocidad máxima) |
| Agua y mar | OpenStreetMap | Mallas planas; el mar se aplana a nivel 0 |
| Edificios que faltan | Microsoft Global ML Building Footprints | Donde OSM no tiene un edificio, se usa su planta detectada en imágenes aéreas |
| Puentes y túneles | OpenStreetMap + relieve | Tablero elevado con rampas, barandas y pilares; pasos sobre nivel de varios pisos; bocas de túnel con rampa o escalera |
| Rejas, muros y setos | OpenStreetMap (`barrier=*`) | Siguen el terreno, con el alto etiquetado; dejan libre el paso de las calles |
| Árboles | OpenStreetMap + imagen satelital como referencia | Hoja ancha, coníferas y palmeras según la especie etiquetada; relleno de bosques y parques |

![A nivel de calle: tráfico, autos estacionados, peatones, veredas con baldosas y locales comerciales](docs/calles.jpg)

Junto al `.glb` se escribe un `.json` con el origen geográfico, el eje de cada calle (con pistas, sentido
y veredas, para `Path3D`, navegación o tráfico), la posición de cada árbol y de cada mueble urbano
(por ejemplo, para poner una luz en cada farol), las fotos de calle usadas como referencia y la lista de
edificios emblemáticos con su nombre, tipo, posición y enlaces a sus fotos. Trae además los
[datos para el juego](#datos-para-el-juego-grafo-de-calles-lugares-y-direcciones): lugares con nombre,
direcciones y nombres de calles, y, en un archivo `_grafo.json` aparte, el grafo de calles para que
autos y peatones encuentren su ruta.

## Instalación

### Con Python

Necesita Python 3.10 o superior. Conviene instalarlo dentro de un entorno virtual; desde la carpeta del
proyecto:

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate      # en Windows: .venv\Scripts\activate
```

```bash
pip install .
```

Eso instala el comando `mapgen` y sus bibliotecas (numpy, pillow, requests, shapely y mapbox-earcut).
Cada vez que abras una terminal nueva, activa el entorno (la segunda línea) antes de usar `mapgen`.

Para repartirlo a otras personas se puede armar un solo archivo instalable (`.whl`), que trae todo lo
que la herramienta necesita, incluida la interfaz web:

```bash
pip wheel --no-deps -w dist .
```

```bash
pip install dist/mapgen-*.whl     # en el otro equipo
```

La interfaz web no depende de ninguna CDN: Leaflet y three.js van dentro del paquete
(`mapgen/web/vendor/`). La red solo hace falta para los datos del mapa.

### Ejecutables para Windows y Linux (sin instalar Python)

Cada versión publicada trae dos paquetes listos para usar:

- `mapgen-windows-x64.zip` con `mapgen.exe`
- `mapgen-linux-x64.tar.gz` con `mapgen`

Es un solo archivo que ya contiene Python, las bibliotecas y la interfaz web. Se usa igual que el comando
instalado, desde una terminal abierta en la carpeta donde lo descomprimiste: `mapgen serve`,
`mapgen generate …`, `mapgen doctor` (en Windows, `.\mapgen.exe serve`; en Linux, `./mapgen serve`).
El paquete incluye además la carpeta `addons/` con el complemento de Godot y el mismo ejecutable en
`addons/mapgen/bin/`: al copiarla a tu proyecto, el panel de Godot genera mapas sin que haya Python en
el equipo.

Los arma el flujo [`.github/workflows/ejecutables.yml`](.github/workflows/ejecutables.yml) en un Windows
y un Linux reales (corre las pruebas, arma el ejecutable y lo prueba). Se publican al crear una etiqueta
`vX.Y.Z`; entre versiones quedan como artefactos de cada ejecución en la pestaña *Actions*. Para armar el
tuyo, en el sistema de destino:

```bash
pip install . pyinstaller
```

```bash
python packaging/build.py
```

### Comprobar la instalación

```bash
mapgen --version
```

```bash
mapgen doctor
```

`mapgen doctor` revisa la versión de Python, que estén las bibliotecas, que se pueda escribir en la
carpeta de caché y que responda cada servidor de datos (los espejos de Overpass, la elevación, la
imagen satelital, las fotos de calle y Wikidata). Muestra un renglón por revisión, con `OK` o `FALLA`
y el motivo:

```
  [OK   ] Python: 3.12.3
  [OK   ] Biblioteca numpy: 2.1.0
  [OK   ] Carpeta de caché (.mapgen-cache): se puede escribir
  [falla] OpenStreetMap (Overpass): overpass-api.de: el servidor no respondió a tiempo (no impide generar)
  [OK   ] Datos de OpenStreetMap: 3 de 4 espejos responden; se usarán los que responden
  [OK   ] Elevación: s3.amazonaws.com: responde
```

Termina con código distinto de cero solo si falla algo sin lo cual no se puede generar: Python, una
biblioteca, la caché o todos los espejos de OpenStreetMap a la vez. Los demás servidores son
opcionales (sin elevación el terreno sale plano, sin fotos las fachadas van sin color real) y se
marcan `falla` en minúscula. Con `--no-network` no prueba la red y con `--cache-dir` revisa otra carpeta.

## Uso

### Con mapa (interfaz web)

```bash
mapgen serve
```

Arranca la interfaz en tu equipo y abre el navegador en ella (ver [Primeros pasos](#primeros-pasos)).

1. **Mapa:** acércate al lugar y haz clic en él, o escribe su latitud y longitud; el cuadrado muestra lo
   que se va a generar.
2. Ajusta el radio y las opciones (autos, peatones, noche, suelo…).
3. **Generar modelo:** la barra muestra el avance. Un lugar nuevo tarda unos minutos; lo descargado
   queda en la caché y repetirlo es mucho más rápido.
4. **Vista 3D:** recorre el resultado y descarga el `.glb`. Los archivos quedan también en `output/`.

Opciones de `mapgen serve`: `--port` cambia el puerto (8765 por omisión), `--no-browser` no abre el
navegador, `--output-dir` elige la carpeta de salida y `--cache-dir` la de descargas. La interfaz solo
es visible desde tu equipo; `--host 0.0.0.0` la abre a los demás equipos de tu red, sin contraseña,
así que úsalo solo en una red de confianza.

### Por línea de comandos

```bash
mapgen generate LATITUD LONGITUD --radius METROS -o CARPETA/NOMBRE.glb
```

Por ejemplo, 300 m alrededor de la Plaza de Armas de Santiago, con autos, tráfico y peatones:

```bash
mapgen generate -33.4372 -70.6506 --radius 300 --parked-cars --traffic --pedestrians -o output/santiago.glb
```

Las coordenadas van en grados decimales, latitud primero (las que copias de cualquier mapa: al sur del
ecuador y al oeste de Greenwich son negativas). El mapa es un cuadrado de `2 × radio` de lado, centrado
en el punto. Opciones más usadas:

[Perfiles visuales, comparaciones y agua en Godot](docs/visual.es.md)

| Opción | Para qué | Por omisión |
|---|---|---|
| `--visual` | Detalle de vehículos, agua, puertos y mobiliario (`low`, `medium`, `high`, `ultra`) | Medio en la web y Godot. La CLI conserva las reglas si se omite |
| `--radius` | Radio en metros (20 a 5000) | 300 |
| `--resolution` | Metros por píxel de la textura del suelo | 0.3 |
| `--no-facade-details` | Fachadas planas, sin relieve, planta baja propia, cornisas ni balcones (archivos más livianos) | con detalle |
| `--no-urban-details` | Sin letreros con el nombre de los locales ni toldos | con ellos |
| `--parked-cars` | Autos estacionados donde OpenStreetMap dice que se estaciona (franjas en la calle y playas) | sin autos |
| `--traffic` | Autos, buses, camiones y furgones circulando por las pistas de las calles | calles vacías |
| `--pedestrians` | Peatones en veredas, cruces, paraderos, plazas y andenes, más donde hay comercio y estaciones | sin peatones |
| `--no-power-lines` | Sin postes, torres ni cables de las líneas eléctricas | con ellos |
| `--ground` | `tiled`: materiales que se repiten, nítidos de cerca. `catalog`: una imagen pintada por baldosa. `satellite`: la foto satelital pegada | `tiled` |
| `--textures` | Carpeta con tus propias texturas (`grass.jpg`, `grass_normal.jpg`, `grass_orm.jpg`…) | — |
| `--texture-size` | Lado en píxeles de cada textura de material | 1024 |
| `--no-download-textures` | No bajar texturas: usar solo las tuyas y las que trae la herramienta | no |
| `--terrain-step` | Tamaño de celda del terreno, en metros | 4 |
| `--chunk-size` | Lado de cada baldosa de terreno, en metros | 512 |
| `--flat` | Terreno plano | no |
| `--flatten-window`, `--flatten-slope` | Qué subidas y bajadas se consideran falsas y se aplanan | 200 m y 5° |
| `--no-buildings`, `--no-roads`, `--no-water`, `--no-trees`, `--no-furniture`, `--no-barriers` | Quitar una capa | — |
| `--no-front-yards` | Sin antejardines, rejas de las casas ni muros medianeros | con antejardines |
| `--no-rails` | Sin vías, andenes ni viaductos ferroviarios; su franja queda libre igual (para poner los propios, por ejemplo los de un simulador de trenes) | con ferrocarril |
| `--no-level-water` | No emparejar el agua (lagos y mar planos, ríos que solo bajan) | se empareja |
| `--climate` | Clima con que se elige la vegetación y el techo de las casas (`auto`, `temperate`, `arid_hot`…) | `auto` |
| `--fecha` | Fecha (`AAAA-MM-DD`) para la estación del follaje: caducos sin hojas en invierno y amarillos en otoño, según el hemisferio | el mes de `--mes`; sin ninguno, todos con hojas |
| `--mes`, `--sin-nubes`, `--sin-bruma` | Mes del año (1–12) para las nubes, la bruma y el sol; quitar las nubes o la bruma del cielo que el mapa le pasa a Godot y al visor | promedio del año, con ambas |
| `--no-roof-details` | Sin pretiles, equipos de techo, vitrinas ni balizas | con detalles |
| `--night-lights` | Luces de farol dentro del modelo, y faroles, ventanas, vitrinas y edificios emblemáticos que brillan | no |
| `--light-temperature` | Color de los faroles, en Kelvin (2000 sodio … 5500 frío) | 3000 |
| `--rules` | Archivo JSON con tus reglas de calles | reglas incluidas |
| `--models` | Carpeta con tus propios modelos `.glb` | modelos incluidos |
| `--no-photos` | No usar fotos de calle para el color de fachadas | — |
| `--no-ml-buildings` | No completar los edificios que faltan en OSM con el catálogo de huellas | — |
| `--no-landmarks` | No tratar distinto a los edificios emblemáticos ni consultar Wikidata | — |
| `--save-references` | Guardar la foto de referencia de cada edificio emblemático en `<nombre>_referencias/` | — |
| `--mapillary-token` | Sumar las fotos de Mapillary | solo Panoramax |
| `--instancing` | Árboles y mobiliario como copias de un modelo (`EXT_mesh_gpu_instancing`); en Godot requiere el complemento. Achica mucho el archivo donde hay bosque | mallas fundidas |
| `--copy-triangles` | Tope de triángulos para las copias fundidas de árboles y mobiliario; sobre él sus modelos se simplifican (0 = nunca) | 500000 |
| `--no-compact` | Guardar las mallas sin compactar, todo en 32 bits | compactas |
| `--tiles METROS` | Mapa en partes: una carpeta con un `.glb` por baldosa de ese lado, texturas compartidas y `tiles.json` | un solo `.glb` |
| `--no-tiles-lod` | Con `--tiles`, no escribir la versión liviana de cada baldosa | se escribe |
| `--no-collision` | No generar colisiones en Godot | — |
| `--no-graph` | No escribir el grafo de calles (`<nombre>_grafo.json`) | — |
| `--no-places` | No incluir lugares con nombre, direcciones ni nombres de calles en el `.json` | — |
| `--offline` | No usar la red: solo lo que ya está en la caché | — |
| `--imagery-url` | Otro proveedor de imagen, como plantilla `{z}/{x}/{y}` | Esri |

`mapgen generate --help` muestra todas. Las descargas se guardan en `.mapgen-cache/`, así que repetir
un lugar es casi instantáneo.

Para generar solo una franja a lo largo de una línea (el trazado de un metro o un tren) en vez de un
cuadrado, ver [Modo corredor](#modo-corredor-solo-una-franja-a-lo-largo-de-una-línea). Para
agrandar después un mapa por partes, ver [Agrandar un mapa](#agrandar-un-mapa-hacia-los-puntos-cardinales).

## Reglas de calles

Cada vía de OpenStreetMap se convierte en calzada, veredas, demarcación y mobiliario según reglas por
tipo de vía. Las etiquetas de OSM mandan cuando existen (`lanes`, `width`, `sidewalk`, `oneway`); las
reglas son lo que se asume cuando faltan. Para cambiarlas:

```bash
mapgen rules > mis-reglas.json
```

```bash
mapgen generate -33.4485 -70.5720 --rules mis-reglas.json
```

El archivo solo necesita lo que quieras cambiar. El detalle de cada regla está en [docs/reglas.md](docs/reglas.md).

### Detalles de la calzada

![Midtown en Nueva York (eje amarillo, pasos de dos líneas, pista de bus) y Whitehall en Londres (se conduce por la izquierda, pista de bus roja, bandejón)](docs/detalles_calle.jpg)

Todo sale de las etiquetas de OpenStreetMap, con el estilo del país donde cae el punto. Lo que OSM no
dice no se inventa: sin `turn:lanes` no hay flechas, sin `maxspeed` no hay señal de velocidad.

| Detalle | Etiquetas de OSM | Qué se dibuja |
|---|---|---|
| Flechas de viraje | `turn:lanes`, `turn:lanes:forward` / `:backward` | Una flecha por pista antes de la línea de detención; en tramos largos se repite 30 m antes |
| Líneas de detención | nodos `highway=traffic_signals`, `stop`, `give_way` y pasos con `crossing=traffic_signals` | Línea continua (segmentada en el ceda el paso) en la mitad de quien llega, antes del paso peatonal |
| Pasos peatonales | nodos `highway=crossing`, `crossing:markings` | Cebra, dos líneas, escalera o líneas segmentadas, según la etiqueta o el país; rebaje de solera a cada lado |
| Ciclovías | `cycleway`, `cycleway:left` / `:right` / `:both` = `lane` o `track`; `highway=cycleway` | Franja de color (rojo, verde o azul según el país) con línea y símbolos de bicicleta; `track` va a la altura de la vereda |
| Pistas de bus | `busway*=lane`, `lanes:bus`, `lanes:psv`, `bus:lanes`, `psv:lanes` | Línea continua gruesa, letras BUS y, en algunos países, pavimento de color |
| Estacionamiento | `parking:left` / `:right` / `:both` = `lane` o `street_side` (y el esquema antiguo `parking:lane:*`) | Franja que ensancha la calzada, con cajones paralelos, en diagonal o perpendiculares |
| Bandejón central | dos calzadas de un sentido que corren paralelas | Isla con solera entre ambas: con pasto si es ancha, de hormigón si es angosta |
| Señales | nodos `highway=stop` y `give_way`; `traffic_sign=*` (y `:forward`/`:backward`); `maxspeed` y `oneway` en la vía; `highway=bus_stop` con `shelter=no` | Poste con placa al lado por el que se conduce, de frente a quien llega; PARE, ALTO o STOP según el país; sentido único y poste de paradero |

**Señalética vial** (`mapgen/signage.py`, regla `signs`). Primero lo que dice OSM: los nodos
`traffic_sign=*` (consulta aparte y opcional) se leen por su valor legible (`stop`, `give_way`, `maxspeed`…)
o por el código con prefijo de país de los catálogos más comunes (`DE:206`, `US:R1-1`, `ES:R-301[50]`…); sobre
la calzada la placa va a la orilla de quien llega según `direction` (`forward`/`backward` o grados del rumbo del
tránsito) y, fuera de ella, donde OSM la dibujó. Un `highway=stop`/`give_way` dibujado justo en el cruce va
solo en la entrada de menor rango (salvo `stop=all`). Después, reglas plausibles: en un cruce sin semáforo ni
señal de OSM a menos de 30 m, la calle local que llega a una `tertiary` o mayor lleva PARE con su línea de
detención (`signs.implied`: `stop`, `give_way` o `none`); cada cuadra de una vía `oneway` empieza con una placa
de sentido único de dos caras (flecha blanca en azul al estilo de Viena; `ONE WAY` en negro al estilo
norteamericano); y el paradero sin refugio (`shelter=no`) lleva su poste con la placa del bus. El CEDA EL PASO
norteamericano dice `YIELD`. Todas las caras comparten un atlas y los postes van como copias de una sola malla
(nodo `SignPoles`). Los letreros con el nombre de la calle en las esquinas siguen saliendo de `extras.name_posts`.

La ciclovía pintada y el estacionamiento se suman al ancho que dan las pistas. Si del lado que toca
hay una fachada encima, ese lado queda como estaba. Los estilos por país están en `country_styles`
y se pueden cambiar o ampliar ([docs/reglas.md](docs/reglas.md#estilos-por-país-country_styles)).

### Ferrocarril

![Estación de Tokio: vías en viaducto con durmientes y rieles, andenes con franja amarilla](docs/ferrocarril.jpg)

Cada vía (`railway=rail`, `light_rail`, `subway`, `narrow_gauge`, `tram`) lleva dos rieles a la trocha
de su etiqueta `gauge` (1.435 mm si falta). El tren va sobre balasto con durmientes; en un paso a nivel
el balasto baja y los rieles quedan a ras del pavimento. El tranvía va a ras: sobre la calzada
solo se ven los rieles, y fuera de ella corre sobre una losa, o sobre pasto o balasto si OSM lo dice. Una línea con `tracks=2` se abre en dos vías.

Una vía con `bridge=*` (o con `layer` sobre cero) que pasa sobre una calle, un sendero u otra vía sube
5,5 m por nivel, igual que los puentes de calle, con tablero, barandas y pilares. Como un tren no sube
rampas de 7 %, esa altura baja por las vías vecinas al 3 %: el terraplén. Donde hay lugar a los lados es de
tierra, con taludes de pasto (1,5 de base por 1 de alto, nodo `Embankments`); junto a edificios, calles, agua
u otro viaducto queda entre muros de contención.
El tablero de un puente ferroviario sigue el terreno, pero no baja a las hondonadas más de lo que deja la
pendiente de la vía (`rails.max_grade`); ese perfil se calcula sobre la vía completa de OSM con la elevación
leída en sus propios puntos, no con el relieve del mapa. Así un viaducto de varios kilómetros, cortado en
tramos de un corredor, tiene la misma altura a los dos lados de cada corte y sus muros y barandas siguen de
corrido (antes cada tramo trazaba una recta entre los extremos de la vía según su propio borde de relieve, y el
viaducto daba escalones de 2 a 5 m entre tramos). Entre dos vías paralelas de un viaducto se quita la baranda
solo donde la vecina de verdad lleva tablero a la misma altura: donde ella baja a tierra, el muro sigue.
Los andenes (`railway=platform`, `public_transport=platform`) se levantan 0,9 m sobre el riel más
cercano (0,3 m junto a un tranvía) y llevan una franja amarilla en los bordes que dan a una vía.

Los durmientes son piezas con relieve mientras no pasen de 3.000 (`rails.max_sleeper_meshes`); en una
estación grande pasan a ser una textura calada, que cuesta dos triángulos por tramo de vía. En la
estación de Tokio (10,5 km de vía en 500 × 500 m) el ferrocarril completo suma unos 60.000 triángulos; con una pieza por durmiente serían 162.000.

**Faja de la vía** (`mapgen/trackside.py`, regla `trackside`): el balasto cambia de tono por tramos y sus taludes son
más terrosos; bajo cada riel hay una franja de óxido y al centro manchas de aceite (más en el ferrocarril diésel que
en el metro). Donde la vía va en superficie (no en viaducto, terraplén con muros, túnel ni paso a nivel) crecen
tierra y maleza en los bordes del balasto y entre vías vecinas, con matas sueltas: poca en un metro
(`railway=subway`), más en un ferrocarril y mucha en vías de carga, desvíos y patios (`usage=freight`, `service=*`);
`trackside.weeds` fija cuánta por tipo. A un costado de cada grupo de vías corre una canaleta de cables de hormigón
con algún armario de señalización (`cabinet_every`), y en la ciudad un cierre perimetral entre la vía y lo que la
rodea: malla de alambre, o muro de hormigón en un ferrocarril junto a una calle. No se cierra donde OSM ya trae un
`barrier` a menos de 4 m, frente a calzadas, edificios o andenes, ni donde el terreno salta (trinchera o terraplén).
Manchas, maleza y malla comparten una sola textura (`TracksideAtlas`); las matas son copias del pasto silvestre y los
armarios copias de un solo modelo (nodos `Trackside`, `TrackWeeds`, `CableTroughs`, `TrackFencePosts`, `TrackWalls`,
`SignalCabinets`). Con `"trackside": {"enabled": false}` todo vuelve a ser como antes.

### Trincheras, catenarias, cruces, aeropuertos y muelles

![Terraplén; catenaria; paso a nivel con cruz y barrera; tranvía sobre pasto; semáforos con cabeza peatonal; estacionamiento por pasillos; entrada de metro en una fachada; umbral de pista con su número; muelles de ladrillo y de acero](docs/medidas.jpg)

Más cosas que OpenStreetMap ya anota y ahora se dibujan, con reglas que valen en cualquier país
(detalle en [docs/reglas.md](docs/reglas.md#trincheras-y-terraplenes-earthworks)):

- **Trincheras y terraplenes.** Una vía o calle con `cutting=*` baja dentro de una zanja con taludes de
  tierra; con `embankment=*` sube sobre un terraplén. El terreno se modifica antes que todo lo demás, así
  que calzada, balasto y árboles quedan donde deben. En los extremos la diferencia vuelve a cero con la
  pendiente de la vía.
- **Catenarias** sobre las vías electrificadas (`electrified`, `voltage`): postes con ménsula, hilo de
  contacto en zigzag y, en el tren, sustentador con péndolas. Nodo `RailGear`.
- **Tercer riel** (`electrified=rail`, y uno más al medio con `4th_rail`): riel conductor a un costado de la
  vía, sobre aisladores y con su cubierta amarilla.
- **Viaductos:** pasamanos de acero con postes sobre el parapeto de hormigón de cada puente ferroviario (no
  en el lado donde sigue pegado otro tablero).
- **Techos de andén:** un andén con `covered`, `shelter` o `roof` que no queda bajo un edificio (el hall de la
  estación suele estar dibujado como `building=roof` o `train_station`) lleva un techo plano sobre postes por
  su eje largo, a 3,6 m. Nodo `PlatformRoofs`.
- **Agujas, topes, señales y pasos a nivel** desde los nodos de OSM: motor de agujas, tope con placa,
  señal (o señal enana) en su lado, y paso a nivel con cruz de San Andrés, luces y barrera según
  `crossing:*`.
- **Tranvía en su propia faja:** sobre pasto (`surface=grass`) o balasto cuando OSM lo dice; si no, a ras.
- **Pista de viraje central, anchos por pista y pistas reversibles** (`lanes:both_ways`, `width:lanes`).
- **Más señales:** contramano, rotonda, prohibido estacionar y detenerse, paso de peatones y altura máxima
  a la entrada de los túneles.
- **Bocas de túnel** con marco de hormigón, luces en los muros y señal de altura máxima (`maxheight`).
- **Entradas de metro dentro de un edificio:** una abertura oscura con marco y letrero azul en la fachada.
- **Semáforos con cabeza peatonal y flecha de viraje** cuando el cruce lo pide.
- **Estacionamientos por sus pasillos** (`service=parking_aisle`): autos en batería a ambos lados. Cada
  auto choca como dos cajas (carrocería y cabina).
- **Letreros a la medida del frente,** y un pictograma del rubro para los locales sin nombre.
- **Aeropuertos con su pintura OACI:** pista con teclas de umbral, su número en cada cabecera (de `ref`,
  o del rumbo si falta) y punto de visada, rodaje con línea
  amarilla, puntos de espera (`holding_position`), puestos de estacionamiento (`parking_position`) y el
  borde de la plataforma.
- **Muelles según OSM:** un `man_made=quay` hace muelle aunque detrás haya pasto, y el muro es del
  material anotado (ladrillo, piedra, hormigón, madera o acero).

## Fachadas, árboles, techos y pavimento con más detalle

![La misma calle y la misma plaza, antes y ahora](docs/realismo.jpg)

**Fachadas.** Cada textura de fachada se pinta junto con su relieve: la ventana es un hueco con marco,
alféizar y dintel, con su sombra, su mapa de normales y su rugosidad (el vidrio brilla, el muro no).
Además:

- **Variantes.** Vivienda: ventanas verticales con molduras, puertas-ventana, o ventanas apaisadas con
  equipos de aire. Oficinas: muro cortina (torres), franjas de vidrio, o retícula de hormigón. Una torre
  de más de 40 m es de oficinas salvo que OSM diga que es de viviendas (`apartments`, `residential`,
  `dormitory`): esa lleva ventanas y balcones, a menos que su material sea vidrio. Según
  `building:material` (o `building:facade:material`), cualquier edificio puede ser de **hormigón a la
  vista** (marcas de moldaje y ventanas en franja), de **paneles metálicos** (nervios y ventanas
  apaisadas) o de **madera** (tablas verticales); en vivienda solo cuentan la madera y el ladrillo (un
  bloque «de hormigón» va estucado). Un edificio emblemático sin material escrito cuya foto de referencia
  muestra mucho vidrio azulado bajo el cielo se dibuja de muro cortina. Cada
  edificio toma una según su identificador en OSM, así dos generaciones dan lo mismo.
- **Más tipos de fachada** (`mapgen/facade_types.py`). Además de las anteriores, en las mismas láminas
  de 4 × 4 módulos: **bloque de vivienda social** (muro liso, ventanas chicas repetidas, ventanita de baño,
  caja de escala y losa a la vista), **persianas enrollables** con su cajón, **logias** (balcón metido con
  antepecho macizo), **revestimiento de placas** con ventanas largas de aluminio (oficinas y comercio bajos y
  recientes), **ladrillo a la vista** (dintel de ladrillo parado, o ventanas anchas con hilada saliente) y
  **hormigón a la vista** (moldaje de tablas con vanos profundos, o de placas con perforaciones de amarre y
  ventanas en franja). Se elige según `building`, la altura o `building:levels` y `start_date` (el bloque de
  posguerra entre 1940 y 1995, el ladrillo más en lo antiguo, el hormigón en edificios públicos, educacionales
  o de salud de 1950 a 1990), con semilla por `osm_id` donde los datos no alcanzan; `building:material`,
  `building:colour` y el color de las fotos de calle mandan sobre todo eso. Las casas bajas llevan a veces una
  planta baja con puerta de reja, persiana y portón de cortina metálica. Los balcones pueden ser **salientes**
  (uno por puerta-ventana) o **corridos** (una losa por piso a lo largo de todo el muro, más en edificios de
  cuatro pisos o más y modernos; también como galería en algunos bloques). Cada variante es un material más
  solo si aparece en la escena, y las nuevas usan un único patrón de ventanas encendidas; el color de cada
  edificio sigue siendo el tinte por vértice de siempre.
- **Vidrios distintos uno de otro.** Cada ventana tiene su tono: arriba refleja el cielo y la silueta de
  los edificios de enfrente (más claro), abajo deja ver una pieza oscura pintada en perspectiva (cielo raso,
  paredes, a veces una lámpara y muebles en sombra), así hay fondo sin un sombreador propio. En las
  viviendas, una parte lleva cortinas, visillos, persianas o enrollables a medio bajar, de telas de varios
  colores, y los marcos cambian (el de la lámina y algunas ventanas renovadas de aluminio, madera o
  pintadas). En oficinas los paños de muro cortina reflejan un mismo entorno continuo, parejo de paño a
  paño. En el ORM el vidrio es liso y algo metálico (refleja) y el muro áspero. De noche la luz sale solo
  por lo que deja pasar cada vidrio: brilla el cielo raso y la lámpara, los muebles tapan, una cortina se
  ve suave y una persiana casi nada; cada ventana encendida tiene su intensidad y su tono, y en las casas
  alguna queda en la penumbra azul de la tele.
- **Planta baja propia.** En vivienda, puerta y ventanas (con o sin reja, ver abajo); en oficinas, un
  acceso vidriado. Donde OSM dice que hay comercio siguen yendo las vitrinas.
- **Molduras de verdad.** Cornisa bajo el techo plano de los edificios de estilo clásico y una faja
  sobre la planta baja.
- **Balcones** con losa y baranda en los edificios de puertas-ventana, salvo contra el edificio vecino.

**Locales y medianeros.** Las vitrinas tienen su propia lámina: un tablero liso para el letrero (el
nombre real lo pone el letrero de la tienda, ver [Detalle urbano](#detalle-urbano-letreros-toldos-autos-y-cables)),
dintel con sombra, vidrio con mercadería y puerta, zócalo de piedra o cerámica, una cortina metálica a
medio bajar y un local de marcos de madera. De noche el vidrio se enciende. Las vitrinas van solo en los
muros que dan a una calle, una senda o una plaza: el fondo del local, hacia un patio o el sitio de atrás,
lleva puerta de servicio y ventanas con reja, y ahí tampoco va letrero. Los muros pegados a un
edificio vecino no llevan ventanas: lo que asoma sobre el vecino más bajo es un muro ciego de estuco
con parches o de ladrillo, con la textura repetida cada 4 m en vez de estirada. No cuentan como vecinos
los techos sueltos (portales, cobertizos), los cuerpos en altura ni los contornos que se montan, porque
eso suele ser un dato mal dibujado.

**Primer piso creíble** (`mapgen/groundfloor.py`, reglas `ground_floor`). Llevan vitrinas los edificios
con un local en OSM (`shop`, comida, banco, o un punto de esos adentro) y también los que tienen una oficina
o un servicio que atiende a la calle (corredora de propiedades, notaría, correo, casa de cambio, dentista;
cualquier `office` con `level=0`); un punto con `level` de 1 o más está arriba y no cuenta. Un edificio de
uso mixto (`building:use=mixed`, `residential;retail`…) que da de frente a una avenida o calle importante
(`trunk` a `tertiary`), y algunos edificios de departamentos de tres pisos o más dentro de un suelo
`landuse=commercial`/`retail` frente a una de ellas, también tienen locales abajo (las fracciones,
deterministas por `osm_id`, son `mixed_use_share` y `commercial_zone_share`). Qué muro da a qué se decide
mirando de frente desde cada muro: a la avenida, a otra calle o plaza, o atrás (patio interior, fondo del
sitio, medianera); lo que da a un patio nunca lleva vitrina, letrero ni toldo. Una parte de los zócalos
(`closed_shutters`, 25 %) usa la lámina hermana con dos cortinas metálicas bajadas hasta el suelo, que de
noche no se encienden; los locales sin letrero llevan a veces toldos de colores sobre una o dos vitrinas
de los muros a la calle (`awnings`). En vivienda, las rejas de ventanas y puerta van según el país
(`country_styles.<país>.window_bars`, la fracción de casas con rejas: alta en buena parte de América Latina
y Sudáfrica, baja en el norte de Europa, Norteamérica y Japón; un país sin dato usa 0,35). El portón de
garaje ya no viene pintado en la lámina: va como una pieza aparte (una sola lámina compartida de cuatro
portones: seccional, cortina enrollable, madera y plancha) donde un acceso `service=driveway` llega a la
casa, centrado en un módulo de la planta baja; en un `building=garages` hay uno por box, y donde el barrio
no tiene accesos dibujados, una fracción de las casas (`garage_share`) tiene uno en su muro más largo a la
calle. Todo usa láminas compartidas: no hay texturas por edificio.

**Techos sueltos.** Un `building=roof` o `building=carport` (un andén techado, una cochera, una bencinera)
no tiene muros: si OSM no da su `min_height`, se dibuja como una losa de 40 cm sobre lo más alto del suelo
que cubre, no como una caja hasta el piso. Si cubre una vía y OSM tampoco da su altura, la losa queda a
6 m como mínimo, para que pase el tren.

**Edificios sobre la vía.** Un edificio cualquiera cuya planta pisa una vía a nivel o en trinchera (un
terminal o una estación construida encima) no levanta muros sobre ella: la franja de 3 m a cada lado del
eje queda libre y, si el edificio es alto, esa parte queda en alto a 6 m del suelo, como un puente por
donde pasa el tren por debajo. El edificio de una estación (`building=train_station`,
`public_transport=station`) que pisa la vía queda entero en alto, como la mezzanina que cruza la trinchera:
su planta suele cubrir también los andenes entre las vías. A la estación de un viaducto se le quita la
franja de la vía (el andén y su techo los pone la vía): la caja que da OSM no envuelve al tren. Los demás
edificios bajo un viaducto y las vías en túnel no cambian nada.

**En pendiente.** El piso de la planta baja va casi a la altura del lado de arriba de la cuesta (a lo más
30 cm bajo tierra), para que ninguna ventana quede enterrada; del lado de abajo queda el cimiento a la
vista, como en una casa en cuesta. Como en un edificio de verdad, el piso es plano y una base lo nivela
del lado de abajo: hasta 1,4 m es un zócalo liso; más alta, son pisos hacia abajo con ventanas (la entrada
queda por la calle de arriba y hacia abajo hay más pisos), hasta unos 12 m. Un bloque largo o una fila de
casas en una cuesta de más de 3,3 m de desnivel, en vez de una base de varios pisos a todo lo largo, se
escalona: se corta en franjas a lo ancho de la pendiente, de unos 2,5 m de desnivel y al menos 5 m de ancho,
y cada una apoya su propio piso, como las casas de una calle en subida. Los edificios emblemáticos, los
íconos y las partes elevadas no se cortan; la regla `"step_on_slopes": false` (en `buildings`) lo apaga.
La pendiente se mide en el relieve suavizado a escala de barrio (25 m): un salto del tamaño de un edificio
en los datos de elevación no levanta ni escalona nada; ahí la base no pasa de 3 m. La planta baja (vitrinas o puerta) sigue la vereda módulo a módulo: si la calle baja
poco se alarga hasta ella, y si baja mucho la vitrina se escalona entera y encima queda muro liso, como
en una calle en cuesta. Los letreros y toldos bajan con su vitrina.

Molduras y balcones van en nodos `Details_…`, sin colisión y fuera de la versión liviana de los mapas
por partes. `--no-facade-details` deja las fachadas planas de antes.

**Árboles.** Tronco con raíces, ramas que se dividen y copas hechas de ramilletes de hojas caladas
(una sola textura con transparencia para todas las especies), con relleno oscuro al centro. Las
palmeras llevan hojas de folíolos y las coníferas, pisos de ramas con agujas. Cuando hay tantos árboles
que se alivianan solos (ver [Archivos livianos](#archivos-livianos)), de la copa se quitan ramilletes
enteros y los que quedan crecen, en vez de deformarla.

![Techos con desgaste y palmeras que no pierden la copa de lejos (arriba); en un cerro, la planta baja a nivel de la vereda y casas niveladas sobre su base (abajo)](docs/techos.jpg)

**Techos.** Ningún techo es de un solo color: llevan manchas y desgaste que cambian a lo largo del techo
(con la misma lógica, sin costuras, que el suelo), una franja más sucia junto al pretil en los planos y la
parte baja más oscura junto al alero en los inclinados. Los inclinados llevan caballete sobre la
cumbrera y las limatesas y, si el edificio no está pegado a otro, alero: el techo sobresale 30–45 cm
con su plafón y una tabla en el borde. El hastial bajo un techo a dos aguas es muro liso del mismo color
que la fachada. Los techos planos tienen acabado según `roof:material` de OSM (grava, membrana,
baldosas o techo verde); si no lo dice, según uso, tamaño y clima: membrana en naves, comercio y
oficinas grandes (blanca en clima cálido o mediterráneo), a veces terraza de baldosas en la vivienda
baja, y grava en el resto. El color sigue saliendo de lo que se ve desde arriba. Sobre los techos planos va lo que suele haber: salida de la escalera, estanque de agua en
los edificios de vivienda, equipos de aire, ductos, y tragaluces en fila en galpones y grandes
tiendas. Las casas con techo inclinado llevan chimenea, salvo en climas cálidos. Todo depende del
uso, la altura y el identificador del edificio, y `--no-roof-details` lo quita.

**Azoteas.** Los techos planos de edificios de 3 o más pisos, y los de comercio, oficinas y naves, llevan
lo que se ve desde arriba en cualquier ciudad: estanques de agua sobre su atril en la vivienda (frecuentes
en climas cálidos y secos, donde el agua llega con poca presión, y escasos donde hiela), baterías de
equipos de aire acondicionado y extractores de hongo en oficinas y comercio, extractores en las naves,
ductos, antenas de televisión y parabólicas, y desde 4 pisos la sala de máquinas del ascensor pegada a la
caseta de la escalera. Son modelos chicos compartidos (nodos `RoofGear_*`, copias de un mismo modelo, se
dejan de dibujar a 450 m) con un tope de 500 por tesela. No se ponen sobre un techo verde
(`roof:material=grass`, `roof:garden`), con paneles solares (en la etiqueta o un área solar de OSM sobre él),
con helipuerto o con estacionamiento en la azotea, ni junto a un mástil que OSM ya dibuja sobre el techo.
Además, según uso, tamaño y altura: el pretil tiene grosor y albardilla (0,45–0,95 m en vivienda y oficinas
desde 6,5 m; uno más alto en el comercio de un piso, que esconde el techo desde la calle; a veces un
antepecho bajo en las naves); desde 6 pisos siempre hay caseta de escalera con sala de ascensor; los galpones
desde 250 m² llevan lucarnas en fila; y algunos techos llevan paneles solares en hileras que miran al
ecuador (más en naves y en climas soleados, menos lejos del ecuador). El estanque depende del país donde
guardar agua en la azotea es lo normal (Brasil, México, India, Medio Oriente, Andes, etc.; ahí también sobre
la casa baja, más chico) y si no, del clima; donde el agua caliente solar es lo común (Israel, Chipre,
Grecia, Turquía, China…) la vivienda lleva colectores con su termo. Todo es determinista por `osm_id`, y
`buildings.rooftops` en las reglas fija `tanks`, `solar` (probabilidad de 0 a 1 o `"auto"`) y
`max_per_tile`.

**Pavimento.** La calzada y la vereda no son parejas: sobre ellas va una malla fina, despegada uno a tres
centímetros, con un solo material semitransparente (`PavementWear`, nodo `Decals`) cuya textura es una lámina
de 20 dibujos (`mapgen/pavement.py`). Lleva parches de asfalto nuevo y zanjas reparadas (de lado a lado o a lo
largo), grietas finas y piel de cocodrilo en las rodadas, baches, rodadas por pista (mancha de aceite al centro
y dos huellas oscuras en la línea de rodado, cortadas en los cruces), manchas de aceite, tapas de alcantarilla redondas y
cámaras rectangulares, sumideros junto a la solera cerca de cada esquina, y en la vereda baldosas rotas,
manchas y tapas de servicios. La pintura se gasta a trozos, con opacidad dispareja. Cuánto de todo eso sale de
`smoothness` de OSM si viene (`bad` o peor: más grietas, cocodrilo y baches) y si no de la clase de la vía
(autopistas casi nuevas, calles de barrio y de servicio gastadas) con un azar fijo por `osm_id`; las pistas
salen de `lanes`, y con `surface=concrete` la calzada son losas por pista con juntas transversales cada
`slab_length` metros. Hay un tope de cuadros sueltos por cada cuadro de 100 m (`max_per_hectare`). Se apaga
con la regla `"decals": {"enabled": false}`; `wheel_tracks` y `paint_wear` apagan las rodadas y la pintura
gastada.

**Asfalto con historia.** El asfalto, además, guarda lo que le ha pasado. Cortes de servicio rectangulares desde
la solera hacia el centro, uno cada pocas casas, muchos en calles de barrio viejas y casi ninguno en las grandes
avenidas, que se repavimentan enteras; grietas selladas con alquitrán (líneas negras finas que serpentean) en las
juntas entre pistas, junto a la solera y de lado a lado, más en las calles gastadas; tapas del colector por el eje
cada 60 a 100 m; goteo de aceite y huellas negras de frenado donde los autos esperan: antes de cada línea de
detención (semáforo, PARE, CEDA EL PASO; más autos en fila en las vías principales), en la pista de la orilla
junto a cada paradero (`highway=bus_stop`) y en los puestos de los estacionamientos pavimentados
(`amenity=parking`, sin `surface` de tierra o ripio). La pintura se gasta sobre todo donde pisan las ruedas: los
pasos de cebra en la línea de rodado de cada pista y las líneas de detención en trozos cortos bajo las ruedas.
Con adoquines o piedra (`surface=sett`, `paving_stones`…) no hay cortes, sellos ni parches de asfalto. Todo va
en la misma lámina y la misma malla (unos 6 mil triángulos más en Santiago centro, radio 250 m); se apaga con
`"decals": {"history": false}`.

Lo que cuesta, medido con los mismos datos: Santiago centro (radio 250 m) pasa de 14,1 a 20,6 MB y de
186 a 273 mil triángulos; Ámsterdam (radio 300 m) de 20,8 a 33,8 MB. De ese aumento, unos 4 MB son
texturas, que en un mapa por partes se guardan una sola vez.

**Oclusión ambiental horneada.** Para que los edificios no parezcan apoyados sobre una maqueta, el modelo
trae oscurecido lo que recibe menos cielo, calculado solo con las plantas y alturas (sin trazar rayos, igual
en cada corrida). En los muros, multiplicando el color por vértice (el color de la fachada se conserva): la
base se oscurece hasta 1,5 m sobre el suelo, o sobre el techo de un volumen vecino más bajo (torre sobre
zócalo); los rincones interiores, patios y pasajes angostos pierden luz según cuánto cielo tapan los
volúmenes de enfrente; y bajo el alero de los techos inclinados queda una franja en penumbra. Para eso los
muros se parten en franjas y, solo donde la oclusión cambia a lo largo del muro, en columnas. En el suelo,
nodos `ContactShadows_*` con una textura negra semitransparente que se desvanece: un halo de 0,8 a 2,4 m
(según la altura) alrededor de cada edificio, una mancha difusa bajo cada árbol y una sombra bajo los
puentes y viaductos altos; siguen la vereda y la calzada, no proyectan sombra y se dejan de dibujar a más
de 600 m. La intensidad de cada parte va en la regla `ambient_occlusion` (`walls`, `corners`, `eaves`,
`ground`, `trees`, `bridges`, `wall_height`, `halo_width`) y `"ambient_occlusion": {"enabled": false}` la
apaga. Como ya viene en el modelo, también se ve con *Mobile* y *Compatibility*; con `mapgen_environment.gd`
la SSAO de Godot queda más corta y suave, para el detalle fino, y no oscurece doble. En Santiago centro
(radio 250 m) suma unos 2,6 MB (de 25,1 a 27,7) y 70 mil triángulos.

**Sombras de contacto.** Además del halo, lo que toca el suelo queda asentado: bajo cada auto (estacionado
o en tránsito), paradero, banca, quiosco, farol, poste de señal, semáforo, poste eléctrico, basurero,
bicicletero y persona va una sombra suave (nodos `ContactShadows_Objects_*`). Es un solo cuadrado por tipo
de objeto, del tamaño de lo que el objeto apoya en el suelo (las ruedas y la carrocería baja de un auto, el
fuste de un farol sin su brazo, los pilares de un paradero sin su techo) más un margen, instanciado con las
mismas copias que el objeto: mismo giro, escala y pendiente, y apenas sobre la calzada o la vereda. Todas
usan un material con una textura de dos celdas (caída redonda para postes y personas, rectángulo de núcleo
parejo para autos y bancas) y se dejan de dibujar a la misma distancia que su objeto. El halo de los
edificios es más oscuro en la junta misma con la vereda (`seam`) sin cambiar más afuera ni sumar
vértices; cada rincón interior de una manzana o de un patio lleva una mancha en abanico (`inner_corners`,
más grande dentro de los patios); y la mancha bajo cada árbol toma el ancho de su copa. Las intensidades van
en `ambient_occlusion` (`objects`, `seam`, `inner_corners`; 0 apaga cada parte). En Santiago centro (radio
250 m, con autos, tránsito y peatones) suma 0,5 MB (de 41,5 a 42,0).

### Suelo, pasto y plazas

![Plaza, calle y prado con la variación del suelo, las matas de pasto y el adoquinado de plaza](docs/calidad.jpg)

- **El suelo no se repite.** Sobre la textura, que se repite cada pocos metros, va un color por vértice
  que cambia a escala de decenas de metros: manchas más claras y más oscuras y, en el pasto, zonas más
  secas. Sale de la posición en el mundo, así que no tiene costuras entre partes del mapa y es igual en
  cada generación.
- **Las manchas reales del suelo.** Una explanada, un estacionamiento o el patio de un campus ya no
  salen de un solo tono: donde la imagen satelital ve el suelo, cada punto se aclara, oscurece y corre
  un poco de tono según el color de la imagen ahí (suavizado a unos 2,5 m) comparado con el típico de
  ese suelo en el lugar: pavimento gastado o nuevo, tierra suelta, pasto ralo, la sombra de los
  árboles. Con topes (entre 0,6 y 1,3 de luz y ±14 % de tono), y sin tocar lo que la imagen no ve
  (bajo edificios y calles). `"terrain": {"satellite_shade": false}` lo apaga.
- **El tinte del satélite tiene tope.** El color visto desde arriba acerca el tono del suelo natural,
  pero no lo oscurece más de un cuarto ni tuerce un canal más que los otros (antes el pasto quedaba gris).
- **Matas de pasto.** En el campo (`natural=grassland`, `landuse=meadow`, pasto visto en la imagen
  fuera de la ciudad) se reparten matas de pasto silvestre. En un césped de ciudad solo van donde no
  entra la cortadora: en el borde y al pie de cada árbol. Nunca sobre calles, veredas, senderos, agua ni
  edificios. Regla `grass`: `{"enabled": true, "spacing": 1.2, "max": 12000}`. En Chiloé rural (radio
  250 m) son 12 000 matas, unos 75 mil triángulos y 3 MB más.
- **Plazas enteras.** Un área peatonal de OSM (`highway=pedestrian` o `footway` cerrada con
  `area=yes`) se pavimenta completa, no solo la franja de su contorno. Los prados, jardineras y piletas
  dibujados adentro conservan su suelo. El pavimento lleva una guarda más oscura a lo largo del borde
  y, en las plazas de más de 500 m², una cuadrícula de juntas cada 7 m alineada con la plaza.
- **Suelo sin manchas planas** (`mapgen/soil.py`). Entre suelos naturales el paso es gradual: cada
  parche se desvanece sobre el vecino en 1,6 m (opacidad por vértice, materiales `Ground_*_soft`) y el contorno
  ondula con un ruido del mundo, igual a ambos lados y entre baldosas; el pavimento de OSM conserva su
  borde neto y el que solo vio la imagen ondula un poco. El pasto sin riego se llena de manchones secos
  según el clima (`mapgen.climate`) y el mes de `atmosphere` (Santiago: seco en enero, verde en julio);
  donde la imagen ve el pasto, su color manda, y el césped de parques, jardines y canchas se seca mucho
  menos. La tierra cambia de rojiza a grisácea y lleva manchones y matas de pasto. Los sitios eriazos
  (`landuse=brownfield`, la tierra pelada que la imagen muestra en la ciudad, el área ferroviaria lejos
  de los rieles) llevan maleza y basura liviana en vez de arena lisa. Los `highway=path` sin pavimento
  (o con `surface` de tierra) son huellas de tierra, y donde dos caminos peatonales doblan sobre el pasto
  o uno termina cerca de otro aparece el atajo que marca la gente. Todo usa los materiales `Ground_*`
  que ya existían, color por vértice y máscaras de ruido; matas y basura son copias de un solo modelo.
  Regla `soil`: `edges`, `dry_grass`, `sparse_grass`, `vacant`, `trails`, `shortcuts` y topes
  (`max_tufts`, `max_litter`, `max_shortcuts`). En el modo `catalog` el borde entre suelos pintados
  también es irregular.

## Detalle urbano: letreros, toldos, autos y cables

![Letrero con el nombre del local y toldo; autos en una playa de estacionamiento; poste con sus cables](docs/detalle_urbano.jpg)

Todo sale de lo que OpenStreetMap ya sabe del lugar, con reglas que valen en cualquier parte:

- **Letreros.** Cada local con nombre (un punto de comercio dentro de un edificio, o el edificio mismo)
  lleva un letrero con ese nombre sobre su vitrina, en el muro que da a la calle; varios locales de un
  mismo frente se ordenan uno al lado del otro. Un edificio que tiene locales dentro recibe además su
  zócalo de vitrinas. Con `--night-lights` los letreros brillan. El nombre se escribe con una letra del
  sistema si la hay; si no, sin tildes. Los nombres en escrituras que necesitan componer las letras
  (árabe, hebreo, devanagari, tailandés…) usan `name:en` o `int_name` si existen; si no, ese local queda
  sin letrero antes que con uno mal escrito. Tope: regla `shop_signs.max` (160).
- **Logos de marca.** Un local con `brand:wikidata` (lo traen casi todas las cadenas en OSM, gracias al
  Name Suggestion Index) lleva en su letrero el logo de la marca en vez del nombre escrito: se busca en
  Wikidata (propiedad P154) y se baja de Wikimedia Commons, que solo guarda archivos de licencia libre. El
  letrero toma la proporción del logo, sobre un panel blanco, oscuro o del fondo propio del logo según
  convenga. La licencia y el autor de cada logo quedan en `attribution` del `.json`; las marcas siguen
  siendo de sus dueños. Sin logo, o con `"shop_signs": {"logos": false}`, vuelve el nombre escrito.
  [Reutilizar una marca entre sucursales y extraerla de una foto](examples/recognize.md#reutilizar-un-letrero-en-otras-sucursales).
  Cada letrero con logo queda en `stats.brand_signs` (marca, posición, ancho, alto y hacia dónde mira).
- **Centros comerciales y tiendas ancla.** El centro comercial lleva su nombre o su logo en grande sobre
  la marquesina, aunque OSM lo dibuje como recinto con los edificios aparte. Sus tiendas ancla (grandes
  tiendas, supermercados, mejoramiento del hogar, mueblerías, cines) dan la cara en el muro más cercano a
  ellas con un letrero grande en lo alto de la fachada, aunque estén dibujadas adentro; hasta 8 por centro.
  Lo mismo una tienda ancla en un edificio propio de más de 1.500 m², aunque OSM la marque solo como un
  punto o un área sin edificio encima. Un letrero grande solo va en un muro con al menos 15 m despejados
  delante: si el muro más cercano a la calle da a otro edificio, el nombre se corre a otro muro que se vea.
- **Tótems.** El centro comercial y cada tienda grande con edificio propio llevan, si hay antejardín o
  estacionamiento entre el edificio y la calle (12 m o más), un tótem con su logo por los dos lados, sobre
  dos postes, a unos 10 m de la calle principal más cercana (no de un pasillo del estacionamiento).
  `"shop_signs": {"totems": false}` los apaga.
- **De noche brilla el logo.** Sobre un panel oscuro solo se encienden las letras, como las letras
  corpóreas iluminadas; un panel claro es una caja de luz y brilla apenas, para que el logo se siga leyendo.
- **Fachadas corporativas.** Un edificio entero de una sola marca (una tienda ancla con edificio propio, un
  local de cadena que ocupa todo el edificio) lleva bajo el alero una franja del color de su logo, como
  las fachadas de las cadenas; el letrero va bajo la franja. Con dos marcas o más no hay franja.
  `"shop_signs": {"brand_bands": false}` la apaga.
- **Logos de instituciones.** Universidades, institutos, colegios, hospitales, edificios públicos, museos y
  hoteles llevan el logo de su dueño en lo alto de su edificio principal: se toma de `operator:wikidata`
  o `wikidata`, y si no hay, se busca en Wikidata el operador o el comienzo del nombre («Inacap Santiago
  Sur» → «Inacap») entre los elementos con logo del mismo país; un nombre que calza con dos elementos
  distintos se descarta. Hasta 30 por mapa; `"shop_signs": {"institutions": false}` los apaga.
- **Toldos.** Sobre algunos locales, más seguido en cafés, restaurantes, panaderías y verdulerías; lisos
  o a franjas. Se apagan con `"shop_signs": {"awnings": false}`.
- **Autos estacionados** (`--parked-cars`, apagado por omisión). Van en las franjas de estacionamiento
  que la calle tiene anotadas (`parking:left`, `parking:both`…) y en las playas (`amenity=parking`),
  ordenados en filas. Son los modelos de `mapgen/vehicles.py` (sedán, hatchback, SUV, pickup, furgón y unos
  pocos taxis; ver «Vehículos» más abajo), sin colisión; la regla
  `parked_cars.occupancy` (0,6) dice qué fracción de los puestos se ocupa y `parked_cars.max` (500) el
  tope. Sus posiciones quedan en `furniture.parked_cars` del `.json`, y con `--models` se reemplazan
  por modelos propios (`car_sedan_1.glb`, `car_hatch_3.glb`, `car_van_2.glb`…).
- **Autos junto a la solera** (con `--parked-cars`). Lo que OSM dice de cada lado manda, en el esquema nuevo
  (`parking:left/right/both`) y en el antiguo (`parking:lane:*`): `no`, `no_parking`, `no_stopping` o
  `separate` dejan el lado vacío; `half_on_kerb` y `on_kerb` montan los autos en la solera o en la vereda; una
  franja anotada que no cabe junto a una fachada se estaciona dentro de la calzada. Sin etiquetas se aplica una
  regla: en paralelo, en el borde de la calzada, en calles `residential`, `living_street`, `unclassified` y
  `tertiary` con vereda y ancho para que quede paso libre (una fila al lado por el que se conduce si no caben
  dos); nunca en vías rápidas, primarias o secundarias, con más de 60 km/h, ni sobre una ciclovía o pista de
  bus. Siempre quedan libres 5 m desde la esquina, la boca de un pasaje o entrada de vehículos
  (`highway=service`, `amenity=parking_entrance`), los pasos peatonales y semáforos, los grifos y el lado del
  paradero. La ocupación cambia de una cuadra a otra (algunos lados vacíos, huecos entre autos), siempre igual
  para el mismo `osm_id`. Todo se ajusta en `parked_cars.curbside` (ver `mapgen/curbside.py`).
- **Tránsito** (`--traffic`, apagado por omisión). Autos, furgones, buses y camiones en las pistas, sacados
  del mismo grafo de calles del `_grafo.json`: cada vehículo va en una pista de su sentido, por el lado que
  corresponde al país (izquierda en Reino Unido, Japón, India, Australia…; o lo que diga `driving_side` en la
  vía), mirando hacia donde se circula y respetando `oneway`. La densidad sigue la jerarquía de la vía
  (autopista, troncal y principal llenas; pasajes casi vacíos), los buses van donde pasan recorridos
  `route=bus` de OSM (consulta aparte y opcional), en `busway` y en vías con pista de bus, y los camiones en
  las vías grandes y nunca con `hgv=no`. Nada en túneles, pasos cubiertos, rotondas, pasillos de
  estacionamiento ni sobre cruces y pasos peatonales; ante un semáforo en rojo (una de las dos fases de
  cada cruce, fija por cruce) se forma una cola detenida antes de la línea de detención. Un vehículo que
  asomaría fuera de la calzada dibujada se descarta, y si hay autos estacionados en la calzada la pista
  de afuera se corre hacia el eje. Son copias de pocos modelos livianos (los de los autos estacionados,
  más buses, camiones y motos, reemplazables con `--models`), con tope por tesela (`traffic.per_tile` por
  cuadro de `traffic.tile` m, o del lado de `--tiles`) y general (`traffic.max`). En el `.json`,
  `furniture.traffic` trae cada uno con su tramo del grafo (`edge`), sentido (`forward`), pista (`lane`,
  0 la más cercana al eje), desplazamiento lateral (`offset`, m a la derecha de la marcha), metro desde el
  nodo `from` (`s`), velocidad sugerida (`speed`, m/s) y si está detenido: con eso Godot puede seguir
  moviéndolos por el grafo.
  Ningún vehículo queda encima de otro (ver `mapgen/vehicle_boxes.py`): en una misma pista la separación
  crece con el largo del mayor de los dos (un bus deja más espacio que un auto; en cola, poco más que el
  espacio entre parachoques); nadie queda dentro de un cruce ni sobre la otra calle donde dos se unen en
  ángulo cerrado (la zona del cruce se alarga según el ángulo); y al final una revisión con cajas orientadas
  (largo, ancho y alto, girados según el rumbo) de todos los vehículos de la escena quita los que tocan a
  otro (también de pistas o calles distintas, en curvas y uniones), a un auto estacionado, a un paradero o
  a la losa de un tablero de puente o viaducto que baja hasta ellos; uno sobre un puente no choca con el que
  pasa abajo. En una parte de un mapa en partes o de un corredor solo quedan los que caben enteros, para
  que no se monten con los de la parte vecina. `stats.traffic_removed` cuenta los quitados por causa
  (`vehicles`, `obstacles`, `decks`, `junction`, `carriage`, `border`), y `stats.parked_cars_removed` los
  autos estacionados que se pisaban entre sí (dos playas dibujadas una sobre otra, una franja junto a una
  playa) o con un paradero.
- **Vehículos** (`mapgen/vehicles.py`, para el tránsito y los estacionados). Modelos procedurales con las
  proporciones de cada segmento: sedán (4,6 m), hatchback (4,05 m), SUV (4,65 m, más alto y despegado),
  pickup con su caja abierta, taxi, furgón de reparto, camión liviano de caja con cabina sobre el motor y
  rueda doble, bus urbano de 12 m y moto con conductor. Llevan ruedas con llanta dentro de pasarruedas (la
  carrocería se corta sobre cada eje y detrás queda un fondo oscuro), parabrisas y ventanas oscuras en un
  material propio brillante (`CarGlass`), faros, focos traseros, parachoques, espejos y pilares; el bus, su
  franja de ventanas con parantes, letrero de recorrido y dos puertas del lado de la vereda (a la izquierda
  donde se conduce por la izquierda). Son unos 290 triángulos por auto (180 con `vehicles.detail: "low"`),
  copias de un modelo por tipo y color, y se dejan de dibujar a 600 m (`Traffic`) o 450 m (`ParkedCars`). La
  mezcla es una regla general: proporción base por tipo (`vehicles.mix`), multiplicada por tipo de vía
  (`vehicles.street`: más taxis en avenidas, menos en pasajes) y por zona de OSM (`vehicles.zones`: en
  `landuse=commercial`, `retail` e `industrial` hay más furgones, camiones y pickups), con la proporción
  propia del país donde se conoce (`vehicles.country`: más pickups en Estados Unidos, más motos en el
  sudeste asiático). Los colores siguen el parque real (un tercio blanco, luego negro, gris y plata, pocos
  azules y rojos, casi nada de colores vivos; los furgones casi todos blancos). El taxi toma el estilo del
  país (`vehicles.taxi`: amarillo, negro con techo amarillo, negro, marfil…) y el bus el `colour` de su
  recorrido en OSM (`bus_e2001a`) o, si no hay, la librea del país (`vehicles.bus`) o una general. Los
  modelos se llaman `car_sedan_1`, `car_suv_3`, `car_pickup_2`, `car_van_1`, `car_taxi_yellow`, `moto_2`,
  `truck_4`, `bus_1` o `bus_<color>` (`_izq` con puertas a la izquierda) y se reemplazan con `--models`
  por modelos propios (`car_sedan_1.glb`, `car_hatch_3.glb`, `car_van_2.glb`…). Donde OSM no anota
  estacionamiento no aparece ninguno: no se inventan.
- **[Flota internacional](docs/fleet/README.md)**. Usa `--visual ultra` para interiores, furgones, camiones, motos
  y bicicleteros detallados. La [guía del bus local](docs/fleet/bus-local.md) explica el registro regional y los
  niveles de detalle de modelos propios.
- **Peatones** (`--pedestrians`, apagado por omisión; ver `mapgen/pedestrians.py`). Figuras humanas de
  pocos triángulos (unos 230): de pie, caminando, con bolso y niño, cada una en seis tenidas con colores
  por vértice, copiadas con su alto propio (1,55 a 1,85 m los adultos). Caminan a lo largo de las veredas
  y sendas peatonales; esperan mirando a la calle en los paraderos y a cada lado de los pasos peatonales;
  se reparten por las plazas (`highway=pedestrian` con `area=yes`, `place=square`) y por los andenes al
  aire libre, a la altura de su piso. Hay más gente cerca de locales (`shop`, `amenity`), estaciones y
  paraderos, poca en calles residenciales y ninguna en autopistas, vías férreas, ciclovías, techos ni
  dentro de edificios; nadie queda sobre un árbol, banca, poste, paradero o auto. Todo es determinista
  (la suerte sale del `osm_id` y de la posición). La regla `pedestrians` fija el tope total (`max`, 400),
  el tope por tesela (`per_tile`, 40, en teselas de `tile` = 100 m o del lado de `--tiles`), la
  probabilidad base por tipo de calle (`streets`) y cuánto atraen el comercio, las estaciones y los
  paraderos; `"pedestrians": {"enabled": false}` los apaga aunque se pida `--pedestrians`. Van en los
  nodos `Pedestrians_<silueta>_<tenida>` (material `People`, sin colisión, visibles hasta 160 m) y sus
  posiciones en `furniture.pedestrians` del `.json` (posición, giro, silueta y lugar); con `--models` se
  reemplazan por modelos propios (`person_walking_1.glb`, `person_child_2.glb`…). Sin
  `--instancing` suman unos 10 kB por persona al `.glb`. No tienen que ver con las estatuas de bronce de
  los monumentos, que siguen siendo `MonumentBronze`.
- **Tendido eléctrico.** Torres, postes y cables de las líneas `power=line` y `power=minor_line`, con el
  aspecto que les da su tensión y su país (ver [Tendido eléctrico](#tendido-eléctrico)).
  Solo hay apoyo donde OSM tiene dibujado un poste o una torre; los postes sueltos sin línea se unen con
  sus vecinos si están a una distancia corriente y el cable no cruza un edificio. Los datos vienen en una
  consulta aparte y opcional: si no responde, el mapa se hace igual, sin cables. En las ciudades el
  tendido rara vez está en OSM: ahí los postes de barrio se deducen (ver *Cableado aéreo de barrio*).

- **Luminarias según la calle** (`mapgen/luminaires.py`). Cada farol tiene un estilo, un modelo compartido
  por todas sus copias (nodos `Lamps_<Estilo>`): postes de 12 m y brazo largo en autopistas, de 10 m en
  avenidas, de doble brazo en el bandejón central de las vías dobles, bajos y de brazo corto en las calles de
  barrio, farolas ornamentales con linterna en centros históricos (cinco o más edificios con `heritage`/`historic` o calles
  de adoquín cerca), plazas y calles peatonales, y faroles peatonales con la luz en la punta por los senderos
  de los parques (y los que tienen `lit=yes`). Un nodo `highway=street_lamp` manda con sus etiquetas:
  `support`/`lamp_mount` (muro, poste de distribución, fundición, pedestal), `light:count` (doble brazo),
  `height` (se escala la copia), `lamp_type` y `light:method` (sodio, LED…, que dan el color de su luz). Los que
  pone la regla se separan en proporción al alto (el `lamps` de cada vía vale para `lamps.height`) y se ponen a
  un lado si la calzada no es más ancha que el alto, en tresbolillo hasta 1,5 veces el alto y enfrentados más
  allá. Un farol de barrio que queda donde va un poste del cableado aéreo se monta en él: solo el brazo
  (`LampBrackets_Bracket`), sin poste propio. El `.json` cuenta `lamp_styles` y `lamps_mounted`, y
  `lights.styles` dice el estilo de cada luz.

- **Mobiliario menor.** Basureros (`amenity=waste_basket`), estacionamientos de bicicletas
  (`amenity=bicycle_parking`, con algunas bicicletas según su `capacity`), buzones (`amenity=post_box`,
  del color del correo del país; rojo si no se conoce) y bebederos (`amenity=drinking_water`), donde OSM
  los tiene. Como en casi ninguna ciudad están todos los basureros dibujados, se agrega uno junto a cada
  paradero y a uno de cada dos bancos que no tengan uno a menos de 15 m (`"street_items":
  {"generated_bins": false}` lo apaga). Consulta aparte y opcional; topes `street_items.max` (600) y
  `max_bikes` (200). Nodos `WasteBins`, `BikeParking_*`, `PostBoxes` y `DrinkingFountains`.
  Nada cae sobre un tronco, dentro de un muro ni sobre la calzada: lo que OSM deja en medio de la calle pasa
  a la vereda más cercana, y un bicicletero se corre a lo largo de la vereda hasta caber, o lleva menos
  bicicletas (siempre al menos una), y solo va donde el suelo bajo él es casi plano (15 cm de desnivel). En
  una vereda más angosta que su fondo (1,8 m) no se pone.

Todo el mobiliario se apoya en el suelo sin atravesarlo, también al borde de la vereda o en pendiente,
y vale también para los modelos propios de `--models`. Lo que en la realidad sigue la pendiente, los autos
y los bicicleteros, se inclina con ella: se ajusta un plano al suelo bajo su planta y se sube lo justo para
que ninguna rueda quede bajo tierra (con un tope de 35 % de inclinación). Lo que se planta a plomo
(faroles, postes, semáforos, bancos, basureros, buzones) queda vertical, apoyado en lo más alto del suelo
bajo lo que lo toca.

![Autos estacionados en una calle empinada de San Francisco, inclinados con ella](docs/pendiente.jpg)

  ![Bicicleteros de Ámsterdam junto a los árboles del canal](docs/mobiliario.jpg)

Los letreros y toldos van en los nodos `Details_*` (sin colisión, fuera de la vista lejana de los mapas
por partes), con los materiales `ShopSigns` y `Awnings`; los autos en `ParkedCars_<modelo>_<color>`; los peatones en `Pedestrians_<silueta>_<tenida>`.

### Plazas, canchas y detalles de la calle

![Tumbas en filas en un cementerio, cancha de tenis, lomo de toro y poste con el nombre de las calles](docs/detalles.jpg)

Más cosas que OSM ya anota, con la misma regla en todo el mundo (regla `details`, apagada junto con
`--no-urban-details`):

- **Playas de estacionamiento** (`amenity=parking`): las líneas de cada puesto, justo donde se estacionan los
  autos de `--parked-cars`.
- **Canchas** (`leisure=pitch`): las líneas según `sport` (fútbol, básquetbol, tenis o pádel), con arcos, aros
  o red, y la carpeta del color de su `surface` (arcilla, cemento, sintética…); una de pasto queda de pasto.
- **Plazas de juegos** (`leisure=playground`): columpio, resbalín y balancín, uno por cada 70 m² (hasta cuatro).
- **Cementerios** (`landuse=cemetery`): lápidas y cruces en filas con pasillos, sin entrar a las capillas;
  tope `details.max_headstones` (3000).
- **Fuentes** (`amenity=fountain`): pileta de piedra con agua y un surtidor, del tamaño del área si OSM la dibuja.
- **Monumentos** (`historic=memorial`/`monument`, `tourism=artwork`): estatua sobre pedestal, obelisco,
  columna, escultura o estela según `memorial` y `artwork_type`. Las placas (`memorial=plaque`) y lo que está
  dentro de un edificio no se dibujan.
- **Lomos de toro** (`traffic_calming`): de lado a lado de la calzada, a franjas amarillas y negras.
- **Pasos a nivel** (`railway=level_crossing`): una cruz de San Andrés a cada lado, antes de los rieles.
- **Grifos** (`emergency=fire_hydrant`, del color de su `colour`), en la vereda aunque OSM los deje en la calle.
- **Accesos al metro** (`railway=subway_entrance`): un poste con un cubo azul, con el logo de la red (`network:wikidata` u
  `operator:wikidata` de la estación o del acceso, logo P154 de Wikidata) en las cuatro caras del cubo y el nombre
  de la estación más cercana (a 400 m o menos) en una placa bajo él; si el acceso está dentro de un edificio, el
  nombre va sobre el vano. Los andenes al aire libre llevan una placa con el nombre cada 45 m, legible desde el
  andén y desde el tren, con el logo al lado (regla `station_signs`). Sin estación con nombre cerca no se inventa
  ningún nombre.
- **Nombres de calle**: en cada cruce de dos calles con nombre, un poste en una esquina con dos placas, cada
  una a lo largo de su calle. Azules por omisión, verdes en Estados Unidos, Canadá y Australia, blancas en
  el Reino Unido (`street_names` en `country_styles`). Los nombres se escriben sin tildes; uno en otra
  escritura usa `name:en` o `int_name`, y si no hay, esa esquina queda sin poste.
- **PARE de Japón**: triángulo rojo con la punta hacia abajo (`stop_shape` en `country_styles`).
- **Números de casa** (`addr:housenumber` del edificio o de un punto en él): una placa azul con el número
  a 2,3 m del suelo, en la puerta si OSM la marca en el contorno, o si no en el muro que mira a la calle
  más cercana (`house_numbers` en `country_styles`: azul, blanca o negra; regla `details.house_numbers`).
  Nodo `HouseNumbers`; hasta 1500.
- **Torres y chimeneas** (`man_made`): mástiles y antenas de celosía (a franjas rojas y blancas desde 45 m),
  chimeneas de ladrillo, estanques de agua elevados, torres de hormigón y astas con su bandera, del alto
  de `height` o uno típico. Un mástil o un asta sobre un techo plano va arriba del edificio.
- **Paneles solares** (`generator:source=solar`): en filas inclinadas hacia el sol (al sur en el hemisferio
  norte, al norte en el sur), sobre los techos planos y en los campos solares. En un techo inclinado no se
  dibujan.
- **Escaleras al aire libre** (`highway=steps`): peldaños de unos 16 cm que suben con el terreno, con colisión.

Lo que viene de la consulta aparte (lomos, pasos a nivel, grifos, fuentes, monumentos, accesos al metro,
torres y paneles solares) es
opcional: si no responde, el mapa se hace igual. Todo va en los nodos `CityDetails-col`, `StreetDetails-col`,
`Structures-col` (con colisión), `SolarPanels`, `GroundLines`, `Courts-col`, `FountainWater` y `StreetNames`; los árboles, el pasto y el
mobiliario no se ponen encima.

### Grafitis y manchas de uso

Las superficies expuestas llevan desgaste (`mapgen/grime.py`), como calcomanías: cuadriláteros a 3 cm del muro,
todos con un mismo material semitransparente (`Grime`) y un atlas de pocas variantes dibujado por código.
**Grafitis**: firmas, letras infladas y piezas abstractas (trazos al azar, sin texto legible, marcas ni
nombres) a la altura de una persona en galpones, muros ciegos, muros de cierre, muros de viaductos y rampas
de puentes y pilares; en un medianero, sobre el techo del vecino bajo. Hay más junto a las vías férreas,
bajo y cerca de los puentes y en zonas industriales (`landuse=industrial|railway`), poco en vivienda y nada
en edificios emblemáticos o icónicos, templos, patrimonio, oficinas y vidrio ni frente a vitrinas.
**Manchas**: chorreo y hollín bajo la cornisa y en lo alto de los medianeros, escurrimiento bajo los
alféizares (donde están de verdad las ventanas de la fachada), tierra salpicada al pie de los muros y hollín
en pilares y frentes de puentes. Todo sale de la semilla del osm_id (o de la posición, en las estructuras), así
que el mismo mapa da siempre lo mismo. Va en los nodos `Grime_t*` (baldosas de 128 m que Godot deja de
dibujar a 260 m y que no dan sombra). Regla `grime`: `enabled`, `graffiti` y `stains` (multiplican la
densidad) y `max_decals` (tope, 8000).

También se pintan los cierres de hormigón generados junto a la vía. En edificios solo entran
paños industriales ciegos y medianeras expuestas. Los puntos de arte de OSM protegen las obras
y orientan la densidad del entorno. Cada dibujo es generado. Con `--rules`, usa
`{"grime":{"graffiti":0}}` para conservar solo las manchas o `{"grime":{"exclude_ids":[123,456]}}`
para proteger objetos de OSM. Ver [comparativas a cámara fija y cobertura](examples/graffiti/README.md).

**Desgaste según la edad** (`mapgen/weathering.py`). Cada edificio tiene una edad: la de OSM (`start_date`,
`building:start_date`, `construction_date`) o, si falta, una plausible según el tipo, el estilo de fachada y la
altura (torre de vidrio reciente, galpón de ladrillo o templo antiguos) mezclada con la mediana de los vecinos
con fecha a menos de 200 m; la variación sale del osm_id. El desgaste crece rápido los primeros decenios y luego
se estanca, y es casi nulo en lo nuevo y en el vidrio. Con él suben la suciedad salpicada en la parte baja (más
alta en lo viejo), el chorreo bajo cornisas y medianeros, el escurrimiento bajo los alféizares, las manchas de
humedad al pie y el desteñido del color de vértice del muro (salvo el color visto en fotos, que ya viene gastado).
El clima (`mapgen/climate.py`) decide el tipo: donde llueve, más regueros y humedad con verdín; donde es seco,
polvo terroso y más sol que destiñe. No agrega texturas: usa el atlas y el material `Grime`, teñidos por color de
vértice. `stats.building_ages` cuenta de dónde salió cada edad (`osm`, `vecinos`, `tipo`); se apaga con
`grime.weathering: false`.

## Color de fachadas desde fotos

La herramienta busca fotos a nivel de calle alrededor del punto, calcula qué edificio aparece en cada
parte de cada foto y toma de ahí el color del muro, descartando cielo, vegetación, ventanas y sombras.
Donde no hay fotos ni `building:colour`, el color sale de `mapgen/wallcolour.py`: el tono del material a la
vista si OSM lo dice (`building:material` o `building:facade:material` = `adobe`, `stone`, `sandstone`,
`limestone`, `granite`, `marble`…); si no, una paleta regional según el clima (pasteles en el trópico, blancos y
ocres en el Mediterráneo y el desierto, rojos y amarillos de tierra en el norte frío, grises y cremas en clima
templado), inclinada hacia lo cálido o lo neutro según el tono de los techos del barrio en la imagen satelital.
Dos edificios contiguos nunca toman el mismo color de la paleta, mientras que los bloques de un mismo conjunto
(mismo tipo, planta, alto y década de `start_date`, a menos de 22 m) comparten color con muy poca variación; lo
antiguo sale algo más oscuro y lo nuevo algo más claro. Todo es determinista por `osm_id`. El vidrio, el
ladrillo, el hormigón, el metal, la madera y los edificios emblemáticos con foto conservan su color. Con la regla
`buildings.colours_by_region: false` se vuelve a la paleta neutra de antes. Si el color visto es el de un
ladrillo a la vista (rojo, anaranjado o café de saturación y luz medias) y OSM no dice el material, la
fachada se dibuja de ladrillo (`stats.brick_from_photos`).

Lo que ni OSM ni las fotos dicen se puede fijar a mano, objeto por objeto, con la regla `tags` en el
archivo de `--rules`. Por ejemplo, el campus de Inacap en Camino Agrícola:

```json
{"tags": {"way/39611831": {"building:material": "brick"}}}
```

Sirve para cualquier etiqueta (`height`, `roof:shape`, `building:colour`…); un valor vacío la borra. Si
el objeto es un recinto y no un edificio (un campus, un hospital, un centro comercial), sus etiquetas
`building:*` y `roof:*` pasan a cada edificio de adentro que no diga otra cosa en OSM. Lo
mejor a la larga es agregarlo en OpenStreetMap, donde le sirve a todos.

- **Panoramax** se usa siempre; es abierto y no pide clave. Su cobertura es muy dispareja: buena en Francia y parte de Europa, escasa en casi todo el resto.
- **Mapillary** tiene mucha más cobertura. Crea un token gratuito en
  [mapillary.com/dashboard/developers](https://www.mapillary.com/dashboard/developers) y pásalo con
  `--mapillary-token`, en la variable `MAPILLARY_TOKEN` o en el campo «Fotos de Mapillary» de la interfaz.
  La herramienta no trae ningún token: cada persona usa el suyo. No se escribe en el `.glb` ni en el
  `.json`; la interfaz lo guarda en el navegador solo si marcas «Recordarlo».

De las fotos (de cualquiera de las dos fuentes) sale, además del color, lo que se ve en una columna
vertical de cada fachada:

- **Pisos:** el ritmo de ventanas y antepechos sobre la planta baja da la altura de piso (entre 2,6 y
  4,5 m). Si OSM no trae `building:levels`, la fachada se dibuja con esa altura (`levels_from_photos`).
- **Ventanas:** la fracción de la fachada que es hueco o vidrio elige el tipo de ventana de una vivienda:
  mucha, ventanas apaisadas; poca, verticales chicas (`windows_from_photos`).
- **Letreros:** el color saturado que domina entre 2,6 y 4,6 m, el letrero de la planta baja, pinta el
  letrero de los locales sin logo de ese edificio, con letras blancas o negras según se lean mejor.

## Suelo y techos de catálogo

La foto satelital trae pegado todo lo que había ese día: copas de árboles, autos, sombras, edificios
inclinados. Por eso **no se usa como textura**. Se usa como referencia, y el suelo se pinta con
texturas propias:

1. Si OpenStreetMap dice qué hay (un parque, una playa, una plaza, un cultivo, un estacionamiento), eso manda.
2. Si no, se mira la imagen alrededor de cada punto, ignorando edificios, calles, agua y sombras:
   verde es pasto, tonos cálidos son tierra o arena, gris es pavimento en ciudad y roca fuera de ella.
3. Donde la imagen no deja ver el suelo, se usa el más cercano; y si no hay ninguno, pavimento en ciudad
   o el suelo más común del área en el campo.

Cada suelo natural toma además el **tono del lugar** (pasto amarillento en zonas secas, tierra rojiza
donde lo es), sacado del color medio de la imagen, no de sus píxeles. Con los techos pasa lo mismo: el
tipo (tejas, metal, pizarra, plano) sale de `roof:material` o del color visto desde arriba, y la textura
es de catálogo.

### Materiales con relieve

Por omisión (`--ground tiled`) el suelo no es una imagen estirada sobre el terreno: cada tipo de suelo es
un **material que se repite** cada 2 m aproximadamente, con color, relieve (mapa de normales) y
rugosidad. Así se ve nítido aunque la cámara esté a la altura de una persona, y el archivo no crece con
el tamaño del mapa. El suelo más común de cada baldosa cubre todo el terreno y los demás van encima
como parches (`Ground_x_y`). Techos, calzadas, veredas y hormigón usan materiales del mismo tipo.

Las texturas son de [Poly Haven](https://polyhaven.com) y [ambientCG](https://ambientcg.com), ambas con
licencia CC0 (se pueden redistribuir sin condiciones). Se bajan la primera vez y quedan en la caché.
Sin conexión, o con `--no-download-textures`, se usan las texturas generadas por la propia herramienta.

Para usar las tuyas, pasa una carpeta con `--textures`. Cada material busca `nombre.jpg` (o `.png`),
y opcionalmente `nombre_normal.jpg` y `nombre_orm.jpg` (oclusión en rojo, rugosidad en verde, metal en
azul). Los nombres son: `grass`, `forest`, `scrub`, `farmland`, `dirt`, `sand`, `rock`, `gravel`,
`paved`, `concrete`, `snow`, `asphalt`, `sidewalk`, `roof_tiles`, `roof_slate`, `roof_metal`,
`roof_flat`, `container_steel` (contenedores) y `ship_paint` (barcos y grúas). Un archivo `sizes.json` (`{"grass": 3.0}`) indica cuántos metros cubre cada una.

Usa normales OpenGL (+Y). En lugar de `nombre_orm` puedes dar `nombre_ao`, `nombre_roughness`
y `nombre_metallic` en escala de grises. El ORM tiene prioridad. Los suelos y techos repetibles
completan los mapas que faltan. Ver [cobertura, excepciones y prueba en Godot](docs/pbr/README.md).

`--ground catalog` vuelve a la versión anterior: una imagen pintada por baldosa, con transiciones más
suaves entre suelos pero borrosa de cerca.

El `.json` informa qué proporción del suelo a la vista quedó con cada material (`ground.surfaces`). Como
la imagen ya no va dentro del modelo, el archivo no redistribuye fotos satelitales. Si prefieres el
resultado anterior, `--ground satellite` (o la casilla «Foto satelital» en la interfaz) lo recupera.

## En cualquier país

![Westminster en Londres y la isla de la Cité en París](docs/mundo.jpg)

- **Lado de conducción.** Se deduce del país del punto elegido (Reino Unido, Japón, India, Australia y
  otros circulan por la izquierda), y decide dónde van semáforos y paraderos. Se puede fijar con la regla `driving_side`.
- **Nombres en cualquier idioma y alfabeto.** Los edificios emblemáticos se emparejan con Wikidata
  comparando todos sus nombres (`name`, `name:en`, `name:ja`…), con o sin acentos.
- **Medidas.** Se entienden alturas y anchos en metros o en pies.
- **Calidad según el lugar.** El resultado depende de cuánto detalle tenga OpenStreetMap ahí: en una ciudad
  europea o japonesa hay alturas, techos y árboles; en una zona poco mapeada habrá calles y pocos edificios,
  y el suelo saldrá casi entero de la lectura de la imagen.

## Donde OpenStreetMap tiene pocos datos

En muchas zonas rurales OSM solo trae los caminos. Para que el modelo no salga vacío, lo que falta se completa así:

- **Edificios:** se consultan las plantas del catálogo abierto *Global ML Building Footprints* (más de mil
  millones de edificios de todo el mundo, detectados automáticamente en imágenes aéreas). Solo se agregan
  las que no coinciden con un edificio de OSM. Las pequeñas se tratan como casas, con techo a cuatro aguas.
- **Árboles:** las copas se reconocen en la imagen (verde oscuro y rugoso, frente al pasto, que es liso)
  y se planta un árbol cada 7 m dentro de ellas (9 m en ciudad). La especie por omisión depende de la
  latitud: palmeras solo en zonas cálidas y más coníferas lejos del ecuador.
- **Caminos:** fuera de la ciudad, un camino menor sin etiqueta `surface` se mira en la imagen; si se ve
  claro o terroso queda de ripio, sin demarcación.
- **Entorno rural:** sin veredas ni faroles salvo que OSM los indique (`sidewalk`, `lit=yes`), y el suelo
  sin datos no se asume pavimento. El entorno se deduce de cuánto hay construido; se puede fijar con la regla `context`.

![Zona rural de Chiloé: imagen de referencia y modelo generado](docs/rural.jpg)

A la izquierda, la imagen que se usó como referencia; a la derecha, el modelo. En OSM esta zona solo tenía
los tres caminos: las 22 casas salieron del catálogo de huellas y los 2.843 árboles, de la lectura de la imagen.

## Edificios emblemáticos

Los edificios que la gente reconoce se tratan aparte. La herramienta los detecta por sus etiquetas de
OpenStreetMap (y por el recinto que los contiene: todo lo que está dentro de un hospital, un campus,
un aeropuerto o un puerto hereda el tipo) y les da:

| Tipo | Fachada |
|---|---|
| Templos, edificios cívicos, museos y patrimonio | Piedra con ventanas en arco y cornisas |
| Hospitales y educación | Institucional, con franjas de ventanas |
| Centros comerciales y supermercados | Muros ciegos con vitrinas en la planta baja |
| Terminales, estaciones y hoteles | Vidrio y paneles |
| Puertos y hangares | Industrial |

Además busca cada edificio en **Wikidata**, por su etiqueta `wikidata` o, si no la tiene, por nombre y
cercanía (hasta 250 m). De la ficha salen la altura y los pisos cuando OSM no los trae, el material
(ladrillo, piedra, vidrio…), el estilo arquitectónico y una **foto de referencia** de Wikimedia Commons.
De esa foto se toma el color de la fachada, siempre que sea una foto exterior de día. El orden de
confianza para el color es: etiqueta de OSM, foto de referencia, fotos de calle, paleta.
La altura de Wikidata se lee normalizada (en metros aunque se haya cargado en pies).

**Qué le falta a cada uno.** En el `.json`, cada edificio de `landmarks` trae `missing` (lo que no se
supo: altura, material, color, forma del techo, enlace a Wikidata, con la etiqueta de OSM que lo diría),
`data_score` (de 0 a 1) y `edit_url`, que abre el editor de OpenStreetMap justo ahí. Agregar esos datos
en OSM mejora el mapa de todos, y la próxima generación ya los usa. Las `notes` avisan cuántos están
incompletos.

![Centro histórico: fachadas de piedra en los edificios patrimoniales y vidrio en las torres](docs/emblematicos.jpg)

Los **techos** dejan de ser siempre planos: se respeta `roof:shape` de OSM (dos aguas, cuatro aguas,
pirámide, cúpula, bóveda, un agua, mansarda, holandés...), con `roof:height`, `roof:levels` y `roof:angle`, y, donde falta, una
regla por tipo (`buildings.default_roofs`): iglesias a dos aguas, casas a cuatro aguas. Plantas muy
grandes, muy altas o muy irregulares quedan planas. Los techos de aguas rectas se construyen como planos
exactos sobre el rectángulo que envuelve la planta (dos triángulos por agua en una casa rectangular);
si la planta es demasiado irregular para eso, se vuelve al método general o al techo plano.

Además:

- **Casas sin tipo.** Un edificio `building=yes` chico y bajo se trata como casa (techo inclinado) fuera
  de la ciudad; dentro de ella, solo si desde arriba se ve un techo de tejas.
- **El techo normal depende del clima** (ver [Vegetación según el clima](#vegetación-según-el-clima)):
  plano en el desierto cálido, a dos aguas y más empinado donde nieva, a cuatro aguas y más tendido en el
  trópico. Se desactiva con la regla `buildings.roofs_by_climate: false`.
- **Techos variados** (`mapgen/roofs.py`). También se arman la mansarda (`mansard`), el holandés
  (`half-hipped`), el de granero (`gambrel`) y el de cumbrera corrida (`saltbox`), como mínimo de varios
  planos exactos; `roof:orientation=across` y `roof:direction` giran la cumbrera (y en un techo de un agua
  dejan el lado bajo hacia donde mira). `roof:material` elige teja, calamina/zinc (`metal`, `tin`, `zinc`,
  fibrocemento), pizarra, tejuela asfáltica (`asphalt_shingle`, o `asphalt` en un techo inclinado), losa de
  hormigón, membrana, paja, vidrio o techo verde, y `roof:colour` el color. Si OSM no dice nada, cada casa
  (con semilla por `osm_id`) varía la forma que da la regla (dos o cuatro aguas, holandés, pirámide si es
  cuadrada, un agua si es un anexo chico, granero en climas fríos); las naves y galpones de hasta 2.500 m²
  pueden ser de dos aguas bajas o de bóveda. El material sale del tono que se ve desde arriba (rojizo: teja;
  gris claro parejo: zinc; oscuro: tejuela o pizarra; losa plana clara: hormigón), del tamaño (las naves
  grandes y los galpones nunca llevan teja) y, sin imagen, del clima, con un color típico del material. La
  pendiente sigue al material: baja en el zinc, más empinada en la pizarra, la tejuela y la paja. Las
  texturas nuevas (tejuela, losa, paja, vidrio; la calamina con relieve) son un material por tipo, compartido
  por todos los edificios. Los techos de iconos, hitos y techos sueltos no cambian de forma.
- **Partes elevadas.** `min_height` y `building:min_level` levantan la parte y se cierra por abajo.
- **Zócalo comercial.** Si el edificio trae `shop=*`, es `retail`, `commercial` o `supermarket`, o tiene un
  restaurante, café, banco u hotel, su primer piso lleva vitrinas con letrero. También vale un punto de
  comercio dibujado dentro del edificio, cuando la consulta de OSM los incluye.
- **Detalles de techo.** Pretil en los techos planos, y cajas de equipos (y la sala de ascensores en los
  altos) sobre los techos planos grandes: 10 triángulos por caja.

![Techos a dos y cuatro aguas, pretiles, equipos de techo y vitrinas](docs/techos.jpg)

Todo lo de esta lista se quita con `--no-roof-details`. Los edificios emblemáticos no reciben pretil ni equipos.

### Iglesias, mezquitas, rascacielos, malls y monumentos

Además del material y el color, cada edificio icónico recibe las piezas que lo hacen reconocible, por
reglas que sirven en cualquier país (detalle en [docs/reglas.md](docs/reglas.md#edificios-icónicos-buildingsiconic)):

- **Templos.** Campanarios con vanos y remate según el estilo (aguja gótica, cúpula barroca, bulbo
  ortodoxo), cúpula sobre el crucero, portal y rosetón; mezquitas con cúpula sobre tambor y minaretes;
  pagodas y aleros en Asia oriental; shikhara en los templos hindúes. Si OSM ya dibuja la torre, se usa esa
  y recibe los vanos del campanario y su remate.
  Una iglesia de planta redonda o muy irregular (circular, octogonal, en cruz muy abierta), que no tiene
  nave que seguir, lleva el campanario en el contorno del lado de la calle, medio metido en el muro.
  Las cúpulas y bulbos (`roof:shape=dome` u `onion`) sobre una planta redonda, típicamente una parte
  de edificio dibujada en OSM, se dibujan como sólidos de revolución, lisos, y el bulbo ensanchado sobre
  su base como uno de verdad, con pináculo.
- **Rascacielos.** Retranqueos, vestíbulo de doble altura, aguja, antena o helipuerto, y una corona
  iluminada de noche.
- **Centros comerciales.** Marquesina y acceso vidriado hacia la calle, el nombre en grande, bolardos,
  claraboyas o estacionamiento en el techo. Los mercados cubiertos llevan techo metálico con linterna vidriada.
  Los estadios (`leisure=stadium`, `building=stadium`/`grandstand`) llevan graderías en pendiente hacia la cancha,
  filas de asientos y torres de iluminación: 4 en las esquinas, 6 desde 15.000 espectadores y 8 desde 40.000
  (`capacity`; sin ese dato, según el tamaño de las graderías). Con `covered=yes` las graderías llevan techo
  sobre pilares; con `covered=partial`, solo las de los costados largos.
- **Monumentos.** Estatuas con brazos y piernas, estatuas ecuestres, obeliscos y columnas sobre gradas,
  con placa de bronce, cadenas y focos que los iluminan de noche. Las estatuas colosales van a su altura
  sobre el edificio que les sirve de pedestal. Los arcos de triunfo tienen su vano.
- **Torres de vidrio.** Si OSM dibuja la punta como un techo inclinado muy alto, se ve como fachada.

![Mezquita en El Cairo, rascacielos con retranqueos en Nueva York, catedral en Mumbai y monumentos](docs/iconicos.jpg)

`stats.iconic_buildings` en el `.json` lista cada uno con su tipo, estilo y piezas.

El `.json` lista cada edificio emblemático con su enlace a la foto y a la categoría de Commons con más
fotos, pensado para quien quiera reemplazarlo después por un modelo hecho a mano. Con `--save-references`
las fotos quedan además en una carpeta junto al modelo; cada una tiene su propia licencia y autor.

## Agua a nivel

![Río a nivel entre sus muelles, y vegetación mediterránea con cipreses](docs/agua_clima.jpg)

La elevación abierta trae ruido sobre el agua y en las orillas. Antes de construir nada, cada cuerpo de
agua recibe su nivel y el terreno se corrige bajo él (`mapgen/water.py`):

- **Mar, lagos, embalses, estanques y canales** quedan planos, a un solo nivel por cuerpo: la parte baja
  de lo que se lee en la orilla (o el interior, si la elevación ya lo trae plano). El mar va a 0, salvo
  que la costa se lea lejos de 0 (un mar interior). Aguas comunicadas por un cauce, o separadas solo por
  un puente, comparten nivel si sus lecturas difieren menos de 2,5 m.
- **Ríos y esteros** siguen un perfil que solo baja a lo largo del cauce, sin los escalones del ruido.
  En ríos anchos se limita la pendiente (un río de 60 m de ancho no baja 2 m en una cuadra), pero un
  salto de más de 3 m se respeta.
- **Anchos imposibles:** un cauce dibujado como línea con un `width` mayor que lo creíble (120 m un canal,
  1500 m un río, 30 m un arroyo o una acequia) es un error de unidades en OSM, como `width=3000` en
  milímetros, y se usa el ancho típico; antes inundaba el mapa entero.
- **Las orillas calzan:** toda celda del terreno que toca agua queda al nivel del agua, así no hay huecos
  ni agua que trepe una ladera. El fondo sigue hundido bajo el agua abierta.
- **Costa baja** (`mapgen/coast.py`): junto al mar la elevación suele leer la explanada de un puerto, un
  malecón o una playa más de diez metros sobre su altura real, y al poner el mar a 0 quedaba un acantilado
  que no existe. Donde la orilla es construida (calles, vías, edificios o un puerto a menos de 30 m, un
  muelle, un rompeolas, la arena, o una orilla recta de 60 m o más con la ciudad a menos de 150 m), el
  terreno baja hasta unos 2 m sobre el agua y vuelve suavemente a la elevación original a 200 m tierra
  adentro. La costa natural y los acantilados (más de 25 m sobre el mar) quedan como estaban. Regla
  `terrain.coast`; el resumen trae `coast_lowered_m` y `coast_max_drop`.

El resumen trae `"water"` con el nivel de cada cuerpo. `--no-level-water` vuelve al agua apoyada tal cual
sobre la elevación.

### Muelles, superficie del agua y botes

![Muro de muelle en el Támesis y botes amarrados en Port Vell, Barcelona](docs/muelles.jpg)

**Muelles verticales.** En la ciudad, donde el agua (de al menos 4 m de ancho) toca suelo duro (calles,
edificios, plazas, `man_made=quay` o `embankment`), la orilla deja de ser un talud: el suelo llega plano
hasta el canto y ahí cae un muro de piedra hasta bajo el agua (`mapgen/quays.py`). La altura del canto es
la del suelo a 9 m tierra adentro, entre 0,8 y 3 m sobre el agua. Parques, playas, humedales, pasto y
bosque a la orilla conservan su talud natural, salvo que un `man_made=quay` corra a menos de 4 m, y donde el muro termina baja hasta el agua en 6 m (salvo en el
borde del mapa, donde el muelle sigue más allá). El muro es del material que anota OSM en el muelle o en el muro
que corre junto a él (`material` o `wall:material`: ladrillo, piedra, hormigón, madera o acero); sin dato,
de sillares, o de ladrillo si casi un tercio de los edificios lo es, con una franja oscura y verdosa donde se moja, y un remate de hormigón. Ningún suelo ni
pavimento se extiende sobre el agua ni hace rampa desde lo alto del muelle hacia el fondo. Los muros y muros de
contención de OSM que corren a menos de 3 m de un muelle ya dibujado no se repiten, y ningún cierre se levanta
dentro del agua; las barandas sí se dejan. Nodos `QuayWalls*`; el resumen trae `quays_m`, `quay_runs` y `quay_materials`.
`"quays": {"enabled": false}` lo apaga.

**Superficie del agua.** El material `Water` lleva un mapa de normales de olas cruzadas que se repite cada
8 m, oscuro y poco rugoso, así refleja el cielo y brilla con el sol.

**Botes amarrados, solo donde OSM lo dice.** Una consulta aparte y opcional trae las marinas
(`leisure=marina`), los bordes de amarre (líneas con `mooring=*`) y los amarres sueltos (puntos con
`mooring=*` o boyas `seamark:type=mooring`). En una marina los botes van de punta contra cada pantalán
(`man_made=pier`) que cae dentro, a ambos lados; si no tiene pantalanes mapeados, de costado a lo largo de su
orilla. En un borde de amarre van de costado, uno tras otro, del lado del agua, y si el agua es más angosta
que 14 m (un canal), son barcazas largas. Cada bote cabe entero en el agua, no se monta en un muelle ni en
otro bote y flota a su nivel. Hay velero, lancha y barcaza, en cuatro colores de casco. Nodos
`Boats_<forma>_<color>` (material `BoatHull`), lista `boats` en el JSON de mobiliario y `"boats"` en el
resumen; tope `boats.max` (400). Donde OSM no marca amarres no aparece ningún bote.

### Puerto: barcos, contenedores y grúas

![Puerto de Valparaíso: la foto satelital (arriba a la izquierda) y lo generado: grúas pórtico y pilas de contenedores en el terminal, buques de la Armada abarloados junto al molo y un granelero](docs/puerto.jpg)

Los barcos y los contenedores no están en OpenStreetMap (se mueven), pero se ven en la foto satelital, así
que se leen de ahí (`mapgen/harbour.py`, reglas en `docs/reglas.md`):

- **Barcos:** sobre el mar o una dársena, cada mancha alargada que no es agua (de 10 a 400 m, mucho más
  larga que ancha) es un barco de ese largo, ancho y rumbo. Los abarloados se separan, y la pluma de una grúa
  sobre el agua no cuenta como barco. Por su forma y su color se dibuja de uno de cinco tipos:
  - **portacontenedores** (cubierta de colores vivos): filas de contenedores en cubierta, caja por caja;
  - **granelero** (de 90 m o más): tapas de escotilla del color visto desde arriba y, en la mitad de ellos,
    grúas de cubierta;
  - **buque gris** (largo, fino y gris de punta a punta, como uno de guerra o de patrulla): superestructura
    al medio con hangar, mástil, cañón a proa y cubierta de vuelo a popa;
  - **carga general** (de 30 a 90 m): escotillas bajas y un palo de carga;
  - **bote** (menos de 30 m): caseta y mástil.

  Todos llevan casco con arrufo (la proa más alta), borda, la franja roja de la obra viva en la línea de
  flotación y, los mercantes, la casa a popa en pisos con su franja de ventanas, puente con alerones,
  mástil de radar, chimenea y botes salvavidas naranjos.
- **Contenedores:** en un terminal de contenedores (o un puerto), pilas de 1 a 4 cajas de 40 pies, solo en
  bloques, nunca sobre calles, vías, edificios ni bajo el pórtico de las grúas. La caja de arriba tiene el
  color que se ve en la foto; las de abajo, colores de flota (rojo, azul, verde, naranjo, beige, gris...).
  Cada caja tiene costados corrugados, rieles, cantoneras y, en un extremo, las puertas con sus cuatro barras
  de cierre.
- **Grúas pórtico:** una cada 100 m a lo largo del borde de cada terminal de contenedores que da al agua:
  pórtico de cuatro patas sobre carros de ruedas, pluma doble sobre el agua con su contrapluma, torre en A
  con tirantes, carro con cabina y sala de máquinas; todas de un mismo color por puerto (azul, rojo, blanco
  o naranjo).

**Texturas.** Los contenedores usan el acero corrugado
[CorrugatedSteel005](https://ambientcg.com/view?id=CorrugatedSteel005) y los barcos y grúas el metal pintado
[PaintedMetal012](https://ambientcg.com/view?id=PaintedMetal012), ambos de ambientCG con licencia CC0.
Con el corrugado se arma un atlas de contenedor (costado, techo, puertas y frente) casi blanco, que cada
caja tiñe con su color; la pintura se usa con el desgaste suavizado, como la de un barco en servicio. Se
bajan la primera vez y quedan en la caché; sin red se generan por código. Con `--textures` se reemplazan
con `container_steel.jpg` y `ship_paint.jpg` (más `_normal` y `_orm`).

Todo va en el nodo `Harbour`, con dos materiales: `ShipPaint` (barcos y grúas) y `Container`. El resumen
trae `ships`, `ship_kinds`, `container_ships`, `container_stacks` y `port_cranes`. Se apaga con `"harbour": {"enabled": false}`.

## Vegetación según el clima

Qué árboles hay, de qué tamaño y cuán juntos depende del lugar. Sin descargar nada, `mapgen/climate.py`
clasifica el punto en una de once clases (tropical húmedo, sabana, desierto cálido, estepa, mediterráneo,
subtropical, templado, frío de coníferas, cerca del límite de los árboles, alta montaña, polar) con:

1. la latitud y la altura (temperatura media estimada y altura hasta donde crecen árboles);
2. una tabla de las grandes regiones secas, mediterráneas y de sabana del mundo;
3. lo que se ve en el lugar: fuera de la ciudad, si casi todo el suelo natural es tierra, arena o roca,
   la clase se seca un paso; si es verde en una región seca (un oasis, un valle regado), se humedece un paso;
4. las etiquetas de OSM: `species`, `genus`, `taxon` y `leaf_type` de cada árbol o bosque **siempre
   mandan** para ese árbol, y si hay ocho o más etiquetados, la mezcla de los demás se acerca a ellos.

Cada clase define dos mezclas: lo que crece solo (bosques, árboles vistos en la imagen fuera de la ciudad)
y lo plantado (calles, parques, árboles sueltos). Además de hoja ancha, conífera y palmera hay tres
formas nuevas de pocos triángulos: **ciprés o álamo** (angosto y alto), **acacia** (copa ancha y plana, de
clima seco) y **matorral**, que también llena las áreas `natural=scrub`, `natural=heath` y
`natural=shrubbery`. El matorral lleva ramilletes de hojas caladas sobre un relleno oscuro, como las copas.

![Cantero de flores y arbustos en el borde de un jardín, en Londres](docs/jardines.jpg)

**Jardines y canteros.** En el borde interior de cada parque y jardín (`leisure=park`, `leisure=garden`)
van grupos de arbustos, con tramos vacíos que cambian a lo largo del borde (más tupidos en los jardines);
nunca sobre senderos, calles ni edificios. Los canteros (`landuse=flowerbed`) son tierra con flores de
varios colores.

El resumen explica la decisión:

```json
"vegetation": {
  "climate": "mediterranean", "climate_name": "mediterráneo", "estimated_mean_temperature_c": 11.1,
  "why": ["latitud 43.4° N y 290 m de altura: unos 11 °C de media anual", "dentro de una región de clima mediterráneo"],
  "wild_mix": {"broadleaf": 0.46, "shrub": 0.22, "conifer": 0.2, "cypress": 0.12},
  "planted_mix": {"broadleaf": 0.5, "cypress": 0.2, "conifer": 0.15, "palm": 0.15},
  "planted": {"broadleaf": 1184, "shrub": 619, "conifer": 509, "cypress": 311}
}
```

Si la clasificación no convence, `--climate` la fija a mano (`temperate`, `arid_hot`, `tropical_wet`…).

## Árboles, mobiliario y modelos propios

![Palmeras, árboles de hoja ancha y coníferas](docs/arboles.jpg)

**Variedad: forma, tono, tamaño y hileras** (`mapgen/trees.py`). Los de hoja ancha tienen tres formas de copa:
redonda, ovalada (más alta que ancha) y extendida (ancha y achatada); con el ciprés (columnar), la palmera, la
conífera y la acacia son seis portes. La forma y el tono del follaje (oscuro, medio, claro u oliva) salen del
género en `genus`/`species` (un plátano se abre y es claro, un tilo es ovalado, un olivo es oliva) o, si no está,
de `leaf_cycle` y de la zona climática, con semilla por `osm_id`. El tono cambia solo el color por vértice:
cada combinación es otra malla con los mismos materiales, compartida por todas sus copias (nodos
`Trees_broadleaf_spreading_light_1`…). El tamaño sigue `height`; si falta, `circumference` (perímetro del
tronco) da la edad y la altura, y `diameter_crown` el ancho de la copa; sin datos, una edad por semilla dentro
del rango del clima, con copas más angostas en los jóvenes. Cada `natural=tree_row` y cada cuadra con arbolado
de calle lleva una sola especie, forma, tono y casi la misma edad, y las hileras van a distancia regular según
el porte (4 m los cipreses, 6 m las palmeras, 8 a 10 m los de hoja ancha), centradas en su tramo.

**Especies, edad y estación.** Sin `species` ni `genus`, la especie sale de una tabla por clima con lo que de
verdad se planta en veredas y en parques (plátanos, tilos y arces en clima templado; melias, almeces, encinas y
algunas palmeras en el mediterráneo; jacarandás, lagerstroemias y alcanforeros en el subtropical; palmeras
datileras y algarrobos en el desierto; abedules y piceas en el frío). Las palmeras solo están en las tablas de
climas cálidos. Una calle lleva la misma especie en toda la cuadra; los árboles sueltos de OSM sin especie que
bordean una misma calle (tres o más) se tratan como su hilera; en un parque cada árbol tiene su especie y su
edad. Algunas hileras de calle (y los árboles con `start_date` reciente, `height` menor de 4 m o en una calle
con `start_date` reciente) son árboles recién plantados, de 2,6 a 4 m, con tutor de madera (nodo `TreeStakes`).
Los de hoja caduca (`leaf_cycle`, la especie o el género, o la proporción del clima) cambian con la estación
del hemisferio: brote verde claro en primavera, amarillo, rojo o pardo en otoño según el género (material
`LeafCardsAutumn`) y sin hojas en invierno. Las coníferas, palmeras y cipreses no cambian, ni nada en el
trópico. La fecha es `--fecha AAAA-MM-DD` (o `--date`); sin ella, el mes de `--mes`; sin ninguno, todos con hojas (así un mapa no sale distinto según el día en que se genera). El
resumen la anota en `"vegetation": {"season": {"date", "hemisphere", "name", "foliage"}}`. Arreglo de paso:
«Carpinus» ya no se toma por un pino ni «Robinia pseudoacacia» por una acacia.

**Copas que no se borran de lejos.** Cada lámina de hojas tiene su cara de atrás con vértices propios, 4 mm
detrás de la de adelante. Antes compartían vértices: la simplificación automática de Godot (LOD), que se genera
al importar si el `.glb.import` no está, veía una malla cerrada y sin volumen y la quitaba entera "sin error",
incluso de cerca: quedaban palmeras en palos y copas reducidas al relleno poliédrico con las ramas al aire.
Ahora se ven igual con o sin el `.import`. Las ramas de los árboles de hoja ancha terminan dentro de la copa y
el relleno es una esfera más fina. Los tubos (troncos, ramas, postes, faroles) se arman en el orden de vértices
de glTF, con la cara hacia afuera.

**Troncos y alcorques.** El grosor del tronco sigue la altura y la especie: un árbol de calle de 9 m tiene un
tronco de unos 35 cm, una conífera de 12 m unos 40 cm, una palmera de 11 m unos 45 cm, y la base apenas se
abre. Al pie de cada árbol plantado en suelo duro a menos de 12 m de una calle (no en pasto, parque, bosque ni
tierra) va un alcorque: un cuadro de tierra de 1,2 m con borde de piedra, o en tres de cada diez una rejilla de
fierro, alineado con la calle. Se achica para no tocar la calzada ni un edificio, se omite si no cabe (menos de
70 cm) o si el suelo bajo él tiene un escalón, y sigue la pendiente. Nodos `TreePits` y `TreePitGrates`
(material `TreePits`); `"street_trees": {"pit": 0}` los apaga.

![Árboles de calle en París con su alcorque de tierra o rejilla](docs/alcorques.jpg)

High y ultra usan la [biblioteca CC0 incluida](docs/asset-library/README.md) de Poly Haven.
Para conservar los modelos por código, usa `"asset_library": false` en las reglas. Tus modelos tienen prioridad.
Deja archivos `.glb` en una carpeta y pásala con `--models`:

| Archivo | Reemplaza | Orientación esperada |
|---|---|---|
| `tree_broadleaf.glb`, `tree_broadleaf_2.glb`, `tree_broadleaf_3.glb` | Árboles de hoja ancha | — |
| `tree_conifer.glb`, `tree_conifer_2.glb` | Coníferas | — |
| `tree_palm.glb`, `tree_palm_2.glb` | Palmeras | — |
| `tree_cypress.glb`, `tree_cypress_2.glb` | Cipreses y álamos | — |
| `tree_acacia.glb`, `tree_acacia_2.glb` | Acacias y otros árboles de clima seco | — |
| `shrub.glb`, `shrub_2.glb`, `shrub_3.glb` | Matorrales | — |
| `lamp.glb` | Faroles de poste con brazo (calle, avenida, autopista); `lamp_<estilo>.glb` reemplaza un estilo | Brazo hacia +X |
| `traffic_light.glb` | Semáforos | Luces hacia −X |
| `bench.glb` | Bancas | Respaldo hacia −Z |
| `bus_shelter.glb` | Paraderos | Abierto hacia +Z |
| `bollard.glb` | Bolardos | — |
| `tree_pit.glb`, `tree_pit_grate.glb` | Alcorques (1 m de lado, se escalan) | Lados paralelos a X e Y |

Los modelos van con Y hacia arriba, en metros y con la base en el origen. Los árboles se escalan a la
altura de cada ejemplar. Se leen mallas estáticas con texturas PBR PNG/JPEG incrustadas, UV, tangentes,
alfa y emisión. Se conservan los factores glTF tanto si los mapas de oclusión y rugosidad-metal
comparten imagen como si van separados. No se importan animaciones ni huesos.

## Sin conexión y con mala red

Todo lo que se baja queda en la caché (`.mapgen-cache`, o la carpeta de `--cache-dir`), así que
regenerar un lugar no vuelve a usar la red.

- **`--offline`** no toca la red: usa solo la caché y, si falta algo esencial, lo dice de inmediato.
- **Servidores saturados:** cada descarga se reintenta con esperas crecientes y respetando lo que pida
  el servidor. OpenStreetMap se consulta en cuatro espejos; si el área entera no sale, se pide por
  cuartos y se une.
- **Descargas cortadas:** una imagen incompleta se descarta y se vuelve a pedir, y un archivo dañado
  en la caché se repara solo.
- **Lo accesorio no bota la generación.** Sin elevación el terreno sale plano; sin imagen satelital el
  suelo sale de OpenStreetMap; sin fotos o sin el catálogo de huellas el modelo sale igual. Cada caso
  queda anotado en `notes` del `.json`. Solo OpenStreetMap es indispensable.
- El `.json` trae en `network` cuánto salió de la caché, cuánto se descargó, los reintentos y las fallas.

## Archivos livianos

El `.glb` guarda cada dato en el formato más chico que no cambia lo que se ve:

- los vértices repetidos se unen;
- el color por vértice va en un byte por canal, las UV en 16 bits cuando caben entre 0 y 1, y los
  índices en 16 bits en las mallas de menos de 65.536 vértices;
- las copias de árboles y mobiliario (fundidas o con `--instancing`) se reparten en grupos de 150 m
  como máximo (bajo un nodo con el nombre de siempre, `Trees_broadleaf_1/Trees_broadleaf_1_00`…): el
  motor deja de dibujar los grupos que quedan fuera de la vista;
- con `--instancing`, los sectores del mismo modelo de vegetación, mobiliario estático o equipo de azotea comparten una malla en Godot
  y conservan su visibilidad independiente. Ver [prueba de rendimiento e integración](docs/godot/sectores.md);
- lo chico lleva en sus `extras` una distancia de dibujo (`mapgen_range`) y si proyecta sombra
  (`mapgen_shadow`): pasto 80 m, alcorques 120 m, bolardos 150 m, basureros y bicicleteros 180 m,
  peatones 160 m, bancas 220 m, autos estacionados 450 m, botes 700 m; pasto, alcorques y bolardos sin sombra. Con el
  complemento de Godot pasan a `visibility_range_end` y `cast_shadow` al importar;
- donde hay bosque, los modelos que más se repiten se simplifican hasta que todas las copias sumen
  cerca de `--copy-triangles` triángulos (500.000). Cada modelo conserva al menos un cuarto de sus
  triángulos y no se tocan bordes ni costuras. `--copy-triangles 0` lo desactiva.

Solo se usan formatos del núcleo de glTF 2.0. Posiciones y normales siguen en 32 bits: reducirlas
exige la extensión `KHR_mesh_quantization`, y Godot 4.5 se niega a abrir los archivos que la piden.

Medido con `--no-photos` (antes → ahora):

| Lugar | Radio | Antes | Ahora |
|---|---|---|---|
| Toscana, campo con bosque | 300 m | 80,6 MB | 35,5 MB |
| Chiloé rural | 300 m | 62,7 MB | 30,6 MB |
| Sídney, costa | 300 m | 19,4 MB | 15,7 MB |
| Santiago centro | 200 m | 14,5 MB | 12,0 MB |

En ciudad, más de la mitad de lo que queda son las texturas (7 a 10 MB: unas 35 a 45 imágenes de
1024 px). `--texture-size 512` las deja en cerca de un cuarto. Para bosques, lo más liviano sigue
siendo `--instancing` con el complemento de Godot.

### Rendimiento en Godot

Medido en París (Pont Neuf, 300 m de radio, Forward+), con el complemento activado:

| Vista | Antes: llamadas de dibujo / triángulos / dibujos de sombra | Ahora |
|---|---|---|
| A pie de calle | 153 / 613.000 / 617 | 279 / 302.000 / 972 |
| Desde lo alto | 200 / 407.000 / — | 389 / 306.000 / 478 |

A pie de calle se dibuja la mitad de triángulos: los grupos lejanos de árboles y mobiliario quedan
fuera de la vista o de su distancia de dibujo. Hay más llamadas de dibujo (son grupos más chicos),
pero cada una es liviana. Sin el complemento el mapa se ve igual; solo no se recortan las distancias.

**Oclusores.** Cada edificio de 5 m o más y 40 m² o más aporta una caja simple, metida 40 cm dentro de sus
muros y del piso al alero, al nodo `BuildingOccluders-occonly`. Godot la importa como `OccluderInstance3D`
(también el cargador por baldosas), y con *Proyecto → Configuración → Renderizado → Occlusion Culling →
Use Occlusion Culling* activado deja de dibujar lo que queda detrás de una manzana: a pie de calle, casi
todo el resto de la ciudad. Se apaga con la regla `occluders.enabled`.

## Mapas grandes por partes

Un mapa de varios kilómetros en un solo `.glb` obliga al motor a cargarlo y dibujarlo entero. Con
`--tiles` se escribe en partes:

```bash
mapgen generate --radius 2000 --tiles 250 -o output/ciudad.glb -- -33.4376 -70.6512
```

En vez de `output/ciudad.glb` queda la carpeta `output/ciudad/`:

- `tile_X_Y.glb`: una baldosa completa, con sus colisiones (`-col`), árboles, mobiliario y luces. Los
  nodos se llaman igual que en el mapa de un solo archivo.
- `tile_X_Y_lod.glb`: la misma baldosa para ver de lejos: suelo, agua, calles, veredas, puentes y
  edificios, sin colisiones, árboles ni mobiliario (cerca de la mitad de los triángulos en ciudad).
  El suelo es idéntico al de la versión completa, así que no se abren grietas entre una y otra.
- `textures/`: las texturas, una sola copia para todas las baldosas.
- `tiles.json`: el índice. Cada baldosa trae sus índices `x`, `y`, sus archivos, su caja (`min`, `max`,
  en ejes de Godot), triángulos y peso.

Las baldosas siguen una grilla fija anclada en el punto elegido: la baldosa (x, y) cubre de x·lado a
(x+1)·lado hacia el este y de y·lado a (y+1)·lado hacia el norte, con índices que pueden ser negativos
(`tile_m1_0.glb` es la (−1, 0)). Conviene que el radio sea múltiplo del lado, para que las baldosas
del borde queden completas. Todas vienen en su lugar: se cargan sin moverlas. El `.json` de metadatos
(`output/ciudad.json`) se escribe igual que siempre.

Medido en Santiago centro con radio 1000 m y baldosas de 250 m: 64 baldosas, 76 MB las completas,
38 MB las livianas y 9 MB de texturas compartidas.

### En Godot

Copia la carpeta dentro del proyecto (Godot importa cada baldosa y reutiliza las texturas), agrega un
`Node3D` con el script `addons/mapgen/mapgen_streamer.gd`, indica el `tiles.json` en `manifest` y el
jugador o la cámara en `target`:

| Propiedad | Para qué | Por omisión |
|---|---|---|
| `near_distance` | Hasta esta distancia las baldosas se cargan completas | 300 m |
| `far_distance` | Hasta esta distancia se muestra la versión liviana (0 = no usarla) | 1500 m |
| `margin` | Margen antes de bajar de nivel o descargar, para que no entren y salgan en el borde | 50 m |
| `max_loading` | Cuántas baldosas se cargan a la vez | 2 |
| `verbose` | Escribir en la consola cada carga y descarga | no |

Las baldosas se cargan en segundo plano y la versión anterior sigue a la vista hasta que la nueva está
lista. Las señales `tile_loaded(id, level, node)` y `tile_unloaded(id, level)` avisan cada cambio (por
ejemplo, para conectar los semáforos o las luces de una baldosa recién llegada). El script también lee
una carpeta de fuera del proyecto (`user://` o una ruta del disco): ahí abre los `.glb` directamente,
crea él mismo las colisiones y comparte las texturas entre baldosas. Al exportar el juego, agrega
`*.json` a los filtros de archivos que no son recursos para que `tiles.json` vaya incluido.

Las colisiones solo existen en las baldosas completas: lo que deba chocar con el suelo tiene que estar
a menos de `near_distance` del nodo `target`.

### Agrandar un mapa hacia los puntos cardinales

Un mapa generado con `--tiles` se puede agrandar después, sin volver a generar lo que ya está:

```bash
mapgen generate --radius 500 --tiles 250 -o output/ciudad.glb -- -33.4376 -70.6512
mapgen extend output/ciudad --norte 500 --este 250
```

| Opción | Para qué |
|---|---|
| `--norte`, `--sur`, `--este`, `--oeste` METROS | Cuánto se suma hacia cada lado. Se lleva al múltiplo siguiente del lado de las partes |
| `--cache-dir`, `--offline` | Como en `generate` |
| `--mapillary-token` | Solo si el mapa original lo usó (tampoco aquí queda escrito en ningún archivo) |

Cada franja nueva abarca todo el ancho que el mapa tiene en ese momento, así que el mapa sigue siendo
un rectángulo. Lo demás (reglas, país, clima, resolución, opciones) se toma del mapa original: queda
guardado en `output/ciudad/_estado/`, que no hace falta copiar al juego. Se puede ampliar las veces
que se quiera, y si una ampliación se interrumpe, repetir el comando la termina.

Qué cambia en la carpeta:

- Se agregan `tile_X_Y.glb` y `tile_X_Y_lod.glb` en la misma grilla, y sus filas al final de
  `tiles.json`. Las partes que ya estaban no se tocan: ni los archivos ni sus filas.
- Por cada zona nueva queda `ampliacion_NNN.json` (metadatos) y `ampliacion_NNN_grafo.json` (grafo de
  calles). Sus coordenadas son locales a la zona; para llevarlas a las del mapa se suma el `offset`
  que trae la clave `corridor` del mismo archivo, igual que en el modo corredor.

Cómo calza lo nuevo con lo viejo:

- **Terreno**: lo nuevo toma en el borde exactamente las alturas que ya tenía el mapa y se va
  acercando de a poco, en unos 100 m, al relieve recién descargado. No queda escalón ni grieta.
- **Calles, veredas y suelo** se cortan justo en el borde y siguen al otro lado con el mismo ancho y a
  la misma altura.
- **Edificios**: uno que el mapa original dejó cortado en su borde se completa del otro lado con la
  parte que faltaba, con la misma altura; los que caen enteros en lo nuevo salen enteros.
- **Árboles, postes y señales** se ponen solo en la zona nueva, sin repetir los que ya estaban.

Medido en Santiago centro: un mapa de 500 × 500 m con partes de 250 m, ampliado 250 m al norte y
250 m al este (5 partes nuevas, 294 edificios, 12 MB), tarda 17 s con los datos ya descargados. En
las uniones el terreno calza exacto y calles y veredas difieren a lo más 3 cm de altura.

![Mapa ampliado al norte y al este, y una calle que cruza la unión](docs/ampliar.jpg)

Límites: solo sirve para mapas por partes (`--tiles`) generados desde la versión 1.0, que son los que
guardan `_estado/`; un mapa de un solo `.glb` hay que generarlo de nuevo. El nivel del agua se calcula
por zona, así que un río que cruza la unión puede cambiar unos centímetros de nivel ahí. Y un cruce de
calles que quedaba a pocos metros fuera del mapa original no existía para él: sus marcas de pavimento
empiezan del lado nuevo.

## Modo corredor: solo una franja a lo largo de una línea

Para un simulador de metro o de tren no hace falta la ciudad entera, sino lo que se ve desde la vía.
`mapgen corridor` genera el mapa solo en una franja alrededor de una línea (el trazado), en tramos:

```bash
mapgen corridor --path docs/ejemplos/linea5.geojson --corridor-width 200 --chunk-along 400 --no-rails -o output/linea5
```

El trazado es un GeoJSON con un `LineString` o `MultiLineString` (coordenadas lon, lat, como manda el
formato; puede venir dentro de un `Feature` o `FeatureCollection`), o una lista de puntos `lat,lon` en
un `.json` (`[[lat, lon], …]`) o un `.csv` (una fila `lat,lon` por punto). Admite todas las opciones de
`generate` (suelo, clima, luces, reglas…) y además:

| Opción | Para qué | Por omisión |
|---|---|---|
| `--path ARCHIVO` | El trazado | obligatorio |
| `--corridor-width METROS` | Ancho de la franja **a cada lado** de la línea | 200 |
| `--chunk-along METROS` | Largo de cada tramo a lo largo de la línea | 400 |
| `--origin LAT,LON` | Origen geográfico común de todos los tramos. Usa el mismo en todas tus líneas para que calcen entre sí | el primer punto de la línea |
| `--skip DESDE-HASTA[,…]` | Tramos que no se generan, como distancias en metros a lo largo de la línea (`1200-1850,4000-4600`): los túneles | nada |
| `--skip-area ARCHIVO` | GeoJSON con polígonos que tampoco se generan | nada |
| `--anchos DESDE-HASTA:ANCHO[,…]` | Otro ancho por lado en esos tramos (`1200-1850:350`); más angosto también vale. El cambio es gradual | nada |
| `--ancho-viaducto METROS` | Ancho por lado donde la línea corre junto a una vía en puente o con `layer` sobre cero en OSM (tramos de 60 m o más): desde arriba se ve más lejos. Los tramos quedan en `corredor.json` (`elevated_m`) | 0 (igual que el resto) |
| `--restart` | Rehacer todos los tramos aunque la carpeta ya tenga los de una corrida igual | no |
| `--no-rails` | Sin vías, andenes ni viaductos (su franja queda libre, para poner los propios) | con vías |
| `--lejania KM` | Relieve real alrededor de la franja hasta esta distancia, para el horizonte (0 lo apaga) | 60 |
| `--edificios-lejanos KM` | Edificios de 40 m o más hasta esta distancia de la franja, sin detalle (0 los apaga) | 3 |
| `--no-tiles-lod` | No escribir la versión liviana de cada tramo | con ella |

Con un `MultiLineString` cada línea se parte por separado y las distancias siguen sumando de una línea
a la siguiente. Dibuja un solo eje por vía: dos líneas paralelas a pocos metros (una por sentido) se
reparten la franja en astillas.

### Qué se escribe

La carpeta `output/linea5/` queda con:

- `parte_000.glb`, `parte_001.glb`…: un tramo cada uno, con los mismos nodos de siempre (`-col` para las
  colisiones, árboles, mobiliario, luces).
- `parte_000_lod.glb`…: la versión liviana de cada tramo para ver de lejos (suelo, agua, calles y
  edificios), como en `--tiles`.
- `parte_000.json` y `parte_000_grafo.json`: los metadatos de cada tramo (calles, grafo, árboles,
  mobiliario, lugares, hitos), igual que los de un mapa suelto y en las mismas coordenadas que su `.glb`.
- `textures/`: las texturas, una sola copia para todos los tramos.
- `lejania.glb`: lo que se ve más allá de la franja, en las coordenadas del origen común (`offset` 0):
  el relieve real hasta `--lejania` km en una malla gruesa (los cerros y la cordillera que cierran el
  horizonte), coloreado por altura y pendiente, con nieve sobre la línea de nieve de esa latitud y la
  caída por la curvatura de la Tierra (unos 250 m a 60 km); y los edificios de 40 m o más hasta
  `--edificios-lejanos` km de la franja, como prismas sin detalle, para reconocer el perfil de la ciudad
  (material iluminado con la niebla de siempre, gris apagado que cambia con la orientación de cada pared,
  techo del color de la foto y bruma con la distancia, igual que el relieve urbano).
  Tiene un hueco donde está la franja. Con imagen satelital (la de siempre, `--imagery-url`), el relieve
  la lleva encima: unos 35 m por píxel en lo lejano y unos 5 m en los `--edificios-lejanos` km alrededor
  de la línea, con una malla más fina ahí; de lejos la ciudad se ve como ciudad (techos, calles, parques)
  y no como un llano de un color, y la cordillera con la nieve que tenga la imagen. El índice lo trae en
  `backdrop`, con la atribución de la imagen. Se rehace solo si cambia la franja. En Godot,
  `mapgen_environment.gd` toma la bruma de los tramos (ver *Cielo y bruma*): la cordillera queda tintada
  por ella y se funde con el horizonte; sin esos datos, sube su `visibility` a 40–80 km.
  **Relieve urbano.** Para que la ciudad lejana no sea una franja plana, alrededor de la franja (sin entrar en
  ella ni en su margen) va una grilla de celdas de 100 m hasta `--edificios-lejanos` km y de 200 m unos 4 km
  más allá, una malla por anillo (`SkylineNear`, `SkylineFar`), sin textura. La altura de cada celda es un
  percentil de los edificios de OSM que caen en ella (consulta liviana: solo centro y etiquetas de los que
  tienen `height` o 3 pisos o más; cerca se corta en 40 m porque las torres ya van como prismas); donde OSM
  no da alturas, la da el `landuse` urbano (residencial unos 7 m, comercial unos 13 m…) y, sin datos de
  OSM, la imagen satelital (poca vegetación y mucho contraste) da una altura baja. Cada celda lleva de uno a
  tres bloques en sus cuartos (dos lejos), retirados del borde para dejar calles, con alturas escalonadas
  alrededor de la de la celda y alguno que sobresale; todo sale de una semilla por celda, siempre igual. Un
  bloque se apoya en lo más bajo de sus esquinas y no va si el suelo bajo él tiene pendiente (un cerro). Los
  techos llevan el color de la foto y las paredes un gris que cambia con la orientación, todo perdiéndose en
  la bruma con la distancia; en el anillo lejano lo de uno o dos pisos no va (queda tapado). Sin red ni
  caché, cae con elegancia: solo lo que diga la imagen, o nada. El índice trae en `backdrop.skyline` cuántas
  celdas salieron de cada fuente.
- `corredor.json`: el índice.

**Coordenadas.** Cada `.glb` está en metros alrededor del centro de su propio tramo, no del origen
común: así los números se mantienen chicos aunque la línea mida 30 km y el motor no pierde precisión
lejos del origen. El índice trae, por tramo, el desplazamiento exacto `offset` (en ejes de Godot: X este,
Y arriba, −Z norte) respecto del origen común. **Poniendo cada parte en su `offset`, todas calzan.**
Las alturas de todos los tramos se miden desde el mismo cero: el terreno en el origen común.

```json
{
  "format": "mapgen-corridor",
  "origin": {"lat": -33.5176626, "lon": -70.6013241, "elevation_m": 600.3},
  "width_m": 200.0, "chunk_along_m": 400.0, "length_m": 2500.0,
  "textures": "textures",
  "pieces": [
    {
      "id": "parte_000", "file": "parte_000.glb", "lod": "parte_000_lod.glb",
      "metadata": "parte_000.json", "graph": "parte_000_grafo.json",
      "line": 0, "from_m": 0.0, "to_m": 400.0,
      "origin": {"lat": -33.51651276, "lon": -70.60201369},
      "offset": [-64.0, 0.0, -128.0],
      "min": [-388.57, -7.69, -453.19], "max": [199.88, 71.1, 199.88],
      "triangles": 117129, "bytes": 4605140, "lod_triangles": 58963, "lod_bytes": 2508024
    }
  ]
}
```

`origin` es la latitud y longitud del centro del tramo (el punto 0,0,0 de su `.glb`); `min` y `max`, su
caja ya en coordenadas del origen común; `from_m` y `to_m`, el trecho de línea que cubre.

### Cómo calzan los tramos

- **Reparto sin traslapes.** A cada tramo le toca la parte de la franja que queda más cerca de su trecho
  de eje: el límite entre dos tramos es un corte perpendicular a la línea justo donde cambia el tramo.
- **Suelo, agua, calles y veredas se cortan exactos en ese límite** (el triángulo que lo cruza se parte),
  y el relieve de cada tramo se cose al de los vecinos: no quedan huecos ni escalones. Todos los tramos
  usan la misma grilla de terreno y las texturas que se repiten siguen el patrón del origen común, así
  que el dibujo del pasto o de una vereda tampoco salta en el corte.
- **Edificios, árboles y mobiliario van enteros a un solo tramo:** el que contiene su centro. Un edificio
  que cruza el borde de la franja se incluye completo, no cortado. El terreno llega hasta el borde con su
  caída natural, sin muro ni faldón.
- **País, lado de conducción y clima** se deciden en el primer tramo y valen para toda la línea.

Cada tramo baja solo sus datos (reusando la caché), así que una línea de 10 a 30 km no necesita
descargar ni tener en memoria todo a la vez. Si la corrida se interrumpe (la red, un corte de luz),
basta repetir el mismo comando: los tramos ya escritos se conservan y sigue desde donde quedó.

### En la interfaz web y en Godot

En `mapgen serve`, la sección **Corredor** carga el trazado, dibuja la franja con sus tramos sobre el
mapa (cambian al mover el ancho, el largo o los tramos excluidos) y genera; la vista 3D muestra la línea
armada.

En Godot, el panel del complemento también genera corredores (ver [Complemento para Godot](#complemento-para-godot)), y el mismo `addons/mapgen/mapgen_streamer.gd` de los mapas por partes lee `corredor.json`:
indícalo en `manifest` y carga, descarga y pone cada tramo en su lugar según la distancia a `target`.
Para armarlo a mano, instancia cada `parte_NNN.glb` y pon su `position` en el `offset` del índice.

### Medido

Línea 5 del Metro de Santiago, 2,5 km del viaducto de Av. Vicuña Mackenna desde la boca del túnel junto a
Bellavista de La Florida hacia el norte, pasando por Mirador y Pedrero (`docs/ejemplos/linea5.geojson`,
geometría de OpenStreetMap), con `--no-rails`, 200 m por lado y tramos de 400 m:

- 7 tramos, 1,12 km² de franja, 1.184 edificios, 730.000 triángulos.
- **47,8 MB en total:** 27,0 MB los tramos completos, 11,8 MB sus versiones livianas, 7,5 MB de texturas
  compartidas y 1,5 MB de metadatos y grafos.
- **Tiempo:** unos 7 a 10 s por tramo con los datos ya en la caché (cerca de un minuto la línea entera).
  La primera vez manda la descarga de OpenStreetMap: en la prueba, con los servidores públicos saturados,
  la corrida completa tomó 6 min 53 s (un solo tramo esperó 3,5 min a que respondieran).
- **Calce en los 6 cortes** (vértices que coinciden en planta entre tramos vecinos): terreno 0,00 cm,
  calzadas hasta 0,13 cm, parches de suelo hasta 0,3 cm y veredas hasta 4,7 cm en puntos sueltos de la
  solera (la solera se arma por trechos y su borde superior puede diferir esos centímetros).
- Importado y armado en Godot 4.5 con el `offset` de cada tramo: sin huecos ni escalones a la vista
  desde la altura del viaducto (12 m sobre la calle) ni desde arriba.

![Corredor de la Línea 5 en Godot](docs/corredor.jpg)

### Recorrido desde la ventana del tren

Con el corredor ya generado, `mapgen recorrido <carpeta>` sigue una de las vías por los rieles de los
tramos (de punta a punta, o de `--desde parte_010` a `--hasta parte_020`; si `--hasta` va antes, al revés)
y escribe `recorrido.json`: una línea suavizada cada 2 m a la altura del riel. `--otra-via` toma la vía de
enfrente. En Godot, un `Camera3D` con `addons/mapgen/mapgen_ride.gd` (archivo en `ride`, velocidad en
`speed_kmh`) viaja por ella a 2,2 m sobre el riel, mirando 60 m más adelante, mientras
`mapgen_streamer.gd` carga los tramos. Con `--vistas METROS` escribe además `recorrido.views`, una vista
cada tantos metros, para renderizar un video cuadro a cuadro.

### Las líneas en superficie del Metro de Santiago

`docs/ejemplos/` trae las líneas 2, 4, 4A y 5 completas (`metro_l2.geojson`, `metro_l4.geojson`,
`metro_l4a.geojson`, `metro_l5.geojson`, geometría de OpenStreetMap). Cada archivo guarda en
`properties.skip` los tramos subterráneos, medidos a lo largo de la línea y dejando 150 m de la boca del
túnel a la vista. Con un mismo `--origin` las cuatro franjas calzan entre sí:

```bash
for l in l2 l4 l4a l5; do
  skip=$(python -c "import json;print(json.load(open('docs/ejemplos/metro_$l.geojson'))['properties']['skip'])")
  mapgen corridor --path docs/ejemplos/metro_$l.geojson --corridor-width 250 --chunk-along 400 \
    --skip "$skip" --origin=-33.50,-70.63 --rules docs/ejemplos/santiago_etiquetas.json -o output/metro_$l
done
```

| Línea | Largo | En superficie | Tramos de 400 m |
|---|---|---|---|
| 2 | 24,6 km | 4,9 km | 15 |
| 4 | 23,9 km | 13,6 km | 36 |
| 4A | 8,3 km | 8,2 km | 21 |
| 5 | 29,1 km | 11,8 km | 33 |

`santiago_etiquetas.json` agrega lo que OSM aún no dice de esos lugares (el ladrillo del campus de Inacap,
ver [regla `tags`](#color-de-fachadas-desde-fotos)). Con 250 m por lado entran los edificios que se ven desde el tren: el campus San Joaquín de la USM y la
sede de Inacap en Camino Agrícola (a unos 110–130 m de la L5), el Florida Center y Mall Plaza Vespucio
(junto a Bellavista de La Florida). Lo que queda más lejos va en mapas sueltos con `mapgen generate`,
por ejemplo el Estadio Monumental (`--radius 300 -- -33.5065 -70.6060`, a 540 m de la L5) y el Templo
Votivo de Maipú (`--radius 350 -- -33.5108 -70.7655`, sobre la parte subterránea de la L5). La primera
corrida la manda la descarga de OpenStreetMap: con los servidores públicos saturados cada tramo puede
tardar varios minutos; si una corrida se corta, repetir el mismo comando sigue desde el último tramo listo.

### Prueba del entorno desde la cabina

Con edificios emblemáticos y detalles de fachada activos, el generador busca frentes próximos y orientados hacia las vías de superficie o viaductos. En centros comerciales resalta los paños vidriados, en campus distingue celosías, marcos y arcos según el material y la arquitectura. El nombre abreviado de la institución se puede indicar con `operator:short_name` en el edificio que lo lleva. Las [comparaciones de fachadas y calzadas desde el tren](docs/calzada-y-fachadas.md) muestran los resultados y sus límites.

El ejemplo de Valparaíso añade materiales y estilo a la Casa Central. Para usar solo la cámara sin esas etiquetas, reemplaza el archivo de reglas por `docs/ejemplos/cabina.json`.

Para revisar el [tren Limache–Puerto](https://www.openstreetmap.org/relation/7114437) en dirección a Limache, el ejemplo incluye 43,21 km de trazado y excluye tres segmentos etiquetados como túnel. El plan deja 38,86 km en superficie, distribuidos en 98 piezas con estos parámetros.

```bash
ruta=docs/ejemplos/metro_valparaiso.geojson
skip=$(python -c 'import json,sys;print(json.load(open(sys.argv[1]))["properties"]["skip"])' "$ruta")
mapgen corridor --path "$ruta" --corridor-width 250 --chunk-along 400 --skip "$skip" \
  --rules docs/ejemplos/valparaiso_etiquetas.json --traffic --parked-cars -o output/metro_valparaiso
```

La regla opcional `rails.cab_views` guarda en el JSON de cada pieza las posiciones y objetivos de la cámara en ejes locales de Godot. Por defecto se coloca a 2,30 m sobre la cabeza del riel generado, incluso en un viaducto. Ajusta `rails.cab_eye_m` a la altura de los ojos del modelo de tren. En cada sentido busca una muestra próxima al centro con 40 m de vía por delante en la pieza. Los sentidos +1 y −1 siguen el orden geométrico de OSM, que puede diferir del sentido de servicio. Para usar el mismo control en Santiago, agrega el bloque `rails` de `cabina.json` al archivo de etiquetas.

Con el complemento copiado en un proyecto de Godot y una pantalla disponible, ejecuta desde la carpeta del proyecto lo siguiente. Sustituye la ruta por la del GLB que quieres revisar.

```bash
godot --resolution 800x450 --script res://addons/mapgen/cab_views.gd -- /ruta/parte_000.glb
```

Las capturas JPG quedan junto al GLB. Para limitar las vistas a una vía añade su ID de OSM después del GLB. Un tercer argumento opcional indica el JSON de referencia para repetir exactamente la cámara en otro GLB con el mismo origen. Los resultados de las pruebas están en [comparaciones desde la cabina](docs/cabina.md) y [arquitectura y costo por franja](docs/franjas.md).

## Complemento para Godot

[`docs/godot/addons/mapgen`](docs/godot/addons/mapgen) es un complemento para Godot 4.5: copia la carpeta
a `addons/mapgen` de tu proyecto y actívalo en *Proyecto → Configuración → Complementos*. Usa el
ejecutable de `addons/mapgen/bin/` si está (así viene en los paquetes para Windows y Linux); si no,
el Python del equipo con mapgen instalado.

Agrega el panel **Mapgen** al editor:

1. Escribe latitud, longitud y radio (o pega «latitud, longitud» copiado de un mapa).
2. **Generar mapa** llama a mapgen, muestra el avance y deja el `.glb` en `res://maps`.
3. **Añadir a la escena** pone el mapa en la escena abierta y, si corresponde, le cuelga los nodos
   `MapgenNight` (día y noche) y `MapgenTraffic` (semáforos en marcha), ya conectados.

En *Qué generar* también se puede elegir **un corredor a lo largo de una línea**: indica el trazado
(GeoJSON o lista de puntos lat,lon) y el ancho a cada lado. El panel llama a `mapgen corridor`, deja los
tramos en una carpeta dentro de `res://maps`, y *Añadir a la escena* pone un `mapgen_streamer.gd` con
su `corredor.json` ya indicado (solo falta elegir el jugador o la cámara en `target`).

El panel ofrece el tipo de suelo, luces de noche y su color, copias como MultiMesh, fotos de calle y
modo sin conexión. El campo *Programa* acepta la ruta del ejecutable de mapgen o el comando de Python. El token de Mapillary no se pide en el panel: se toma de la variable de entorno, como en la
línea de comandos.

El complemento trae además:

- `gpu_instancing.gd`: hace que Godot lea los árboles y el mobiliario de `--instancing` como `MultiMeshInstance3D`,
  y dibuja los materiales `Ground_*_soft` antes que las sombras de contacto que van encima.
- `view_ranges.gd`: al importar, da a pasto, alcorques y mobiliario su distancia de dibujo y les quita
  la sombra donde no aporta (ver [Rendimiento en Godot](#rendimiento-en-godot)).
- `mapgen_night.gd` y `mapgen_traffic.gd`: los scripts de noche y de semáforos. Como hijos del mapa
  no necesitan configuración; en otro lugar, asígnales el mapa en `map`.
- `mapgen_environment.gd`: sol con sombras, cielo, niebla de distancia y oclusión, según la hora.
  Ver [Ambiente recomendado](#ambiente-recomendado).
- `mapgen_streamer.gd`: carga y descarga las baldosas de un mapa hecho con `--tiles` alrededor del jugador.
- `mapgen_navigation.gd` (`MapgenNavigation`): una `NavigationRegion3D` que, como hija del mapa, hornea
  en un hilo la malla de navegación con lo que choca (terreno, veredas, calles, puentes, edificios y las
  cajas de los objetos) en `radius` metros alrededor de `center`, o del nodo `follow` (el jugador), y la
  vuelve a hornear cuando este se aleja `rebake_distance`. Por omisión, para una persona; para autos,
  radio 1,2 m y `only_paved` (solo calles y veredas). Los agentes la usan con `NavigationAgent3D`.
- `generator.gd`: para llamar a mapgen desde tu propio código (`run(opciones)` devuelve el resumen).
- `mapgen_data.gd`: lee el `.json` y el grafo de calles, y responde el nodo más cercano, la ruta más
  corta y los lugares por categoría. Ver [Datos para el juego](#datos-para-el-juego-grafo-de-calles-lugares-y-direcciones).

## En Godot 4

1. Copia el `.glb` junto con su `.glb.import` (y el `.json` si lo vas a usar) dentro de tu proyecto. Godot lo importa solo.
2. Arrastra el `.glb` a una escena.

Detalles de cómo viene el modelo:

- **Ejes y escala:** X es el este, Y es arriba, −Z es el norte. 1 unidad es 1 metro. El punto que elegiste
  queda en el origen, con el suelo en Y = 0.
- **Colisiones:** `Terrain_*`, `Buildings_*`, `Roads`, `Sidewalks` y las demás superficies que se pisan (`ColouredLanes`, `Medians`, `Ballast`, `TramBed`, `Platforms`, `Bridges`, `RailBridges`, `Barriers`, `TunnelPortals`) llevan el sufijo `-col`, con el que
  Godot crea un `StaticBody3D` con colisión exacta al importar.
  Lo que se repite choca como una caja simple, todo en un nodo `PropColliders-colonly`, que Godot convierte en
  un cuerpo estático sin malla visible. Los árboles chocan con el tronco hasta 3 m (la copa no). Los faroles
  y semáforos chocan con el poste. Bancas, basureros, buzones, bebederos, bicicleteros, bolardos, paraderos,
  autos estacionados y botes chocan con la caja de su modelo. El pasto, los arbustos y las molduras no chocan.
- **Nodos:** `Terrain_x_y`, `Ground_x_y` (parches de otros suelos) y `Buildings_x_y` (uno por baldosa), `Roads`, `Sidewalks`, `Markings`, `Paths`,
  `ColouredLanes` (ciclovías y pistas de bus de color), `Medians`, `Bridges`, `Barriers`, `Water`, `Trees_<especie>_<variante>`, `Lamps`, `TrafficLights`, `Benches`, `BusShelters`, `Bollards` y `Signs`.
  El ferrocarril va en `Ballast`, `Sleepers`, `RailSteel`, `TramBed`, `Platforms`, `PlatformEdges` y `RailBridges`.
- **Árboles y mobiliario:** por omisión van como mallas con todas las copias ya puestas, porque Godot
  no lee la extensión `EXT_mesh_gpu_instancing` (deja una sola copia en el origen). Con `--instancing`
  el archivo pesa menos y cada grupo es un solo modelo repetido; para que Godot lo entienda, copia
  [`docs/godot/addons/mapgen`](docs/godot/addons/mapgen) a `addons/` de tu proyecto y actívalo en
  *Proyecto → Configuración → Complementos* antes de importar: cada grupo llega como `MultiMeshInstance3D`.
  Importa con el editor abierto; la importación sin ventana (`--headless`) no guarda las posiciones.
  Las copias que siguen la pendiente (autos, bicicleteros) traen su inclinación en el giro de cada copia,
  y el complemento la respeta.
- **Probado en Godot 4.5:** importación sin errores, colisiones, luces, materiales que brillan, los dos
  scripts de ejemplo y el complemento.
- **Materiales:** `Ground_<suelo>` (`Ground_Grass`, `Ground_Paved`…), `RoadsUnpaved`, `Concrete`, `Facade_*`, `Roof_Tiles`, `Roof_Metal`, `Roof_Slate`, `Roof_Flat`, `Roof_Membrane`, `Roof_Cool`, `Roof_Pavers`, `Roof_Green`, `Roads`, `Sidewalks`, `Markings`, `Water`,
  `Leaves`, `Bark` y `Props`. El color de cada edificio, árbol y mueble va en el color por vértice.
- **El `.glb.import` que va al lado:** al importar, Godot simplifica cada malla para verla de lejos (LOD).
  Con las copas y el pasto, hechos de láminas caladas, esa simplificación las borra: a 150 m las palmeras
  quedan en palos. Tampoco ve la opacidad por vértice y rompe el paso de un suelo a otro. mapgen deja junto a cada
  `.glb` un `.glb.import` que apaga el LOD solo en el follaje (`Trees_*`, `Grass_*`…) y en `Ground_*`; edificios, terreno y calles lo conservan. Si el `.import` ya existe (Godot lo escribe al
  importar), solo se completa cuando no tiene ajustes por malla, y no se toca si tú ya los cambiaste. Si
  copiaste el `.glb` sin él, en la pestaña *Import* pon *Generate LODs* en *Disable* para esas mallas.
- **Texturas grandes:** para mapas extensos, en la pestaña *Import* del `.glb` conviene dejar las texturas
  en *VRAM Compressed*.

### Ambiente recomendado

![El mismo mapa recién importado (izquierda) y con mapgen_environment.gd (derecha)](docs/ambiente.jpg)

Un `.glb` solo lleva geometría, materiales y luces puntuales: el sol, las sombras, el cielo y la niebla
son de la escena. Por eso un mapa recién importado se ve plano. Para que se vea como en las capturas,
agrega un `Node3D` con el script [`mapgen_environment.gd`](docs/godot/addons/mapgen/mapgen_environment.gd).
No necesita configuración: crea su propio sol y su propio `WorldEnvironment`.

| Propiedad | Qué hace | Por omisión |
|---|---|---|
| `hour` | Hora solar (0 a 24). El sol, el color del cielo y la niebla la siguen; de noche queda una luz de luna tenue | 10,5 |
| `latitude`, `declination` | Latitud del mapa y época del año: deciden por dónde pasa el sol y qué tan alto llega | −33 y 0 (equinoccio) |
| `sun_energy` | Energía del sol al mediodía | 1,0 |
| `shadow_distance` | Hasta dónde llegan las sombras; más corto, más nítidas de cerca | 350 m |
| `visibility` | Distancia a la que la niebla ya tapa casi todo; 0 la apaga (si el mapa trae su bruma, manda la del mapa) | 6000 m |
| `map_atmosphere` | Usar el cielo y la bruma que mapgen calculó para el mapa (nodo `MapgenAtmosphere`) | sí |
| `atmosphere_json` | `.json` del mapa del que leerlos (para mapas por partes, o si el nodo no está en la escena) | vacío |
| `clouds`, `cloud_coverage` | Nubes en el cielo, y cuántas si el mapa no lo dice | sí, 0,3 |
| `ambient_occlusion` | SSAO: el detalle fino de rincones y encuentros (lo grande ya viene horneado en el mapa) | sí |
| `far_desaturation` | Lo lejano pierde color con la distancia (cuánto y desde dónde, según `aerial` del mapa) | sí |
| `glow` | Resplandor de ventanas, faroles y semáforos | sí |

**Cielo y bruma.** Cada mapa trae los suyos (en el `.json`, `atmosphere`, y en un nodo vacío
`MapgenAtmosphere` del `.glb`, que Godot importa con los datos como metadato `extras` y el visor web como
`userData`), calculados sin descargar nada más que un relieve grueso de 30 km alrededor
([`mapgen/atmosphere.py`](mapgen/atmosphere.py)). **Nubes:** cobertura y tipo (cúmulos, estratos o cirros)
según el clima de la vegetación y la estación: el mediterráneo y el templado llueven en invierno, la sabana y
el trópico en verano; con `--mes` se elige el mes (también fija la altura del sol), sin él se usa el promedio
del año. **Bruma:** la visibilidad del aire limpio de ese clima baja con el polvo de los climas secos, la
humedad junto al mar, el tamaño de la ciudad (cuánto hay construido y qué tan alto) y los valles cerrados por
cerros, donde el aire se estanca bajo la inversión térmica (más en invierno y si hay ciudad), y sube con la
altura; el color va de azulado (aire limpio) a blanquecino (húmedo), ocre (polvo) o pardo grisáceo (smog).
En Godot es una niebla de profundidad con tope: de cerca crece como la real y de lejos no tapa todo, así la
lejanía (cerros, cordillera) queda tintada y se funde con el horizonte, que el cielo pinta del mismo color.
Las nubes son un sombreador de cielo con ruido (sin texturas). Mismo lugar y opciones, mismo cielo. Todo está
en las reglas (`atmosphere`: nubosidad, tipo de nube y visibilidad por clima, cuánto pesan ciudad, valle, mar
y altura) y se apaga con `--sin-nubes`, `--sin-bruma` o, en Godot, con `clouds` y `map_atmosphere`.
El visor web (`?atmo=0` lo apaga) usa los mismos datos.

**Perspectiva aérea.** Junto al cielo va `atmosphere.aerial` ([`mapgen/aerial.py`](mapgen/aerial.py)): la
densidad de la niebla (de la bruma del lugar, que ya pesa el tamaño y la densidad de la ciudad, el valle, el
mar y la altura sobre el mar), la humedad (la del clima mezclada con la típica de la latitud: trópico húmedo,
franja seca de los 20–30°, latitudes medias húmedas), el color (el del cielo cerca del horizonte: azulado con
aire limpio, del color de la bruma con aire turbio), la cima de la capa de mezcla (más alta con calor seco y
ciudad, aplastada en valles cerrados en invierno), una niebla baja que llena los bajos bajo el mapa con aire
húmedo, cuánto toma la niebla del color del cielo y cuánto color pierde lo lejano. `mapgen_environment.gd` lo
aplica en su `WorldEnvironment` (niebla de profundidad, perspectiva aérea, dispersión del sol, niebla por
altura) y con un velo de pantalla que destiñe lo lejano según la profundidad (`far_desaturation`). La lejanía
de los corredores (`lejania.glb`: relieve, cordillera, foto satelital, ciudad lejana y torres) lleva horneado
el azul del aire (dispersión de Rayleigh): con la distancia se aclara, se azula y pierde color, y las cumbres
que asoman sobre la capa de mezcla se ven más nítidas que el valle. Todo se ajusta o se apaga en las reglas
(`aerial`: `density_scale`, `latitude_weight`, `layer_top_m`, `ground_fog`, `far_desaturation`,
`rayleigh_per_m`, `bake` para hornear también parte de la bruma si el motor no pone niebla, `enabled`).

Las sombras, el cielo, la niebla y el resplandor funcionan en los tres renderizadores de Godot. La
oclusión ambiental solo existe en *Forward+*; en *Mobile* y *Compatibility* Godot la ignora con un aviso.
Godot usa un solo ambiente a la vez: si tu escena ya tiene un `WorldEnvironment` o un sol, quítalos o no
uses este script. Con `mapgen_night.gd`, apaga su `night_environment` y maneja la noche con `hour`.
Probado en Godot 4.5 con *Compatibility* y *Forward+* (sin tarjeta gráfica); *Mobile* no se probó.

## Tendido eléctrico

![Torres de alta tensión, un poste de madera, una subestación, aerogeneradores, un poste con transformador y acometida, y una escena completa](docs/tendido.jpg)

Cada apoyo se arma con las etiquetas de su línea y de su nodo, en cualquier país:

- **Tensión.** `voltage` decide la clase (distribución, subtransmisión, alta, extra alta), y con ella el
  alto de la torre, el largo de las cadenas de aisladores y cuántos subconductores lleva cada fase. `height`
  del nodo manda sobre el alto.
- **Diseño.** `design` o `structure` del nodo, si están. Si no, se deduce: barril o *Donau* (según el país)
  con dos circuitos, delta o plana con uno, monoposte tubular donde es lo corriente, marco H o poste en
  media y baja tensión. Los postes son de madera u hormigón según el país, o lo que diga `material`.
- **Cables.** Tres fases por circuito (`circuits` o `cables`), con su haz en extra alta, colgando con
  catenaria; cable de guarda en las puntas de las torres de alta. En las esquinas y al final de la línea
  las torres son de anclaje, con los aisladores horizontales.
- **Barrio.** Los postes de esquina y de fin de línea llevan tirante; algunos con casas alrededor llevan
  transformador, y de ellos salen las acometidas a las casas cercanas.
- **Cableado aéreo de barrio.** Como OSM casi nunca dibuja los postes de cada cuadra, donde la red de
  distribución es aérea se ponen solos (`mapgen/overhead.py`, regla `overhead_lines`): una fila de postes por
  la vereda con más casas de cada calle residencial o terciaria, cada ~35 m, lejos de esquinas, accesos de
  vehículos, paraderos y troncos, con cables en catenaria entre vecinos (y de una calle a la otra en los
  cruces), acometidas, transformadores ocasionales, tirantes en los extremos y, más abajo, los cables de
  telecomunicaciones con alguna caja de empalme. Si un farol ya estaba en ese tramo de vereda, el poste
  toma su lugar y la luminaria queda montada en él. Es aérea donde OSM trae postes o líneas de distribución
  cerca; nunca donde hay calles peatonales o cables de distribución subterráneos, ni (salvo esos postes) en
  países de red urbana enterrada; si no, donde el barrio es bajo y poco tupido. `"enabled": false` la apaga
  y `true` la fuerza. Los postes van como copias de un modelo y los cables, en una malla por baldosa
  (`PowerLines_Cables_<x>_<y>`); el `.json` cuenta `street_poles`, `street_lamps_on_poles` y
  `power_telecom_spans`, aparte de los apoyos de OSM.
- **Instalaciones.** Subestaciones con reja, ripio, pórticos y transformadores; aerogeneradores con su buje
  y rotor de OSM; ductos aéreos de gas, petróleo o agua sobre soportes; y bajadas de cable donde la
  línea pasa a ser subterránea.
- **Noche y rendimiento.** Balizas rojas en lo que pasa de 45 m. Las torres iguales se escriben como copias
  de un solo modelo, y chocan solo con su base.

Los números exactos están en [`docs/reglas.md`](docs/reglas.md#tendido-eléctrico-mapgenpowerpy). Las estadísticas
del `.json` cuentan apoyos por diseño (`power_designs`), cables, transformadores, tirantes, acometidas,
balizas, subestaciones, aerogeneradores y ductos.

## Puentes y cierres

![Enlace de autopista de varios niveles](docs/puentes.jpg)

![Puente sobre un río, con sus faroles y bancas en el tablero](docs/puente_rio.jpg)

Una vía con `bridge=*` no se apoya en el terreno. Sus extremos quedan a nivel del suelo y entre ellos
el tablero va recto, de modo que cruza quebradas y ríos encajonados sin bajar. Si por debajo pasa otra
calle o una vía férrea, sube 5,5 m por cada nivel (`layer`); sobre agua, al menos 2 m. La subida se
hace con rampas de 7 %: cuando la calle que llega al puente no tiene cruces cerca, la rampa empieza en
ella, como terraplén: de tierra con pasto (talud 1:1,5) donde hay espacio a los lados y la rampa no pasa
de 4 m de alto (nodo `RampEmbankments`), y entre muros donde un edificio, otra calle o el agua no dejan
lugar; lo que falte se resuelve dentro del puente. Cada puente lleva
barandas, pilares donde queda alto y su demarcación. En el `.json`, las vías sobre puente vienen con
`"bridge": true` y la altura real de cada punto. Las vías en túnel (`tunnel=yes`) no se dibujan, pero sí
su boca (ver abajo).

Sobre el agua el tablero nunca queda a ras, y los faroles o bancas que OpenStreetMap dibuja en un
puente se apoyan en él. El catálogo de huellas que completa los edificios faltantes suele confundir
barcos y puentes con edificios: se descarta todo lo que cae sobre agua o está atravesado por una vía.

Las rejas, muros, muros de contención, setos y defensas camineras (`barrier=*`) se levantan siguiendo
el terreno, con el alto de la etiqueta `height` o uno típico. Las rejas usan una textura calada.

**Antejardines, rejas de las casas y medianeros.** En los barrios de casas bajas (`building=house`,
`detached`, `semidetached_house`, `terrace`, `bungalow`, o vivienda de uno o dos pisos) la franja entre
la vereda y la fachada retranqueada se vuelve antejardín: pasto con algunos arbustos, maicillo o
baldosas (más pasto en climas húmedos, menos en los secos), con la entrada del auto y el camino a la
puerta pavimentados. En el borde de la vereda va el cierre, elegido con una semilla por casa según la
región y el clima: reja de barrotes con pilares, muro bajo con reja encima, muro macizo, cerco de
madera, seto o, donde se acostumbra el jardín abierto (Norteamérica, parte de Oceanía), nada. Lleva un
portón peatonal frente a la casa y uno vehicular donde OSM dibuja un acceso (`highway=service`), donde
hay un garaje en el lote o, sin datos, a la suerte. Entre casas vecinas van muros medianeros. El lote
sale de una parcela de OSM si la hay (`landuse=residential`, `place=plot` o un jardín privado con una
sola casa); si no, el límite con el vecino es la bisectriz entre las dos plantas (diagrama de Voronoi),
cortada a la profundidad del lote. Si OSM ya dibuja el cierre (`barrier=fence|wall|hedge…`), se usa ese
y no se agrega otro. Todo va en dos nodos por baldosa, `FrontFences_<x>_<y>-col` (muros, rejas y setos,
con colisión) y `FrontYards_<x>_<y>` (suelo y arbustos), con los mismos materiales de las rejas y
muros de OSM. `--no-front-yards` lo quita.

### Bocas de túnel

![Rampas a estacionamientos subterráneos y bajadas al metro](docs/tuneles.jpg)

Donde una vía de OpenStreetMap entra bajo tierra (`tunnel=yes`) y se junta con una vía a cielo abierto,
se cava la boca (nodo `TunnelPortals`):

- **Autos:** una rampa entre muros de hormigón que baja por la vía que llega hasta la boca, oscura,
  con el túnel que sigue hacia adentro. Pendiente de 12 % en calles de servicio y estacionamientos, 8 %
  en calles y 6 % en avenidas y autopistas; altura libre de 2,4 m, 4,2 m y 4,6 m.
  Sobre la boca de una calle va una franja de advertencia amarilla y negra, y hacia adentro una hilera de
  luces en el cielo del túnel.
- **Peatones** (veredas, sendas y escaleras en túnel): una escalera con baranda por los lados y sobre la boca.
- La boca queda donde el suelo ya tapa la altura libre y la losa. Si la vía que llega no da el largo
  (un cruce, un edificio o el agua antes), la zanja baja por el túnel mismo.
- El terreno, el pavimento, el pasto y los parches de suelo tienen un hoyo justo sobre la zanja, y ahí
  no van árboles, faroles, señales ni mobiliario.
- Si no cabe una boca entera bajo el suelo, la vía queda como antes: un cajón de hormigón asomado se ve peor.

La boca lleva un marco de hormigón (pilares y dintel), luces en los muros y, si el túnel tiene
`maxheight`, la señal de altura máxima antes de entrar. Una entrada de metro (`railway=subway_entrance`)
que cae dentro de un edificio se dibuja en su fachada: abertura oscura, marco y letrero azul.

Se desactiva con la regla `portals.enabled`. Un paso cubierto bajo un edificio (`tunnel=building_passage`)
no lleva boca.

## Iluminación de noche

![Noche: ventanas, vitrinas y faroles encendidos alrededor de la plaza](docs/noche.jpg)

Con `--night-lights` (o la casilla «Luces de noche») el modelo queda listo para una escena nocturna:

- **Una luz por farol** (extensión `KHR_lights_punctual`): un foco cálido que apunta al suelo desde la
  pantalla del farol. Godot las importa como `SpotLight3D`, agrupadas bajo el nodo `LampLights`.
- **Materiales que brillan:** la pantalla de cada farol (`LampGlow`) y parte de las ventanas de cada
  fachada, según el uso del edificio: en las viviendas cerca de cuatro de cada diez, con luz cálida; en
  oficinas e instituciones pocas y blancas; en la industria casi ninguna; en el comercio, mezcladas. Cada
  estilo tiene dos patrones, repartidos entre los edificios, para que dos vecinos no se vean idénticos.
- **Charcos de luz en el suelo** (`LampPools`): cuando hay más faroles que `--max-lights`, los que quedan sin
  luz real llevan un disco translúcido y tenue del color del farol, pegado al suelo (sigue veredas y
  soleras). La calle se ve iluminada pareja sin pagar más luces. `mapgen_night.gd` lo oculta de día;
  `"lamps": {"pool": 0}` lo quita.
- **Vitrinas y letreros** del zócalo comercial (`Facade_Shopfront`): tres de cada cuatro locales quedan
  encendidos, con la vitrina iluminada desde adentro y el letrero en su color.
- **Edificios emblemáticos iluminados con focos:** templos, palacios, museos y edificios cívicos de hasta
  80 m usan una variante de su fachada (`Facade_…_Lit`) cuyos muros brillan con un tono cálido parejo.
- **Balizas rojas** (`AviationLight`) en lo más alto de cada edificio de 45 m o más.

![De noche: vitrinas encendidas y un edificio emblemático iluminado](docs/noche_extras.jpg)

Vitrinas, focos y balizas son solo luz propia de los materiales: no agregan ninguna luz real al modelo
ni cuestan más al dibujar.

Un `.glb` no guarda el ambiente (cielo oscuro, luz ambiente, resplandor) ni la lógica de encender y
apagar. Para eso está [`mapgen_night.gd`](docs/godot/addons/mapgen/mapgen_night.gd): se pone en un `Node3D`,
se le asigna el mapa y su propiedad `night` cambia entre día y noche (apaga las luces, lleva el brillo
de las ventanas a cero y quita el ambiente nocturno).

Cientos de luces en tiempo real pesan. Por eso el modelo lleva a lo más `--max-lights` (300), repartidas
parejo por el mapa, y sin sombras. El `.json` trae **todas** las posiciones en `lights.lamps`, con o sin
`--night-lights`, para que en mapas grandes un script cree luces solo cerca del jugador. La intensidad
va en candelas (150 por omisión) y se ajusta con `--light-intensity` o con `lamp_energy` en el script.

Los motores limitan cuántas luces alcanzan a una misma malla (8 en los renderizadores *Mobile* y
*Compatibility* de Godot). Para que eso no deje las calles a oscuras, con luces de noche el suelo, las
calles, los edificios y el mobiliario se parten en piezas de 40 m (`Roads_t<x>_<y>`, etc.). Aun así,
*Compatibility* dibuja a lo más 32 luces a la vez: si necesitas más, sube
`rendering/limits/opengl/max_renderable_lights` y `max_lights_per_object` en la configuración del
proyecto, o usa *Forward+*, que no tiene ese tope.

El **color de los faroles** se elige por temperatura con `--light-temperature` (en Kelvin) o con el
slider «Color de los faroles» de la interfaz: 2000 K es el anaranjado del sodio, 3000 K un LED cálido
(por omisión), 4000 K neutro y 5500 K frío. El slider cambia la vista previa al instante; el archivo
toma el color al generar.

### Semáforos

Cada semáforo es un nodo propio, `TrafficLight_j<cruce>_p<fase>_<número>`, bajo `TrafficLights`, y sus
tres luces son piezas separadas (`TrafficRed…`, `TrafficAmber…`, `TrafficGreen…`). Los postes a menos
de 45 m forman un cruce; dentro de él, una calle es la fase 0 y la que la cruza la fase 1. Si
OpenStreetMap dibuja el semáforo en la esquina misma, cada calle que llega recibe el suyo, antes del
cruce. Sin script el modelo queda en un instante creíble (fase 0 en verde, fase 1 en rojo), de día y
de noche. Con [`mapgen_traffic.gd`](docs/godot/addons/mapgen/mapgen_traffic.gd) funcionan: verde, amarillo
y rojo por cruce, con las calles que se cruzan en contrafase y cada cruce desfasado del vecino. El
`.json` trae la lista en `traffic_signals` (nombre, posición, giro, cruce y fase). Donde el cruce tiene paso
de cebra o se juntan dos o más vías, el semáforo lleva también una cabeza peatonal (`TrafficWalk…`, en rojo
mientras su fase está en verde), y una flecha de viraje si alguna pista solo gira hacia el lado lejano;
`traffic_signals` lo indica en `pedestrian` y `turn_arrow`.

## Datos para el juego: grafo de calles, lugares y direcciones

Además del modelo, mapgen deja los datos que un juego necesita para moverse por la ciudad. Todo sale
de OpenStreetMap y va en las coordenadas del modelo (`[x, y, z]`: X este, Y arriba, −Z norte, en metros),
con la altura del terreno o del tablero del puente, así que un auto o un peatón que siga los puntos
queda apoyado en la calle dibujada.

### Grafo de calles (`<nombre>_grafo.json`)

Va en un archivo aparte, junto al `.glb`: pesa parecido al resto del `.json` (unos 0,5 KB por tramo;
un centro urbano de 500 m de lado ronda los 0,3 a 0,7 MB) y así quien solo quiere luces o semáforos no
lo carga. El `.json` principal apunta a él en `graph` (`file`, más el resumen de `stats`). `--no-graph` lo omite.

- Las vías se **parten en cada nodo que comparten**: dos calles quedan unidas donde se tocan en OSM, y
  no donde solo se cruzan a distinto nivel (un puente sobre una avenida).
- Se **recorta en el borde del mapa**. Cada corte es un nodo con `boundary: true`: por ahí entra y sale el tráfico.
- Incluye **veredas dibujadas, senderos, escaleras y ciclovías** como capa peatonal, y el contorno de las plazas peatonales.
- **Sentido único:** el tramo siempre va de `from` a `to` en el sentido en que se circula (una vía
  dibujada al revés se da vuelta). Las rotondas y autopistas son de sentido único aunque OSM no lo diga;
  una avenida de dos calzadas son dos series de tramos de sentido único.
- **Túneles, pasos cubiertos y pasillos interiores** (estaciones, galerías) están en el grafo aunque el
  modelo no los dibuje: `tunnel`, `covered` o `indoor`, con `in_model: false`. Suelen ser lo que une a pie
  los dos lados de una estación o de una autopista.

```json
{
  "version": 1,
  "axes": "X = este, Y = arriba, -Z = norte; 1 unidad = 1 metro; origen en el punto elegido",
  "country": "CL",
  "driving_side": "right",
  "bounds": [-200.0, -200.0, 200.0, 200.0],
  "speeds": {"urban": 50, "rural": 100, "motorway": 120, "living_street": 20, "service": 20, "track": 30},
  "stats": {"nodes": 211, "edges": 266, "length_m": 5354.7, "junctions": 115, "boundary_nodes": 18,
            "signal_nodes": 22, "components": 5, "largest_component_share": 0.9926,
            "car_m": 1698.2, "bicycle_m": 1611.7, "foot_m": 4699.1, "bridge_edges": 0, "tunnel_edges": 0, "indoor_edges": 2},
  "nodes": [
    {"id": 0, "position": [-8.23, -0.11, -28.22], "junction": true, "boundary": false, "signal": -1, "crossing": true}
  ],
  "edges": [
    {"id": 0, "from": 0, "to": 1, "length": 96.4, "highway": "secondary", "kind": "road", "name": "Catedral",
     "osm_id": 23393574, "width": 9.0, "lanes": 3, "lanes_forward": 3, "lanes_backward": 0, "oneway": true,
     "maxspeed": 50, "maxspeed_source": "default", "bridge": false, "tunnel": false, "in_model": true,
     "car": true, "bicycle": true, "foot": true,
     "points": [[-8.23, -0.11, -28.22], [-9.75, -0.13, -40.7]]}
  ],
  "attribution": "© colaboradores de OpenStreetMap (ODbL)"
}
```

`stats` resume el grafo: `components` es en cuántos pedazos sin conexión entre sí queda (sin mirar
sentidos) y `largest_component_share` qué parte de los metros de vías está en el mayor. Que haya pedazos
sueltos es normal: el recorte deja fuera las calles que los unían, y una autopista cruza el mapa sin tocar
las calles locales. `car_m`, `bicycle_m` y `foot_m` son los metros que puede usar cada uno.

**Nodos.** El `id` es su posición en la lista.

| Campo | Qué es |
|---|---|
| `position` | `[x, y, z]` en el modelo, con la altura de la calzada |
| `junction` | `true` si llegan tres o más tramos |
| `boundary` | `true` si es un corte en el borde del mapa: punto de entrada o salida |
| `signal` | Número de cruce del semáforo que hay en ese nodo (el mismo de `traffic_signals` y de los nodos `TrafficLight_j<cruce>_…`), o `-1` |
| `crossing` | `true` si es un paso peatonal de OSM |

**Tramos.** El `id` es su posición en la lista; `from` y `to` son ids de nodos.

| Campo | Qué es |
|---|---|
| `points` | Trazado de `from` a `to`, con altura; el primero y el último son los nodos |
| `length` | Largo en metros, siguiendo el relieve |
| `highway`, `kind` | Tipo de vía de OSM (`primary`, `residential`, `footway`, `steps`…) y si es calzada (`road`) o senda (`path`) |
| `name`, `osm_id` | Nombre de la calle (vacío si no tiene) y vía de OSM de la que sale |
| `width` | Ancho de la calzada o senda, el mismo que usa el modelo |
| `lanes`, `lanes_forward`, `lanes_backward` | Pistas totales, en el sentido del tramo y en contra. Con una sola pista y doble sentido ambas valen 1: se comparte. En sendas, 0 |
| `oneway` | `true`: los vehículos solo van de `from` a `to`. Los peatones caminan en ambos sentidos |
| `maxspeed`, `maxspeed_source` | Velocidad máxima en km/h y de dónde sale: `osm` (etiqueta `maxspeed`, convertida si viene en mph) o `default` (la general del país para ese tipo de vía y entorno). En sendas, 0 |
| `bridge`, `tunnel` | Puente (la altura es la del tablero) o túnel (la altura es una recta entre sus bocas) |
| `in_model` | `false` si el modelo no dibuja esa vía: túneles, pasos cubiertos, pasillos interiores y veredas o cruces que el modelo genera por regla |
| `car`, `bicycle`, `foot` | Quién puede usarlo, según el tipo de vía y las etiquetas de acceso de OSM |

Solo cuando aplican aparecen también: `ref` (número de ruta), `subtype` (`driveway`, `parking_aisle`,
`alley` en calles de servicio; `sidewalk` o `crossing` en veredas), `roundabout`, `covered`, `indoor`, `layer`,
`oneway_bicycle: false` (se permite ir a contramano en bicicleta), `driving_side` (si el tramo cambia de
lado respecto del mapa) y `signal_phase: [fase en from, fase en to]` (la fase, 0 o 1, del semáforo que
enfrenta quien llega a ese nodo por el tramo; `-1` donde no hay).

Las velocidades por omisión salen de una tabla por país (`urban`, `rural`, `motorway`; `speeds` las
muestra) y se pueden cambiar con la regla `speeds`, por ejemplo `{"speeds": {"urban": 30, "service": 10}}`
en el archivo de `--rules`.

### Lugares, edificios, direcciones y calles (dentro del `.json`)

`--no-places` los omite. `places` trae las cuentas (cuántos lugares por categoría, edificios, direcciones y calles).

```json
{
  "pois": [
    {"id": 12, "name": "Café Uno", "category": "food", "key": "amenity", "type": "cafe",
     "position": [10.0, 0.4, -10.0], "building": 728809111, "osm_type": "node", "osm_id": 4454014502,
     "address": {"street": "Merced", "housenumber": "860", "postcode": "8320000", "city": "Santiago", "unit": "12"},
     "tags": {"cuisine": "coffee_shop", "opening_hours": "Mo-Fr 08:00-20:00"}}
  ],
  "buildings": [
    {"id": 728809111, "name": "Galería Central", "type": "retail", "street": "Merced", "housenumber": "860",
     "postcode": "8320000", "city": "Santiago", "position": [20.0, 0.4, -20.0], "height": 12.5}
  ],
  "addresses": [
    {"street": "Estado", "housenumber": "99", "postcode": "", "city": "", "position": [120.0, 0.2, -60.0]}
  ],
  "streets": [
    {"name": "Merced", "highway": "residential", "length": 300.0, "position": [0.0, 0.1, 30.0]}
  ]
}
```

- **`pois`**: lugares con nombre (`amenity`, `shop`, `tourism`, `leisure`, `office`, `craft`, `healthcare`,
  `historic`) y paraderos y estaciones de transporte, tengan nombre o no. `category` es una agrupación
  pensada para el juego: `food`, `shop`, `health`, `education`, `finance`, `culture`, `worship`, `public`,
  `transport`, `lodging`, `tourism`, `leisure`, `office` u `other`; `key` y `type` son la etiqueta original
  de OSM. `building` es el `id` del edificio que lo contiene (0 si está al aire libre). `address` y `tags`
  (`brand`, `cuisine`, `opening_hours`, `operator`, `religion`, `wheelchair`, `level`) solo aparecen si OSM los trae.
  Un paradero dibujado como poste, andén y punto de detención queda una sola vez.
- **`buildings`**: los edificios que tienen nombre o dirección, o que contienen algún lugar. `id` es el
  de OSM (negativo si el edificio viene del catálogo de huellas), `type` el valor de `building`, y `height`
  la altura con que quedó en el modelo. Las direcciones que OSM dibuja como puntos dentro del edificio
  (entradas, locales) pasan a su ficha; si son varias, van todas en `addresses`.
- **`addresses`**: direcciones sueltas, las que están dibujadas como un punto fuera de todo edificio.
- **`streets`**: cada calle con nombre, su tipo dominante, cuántos metros tiene dentro del mapa y un punto
  sobre ella (útil para un rótulo). Para saber en qué calle está algo, usa el `name` de los tramos del grafo.

### En Godot

[`mapgen_data.gd`](docs/godot/addons/mapgen/mapgen_data.gd) lee los dos archivos y responde las preguntas típicas:

```gdscript
const MapgenData := preload("res://addons/mapgen/mapgen_data.gd")

var data := MapgenData.new()
if data.load_file("res://maps/santiago.json"):
    var route := data.find_path(auto.global_position, destino, "car")   # A*, respeta el sentido único
    if route["found"]:
        print(route["length"], " m; ", route["points"].size(), " puntos")   # PackedVector3Array listo para un Path3D
    var a_pie := data.find_path(origen, destino, "foot")                 # veredas, senderos y escaleras
    var nodo := data.nearest_node(posicion, "car")                       # el nodo más cercano que un auto puede usar
    for poi in data.pois("food"):                                        # por categoría o por tipo de OSM ("cafe")
        print(poi["name"], " en ", data.poi_position(poi))
    var entradas := data.entry_nodes("car")                              # dónde aparecen los autos
    var salidas := data.exit_nodes("car")                                # y dónde desaparecen
```

| Función | Qué hace |
|---|---|
| `load_file(ruta)` | Carga el `.json` y el grafo al que apunta. `false` si no se puede (el motivo queda en `error`) |
| `nearest_node(posición, modo)` | Nodo más cercano; con modo, solo entre los que ese modo puede usar |
| `find_path(desde, hasta, modo, por_tiempo)` | Ruta más corta (o más rápida) entre dos posiciones: `{found, length, seconds, nodes, edges, points}` |
| `find_path_nodes(a, b, modo, por_tiempo)` | Lo mismo entre dos nodos |
| `edges_from(nodo, modo)` | Tramos por los que se puede salir de un nodo |
| `set_hidden_ways(túneles, interiores)` | Si las rutas pueden usar túneles y pasillos interiores (por omisión, sí) |
| `boundary_nodes(modo)`, `entry_nodes(modo)`, `exit_nodes(modo)` | Nodos del borde del mapa: todos, por los que se puede entrar y por los que se puede salir |
| `signal_phase(tramo, nodo)` | Fase del semáforo que enfrenta quien llega al nodo por ese tramo |
| `pois(categoría)`, `poi_categories()`, `nearest_poi(posición, categoría)` | Lugares |
| `building(id)`, `pois_in_building(id)` | Ficha de un edificio y los lugares que contiene |
| `street_names()`, `street_at(posición)` | Calles |

Los modos son `"car"` (respeta el sentido único), `"bicycle"` (lo respeta salvo donde se permite ir a
contramano), `"foot"` (ambos sentidos) y `""` (cualquier tramo). Las posiciones son las del modelo: si
el mapa está movido o girado en tu escena, conviértelas antes con `mapa.to_local(...)`. Al exportar el
juego, agrega `*.json` a los archivos que no son recursos (*Exportar → Recursos → Filtros*), porque
Godot no los incluye solo.

En un mapa chico no toda ruta en auto existe: una calle de sentido único que cruza el mapa solo lleva
de su entrada a su salida. `find_path` devuelve `found: false` en ese caso; para el tráfico conviene
elegir un nodo de `entry_nodes("car")` como origen y uno de `exit_nodes("car")` como destino.

## Revisión automática de la escena (`quality` y `mapgen check`)

Para inspeccionar el GLB y comparar capturas en Godot 4.5.1 Forward+, consulta las [pruebas reproducibles sin red](examples/qa/README.md).

Al terminar cada escena (o cada tramo de un corredor), el generador revisa lo que armó con reglas generales
y escribe la sección `quality` en su `.json`, más un resumen en `notes`. No cambia nada de la geometría:
solo informa. Busca edificios cuya caja cruza una vía donde pasaría el tren (`edificio_sobre_via`), agua que
tapa una fracción absurda de la escena, como un `width` de cauce mal puesto (`agua_excesiva`), vehículos
superpuestos o metidos en un edificio, árboles, mobiliario y vehículos flotando o enterrados respecto de la
superficie que tienen debajo (terreno, calzada, puente o andén), plantas bajas encima de una calzada o una
vereda (`calle_tapada`, `vereda_tapada`; sobre un pasaje o solo en el borde de la calzada es un aviso, porque
el ancho de OSM es aproximado) y alturas, pisos, anchos o pistas imposibles en las etiquetas de OSM
(`etiqueta_imposible`). Cada hallazgo trae `type`, `severity` (`error` o `aviso`), `position` (ejes de
Godot), `message` y, cuando se sabe, `osm_id` con `osm_url` y `edit_url` para corregirlo en el editor de
OSM; `counts` los cuenta todos y se guardan hasta 100 de cada tipo. Todas las búsquedas van con `STRtree`:
la revisión toma menos de un segundo por escena. `--no-quality` la apaga.

`mapgen check <archivo.glb | carpeta>` revisa una salida ya generada (un mapa, un corredor o un mapa por
partes) leyendo la malla del `.glb` y el `.json` de al lado, y lista lo que encuentra; con `--write` guarda
el resultado en la sección `quality` de cada `.json` y con `--json` lo escribe entero. Desde el `.glb` no se
saben los `osm_id` de los edificios ni las etiquetas de OSM: las etiquetas imposibles se toman de la revisión
anterior guardada en el `.json`, o de los anchos de las calles que trae.

## Límites conocidos

- **Detalle urbano:** una playa sin sus pasillos dibujados ordena los autos según el rectángulo que la
  contiene. Los letreros usan una sola letra; el pictograma de un local sin nombre cubre los rubros más
  comunes y los demás llevan uno genérico. Los cables de alta solo existen donde OSM tiene el tendido dibujado; los de barrio se deducen y pueden faltar o sobrar donde la red real es distinta.

- **Corredor:** el nivel de un lago o un río se calcula por tramo, así que un cuerpo de agua que cruza un
  corte puede quedar con unos centímetros de diferencia entre un lado y otro (el terreno y las calles sí
  calzan). El suelo base y el contexto (ciudad o campo) también se deciden por tramo. Los vecinos se cosen
  al generarse en orden: si rehaces un solo tramo, usa `--restart` para rehacer la línea completa.
- **El grafo de calles une las vías donde OpenStreetMap las une.** Una calle mal conectada en OSM queda
  suelta también en el grafo, y un mapa chico puede cortar una calle de sentido único de modo que no se
  pueda volver a ella sin salir del mapa.
- **Las plazas peatonales se recorren por su contorno,** no en diagonal. Los túneles están en el grafo
  pero no en el modelo: su altura es una recta entre las dos bocas. Los pasillos interiores van a la
  altura del terreno, sin distinguir pisos.
- **Las velocidades por omisión son las generales de cada país,** no las de cada calle: valen cuando OSM
  no trae `maxspeed`. Los lugares y direcciones son tan completos como lo sea OSM en la zona.

- **Godot se probó con *Compatibility* y *Forward+*** (4.5, sin tarjeta gráfica): en *Mobile*, la intensidad de las luces puede necesitar ajuste con `lamp_energy`.
- **Los semáforos tienen solo dos fases por cruce:** la cabeza peatonal y la flecha siguen la fase de su calle, sin fase exclusiva de viraje ni de peatones. Las ventanas encendidas se repiten con la textura de la fachada (dos patrones por estilo).

- **Bocas de túnel:** solo donde el túnel se junta en OSM con una vía a cielo abierto y hay lugar para la
  zanja. El marco es genérico, sin portón ni nombre del túnel.
- **Trincheras y terraplenes:** la profundidad y la altura son las de la regla, no las reales (OSM no las
  anota); una trinchera de un solo lado (`cutting=left|right`) baja la mitad en ambos lados, y el talud es
  siempre de tierra. El terraplén de un puente ferroviario es de tierra solo donde cabe; si no, es un muro.
- **Ferrocarril:** las señales y los postes de catenaria van al lado que indica el sentido de las calles
  del país (OSM rara vez dice de qué lado circulan los trenes), las señales muestran siempre verde y las
  barreras de los pasos a nivel están siempre levantadas.
- **Las flechas y las pistas especiales dependen de OSM.** Donde nadie anotó `turn:lanes`, `lanes:both_ways`, ciclovías o estacionamientos, la calle queda solo con sus líneas de pista.
- **Señales:** PARE, ceda el paso, velocidad, contramano, rotonda, estacionamiento, paso de peatones y altura máxima, en estilo Viena o MUTCD; sin variantes locales (el PARE japonés triangular, por ejemplo).
- **Un bandejón solo aparece entre dos calzadas dibujadas por separado** en OSM; una avenida dibujada como una sola línea no lo tiene.
- **Un puente corto sobre otra calle queda empinado** si sus accesos tienen cruces pegados al puente y no hay dónde hacer la rampa.

- **El clima es una aproximación gruesa.** Sale de la latitud, la altura y una tabla de grandes regiones,
  no de datos de clima: en los bordes de una región o en un microclima puede errar. `--climate` lo corrige.
- **Los barcos y contenedores son los de la fecha de la foto satelital,** no los de hoy, y son genéricos:
  el tipo (portacontenedores, granelero, buque gris, carga general o bote) se adivina por la forma y el
  color vistos desde arriba, y puede errar: un mercante gris y fino puede salir como buque de guerra, y un
  petrolero sale como granelero. Ninguno es un modelo del barco real. Un barco muy pegado a
  otro de su mismo color puede salir como uno solo ancho, una lancha de menos de 10 m no se ve, y una
  sombra larga sobre el agua puede alargar un casco. Las pilas blancas a la sombra o grises como el
  pavimento se pierden, y un techo blanco que OSM no tiene puede llenarse de contenedores. Las grúas
  pórtico salen por regla, una cada 100 m, no de la foto, y solo donde hay un terminal de contenedores mapeado.
- **Los botes dependen de OSM.** Solo aparecen donde hay una marina, un borde de amarre o un amarre
  mapeado, y son de tres formas genéricas. Los muelles verticales se deciden por el suelo de la orilla
  o por un `man_made=quay` cercano; sin él, un muelle de piedra junto a un parque queda como talud. La
  altura del canto es una estimación, y el muro de madera o acero es liso, sin pilotes ni tablestacas en relieve.
- **El nivel del agua sale de la elevación,** que tiene varios metros de error: un lago puede quedar algo
  más alto o más bajo que el real, y una esclusa o presa de menos de 2,5 m de desnivel se pierde. La
  costa baja es una estimación: el borde queda a 2 m sobre el mar aunque el real esté a 1 o a 5, y una
  costa construida sin calles, edificios ni orilla recta cerca (un puerto sin dibujar) puede seguir alta.
- **Las vitrinas dependen de OSM:** van donde el comercio está etiquetado en el edificio o en un punto
  dentro de él, en los muros desde los que se ve una calle de frente a menos de 30 m. Si la calle de un
  local no está dibujada, lleva vitrinas solo su muro más cercano a una.
- **Las fachadas no son fotos.** Son texturas genéricas por tipo de edificio; de las fotos solo se toma el color.
- **Un edificio emblemático no queda idéntico al real.** Mejora su tipo de fachada, color, altura y techo,
  pero no se reconstruyen torres, columnas ni ornamentos que no estén dibujados en OSM.
- **No todos tienen ficha.** Sin ficha en Wikidata o sin foto exterior de día, el edificio queda con el color de la paleta.
- **Aeropuertos:** la pintura sigue el patrón OACI general (sin letreros de rodaje); sin `ref`, el número de pista sale del rumbo geográfico, que puede diferir del magnético en un número, y un puesto de estacionamiento dibujado como punto solo tiene línea guía si hay una calle de rodaje a menos de 150 m. No hay aviones.
- **El color real depende de que haya fotos.** Sin token de Mapillary, en la mayoría de los países habrá pocas o ninguna.
- **Las veredas siguen la regla, no la realidad.** Su ancho es el de la regla o la etiqueta de OSM, no una medición.
- **La altura depende de OSM.** Donde no hay altura ni número de pisos, se estima por el tipo y el tamaño del edificio.
- **Los bordes entre suelos son netos.** Con materiales que se repiten, el paso de pasto a tierra es una línea
  y no un degradado. `--ground catalog` da transiciones suaves, a cambio de verse borroso de cerca.
- **La lectura de la imagen se equivoca a veces.** Un techo no dibujado en OSM o un pavimento rojizo pueden
  quedar como tierra. Dibujar el área en OpenStreetMap lo corrige.
- **El color del techo de los edificios altos no se lee.** La imagen no es perfectamente vertical y sobre
  30 m de altura lo que se ve encima de la planta ya no es su techo: quedan con un gris neutro.
- **La elevación tiene unos 30 m de detalle real.** Sirve para cerros y pendientes, no para escalinatas ni muros.
  Los lomos falsos que dejan los edificios se aplanan con una [regla ajustable](docs/reglas.md#relieve-falso-terrainflatten).
- **Cobertura dispareja.** Donde OSM tiene pocos datos, edificios y árboles salen de fuentes automáticas:
  las plantas pueden estar corridas un par de metros o faltar bajo árboles, la altura es estimada, y un
  árbol plantado marca dónde hay copa, no cada tronco real.

## Datos y licencias

El programa es software libre con licencia MIT: ver [LICENSE](LICENSE). La licencia cubre el código;
los datos con que se arma cada modelo tienen las suyas, que siguen aquí.

El modelo generado contiene datos de terceros; si lo publicas, incluye estas atribuciones
(también vienen dentro del `.json`):

- Geometría, grafo de calles, lugares y direcciones: © colaboradores de OpenStreetMap, licencia ODbL.
  De cada lugar se guarda solo su nombre, tipo y dirección postal; no se copian teléfonos, correos ni sitios web.
- Imagen: © Esri, Maxar, Earthstar Geographics y la comunidad de usuarios GIS. Por omisión solo se lee como
  referencia y no queda dentro del modelo. Si usas `--ground satellite`, las texturas sí son la imagen: revisa las
  [condiciones de uso de Esri](https://www.esri.com/en-us/legal/terms/full-master-agreement) antes de
  distribuir un juego con ellas, o usa otro proveedor con `--imagery-url`.
- Texturas de materiales: Poly Haven y ambientCG, licencia CC0 (no exigen atribución).
- [Mobiliario y arbusto incluidos](docs/asset-library/README.md) de Poly Haven bajo CC0.
- Edificios que faltan en OSM: Microsoft Global ML Building Footprints, licencia ODbL.
- Elevación: Mapzen Terrain Tiles (AWS Open Data).
- Fotos de calle: Panoramax y Mapillary, licencia CC BY-SA. Solo se usa su color; las fotos no se incluyen en el modelo.

### Bibliotecas incluidas en el paquete

La interfaz web trae copiadas, sin cambios, dos bibliotecas de terceros. Sus licencias van junto a
ellas y hay que conservarlas al redistribuir `mapgen`:

- [Leaflet](https://leafletjs.com) 1.9.4, licencia BSD de 2 cláusulas: `mapgen/web/vendor/leaflet/LICENSE`.
- [three.js](https://threejs.org) 0.160.0 (el núcleo, `GLTFLoader`, `OrbitControls` y `BufferGeometryUtils`),
  licencia MIT: `mapgen/web/vendor/three/LICENSE`.

Qué archivos son y cómo actualizarlos está en [`mapgen/web/vendor/LEEME.md`](mapgen/web/vendor/LEEME.md).

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
```

Las pruebas no usan la red. La versión se escribe en un solo lugar, `mapgen/__init__.py`; de ahí la
toman `pyproject.toml`, `mapgen --version` y la identificación de las descargas.

### Batería mundial

Para comprobar que un cambio no rompe otros lugares del mundo hay una batería aparte, que sí usa la
red y tarda varios minutos. Genera 18 lugares de todos los continentes (centros históricos, campo,
desierto, montaña, canales, enlaces de autopista) y compara país, lado de conducción, tipo de entorno,
relieve, cuentas de edificios, calles, árboles, puentes y cierres, y el reparto de suelos con una
referencia guardada en `tests/world/expected.json`:

```bash
MAPGEN_WORLD=1 pytest tests/test_world.py
```

Los 18 lugares importados y dibujados en Godot 4.5, de día y de noche:

![Los 18 lugares de la batería en Godot](docs/mundo.jpg)

Como OpenStreetMap cambia con el tiempo, la comparación tiene holgura. Si un cambio mueve los
números a propósito, esto muestra la tabla nueva y renueva la referencia:

```bash
python tests/world/snapshot.py --update
```

Los lugares están en `tests/world/places.json`; agregar uno es agregar una línea. La batería no guarda
imágenes ni modelos en el repositorio.
