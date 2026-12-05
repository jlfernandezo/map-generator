# mapgen

Pones unas coordenadas y un radio, y obtienes un modelo 3D de ese lugar listo para Godot:
terreno con relieve, edificios, calles, agua y árboles, en un solo archivo `.glb`. Funciona en cualquier
lugar del mundo: los datos son abiertos y de cobertura global.

![Barrio de Santiago generado con mapgen](docs/preview.jpg)

## Qué genera

| Capa | De dónde sale | Cómo queda |
|---|---|---|
| Terreno | Elevación abierta (Mapzen Terrain Tiles) | Malla con relieve, cortada en baldosas |
| Suelo | OpenStreetMap + imagen satelital como referencia | Texturas de catálogo (pasto, tierra, arena, roca, pavimento…) según el material de cada punto; sin árboles, autos ni sombras impresos |
| Imagen satelital | Esri World Imagery | No va en el modelo: solo se lee para saber qué suelo hay y de qué color son los techos |
| Edificios | OpenStreetMap + fotos de calle | Plantas extruidas a su altura; techo de catálogo (tejas, metal, pizarra o plano) con el color que se ve desde arriba; fachadas con ventanas y, donde hay fotos, su color real |
| Edificios emblemáticos | OpenStreetMap + Wikidata + Wikimedia Commons | Iglesias, hospitales, universidades, centros comerciales, terminales y otros con fachada propia de su tipo, altura y color tomados de su ficha y su foto de referencia, y techos con forma |
| Aeropuertos y puertos | OpenStreetMap | Pistas y calles de rodaje con demarcación; muelles elevados sobre el agua |
| Calles | OpenStreetMap + [reglas](docs/reglas.md) | Calzada, veredas con solera, pistas demarcadas y pasos de cebra |
| Mobiliario | OpenStreetMap + reglas | Faroles, semáforos, bancas, paraderos y bolardos |
| Agua y mar | OpenStreetMap | Mallas planas; el mar se aplana a nivel 0 |
| Edificios que faltan | Microsoft Global ML Building Footprints | Donde OSM no tiene un edificio, se usa su planta detectada en imágenes aéreas |
| Puentes | OpenStreetMap + relieve | Tablero elevado con rampas, barandas y pilares; pasos sobre nivel de varios pisos; los túneles no se dibujan |
| Rejas, muros y setos | OpenStreetMap (`barrier=*`) | Siguen el terreno, con el alto etiquetado; dejan libre el paso de las calles |
| Árboles | OpenStreetMap + imagen satelital como referencia | Hoja ancha, coníferas y palmeras según la especie etiquetada; relleno de bosques y parques |

![Avenida con pistas, veredas, pasos de cebra y faroles](docs/calles.jpg)

Junto al `.glb` se escribe un `.json` con el origen geográfico, el eje de cada calle (con pistas, sentido
y veredas, para `Path3D`, navegación o tráfico), la posición de cada árbol y de cada mueble urbano
(por ejemplo, para poner una luz en cada farol), las fotos de calle usadas como referencia y la lista de
edificios emblemáticos con su nombre, tipo, posición y enlaces a sus fotos.

## Instalación

Necesita Python 3.10 o superior.

```bash
pip install -e .
```

## Uso

### Con mapa (interfaz web)

```bash
mapgen serve
```

Abre `http://127.0.0.1:8765`, haz clic en el mapa, ajusta el radio y pulsa **Generar modelo**.
Al terminar verás el modelo en 3D y podrás descargar el `.glb`. Los archivos quedan en `output/`.

### Por línea de comandos

```bash
mapgen generate -33.4372 -70.6506 --radius 300 -o output/santiago.glb
```

El mapa es un cuadrado de `2 × radio` de lado, centrado en el punto. Opciones más usadas:

| Opción | Para qué | Por omisión |
|---|---|---|
| `--radius` | Radio en metros (20 a 5000) | 300 |
| `--resolution` | Metros por píxel de la textura del suelo | 0.3 |
| `--ground` | `tiled`: materiales que se repiten, nítidos de cerca. `catalog`: una imagen pintada por baldosa. `satellite`: la foto satelital pegada | `tiled` |
| `--textures` | Carpeta con tus propias texturas (`grass.jpg`, `grass_normal.jpg`, `grass_orm.jpg`…) | — |
| `--texture-size` | Lado en píxeles de cada textura de material | 1024 |
| `--no-download-textures` | No bajar texturas: usar solo las tuyas y las que trae la herramienta | no |
| `--terrain-step` | Tamaño de celda del terreno, en metros | 4 |
| `--chunk-size` | Lado de cada baldosa de terreno, en metros | 512 |
| `--flat` | Terreno plano | no |
| `--flatten-window`, `--flatten-slope` | Qué subidas y bajadas se consideran falsas y se aplanan | 200 m y 5° |
| `--no-buildings`, `--no-roads`, `--no-water`, `--no-trees`, `--no-furniture`, `--no-barriers` | Quitar una capa | — |
| `--no-level-water` | No emparejar el agua (lagos y mar planos, ríos que solo bajan) | se empareja |
| `--climate` | Clima con que se elige la vegetación y el techo de las casas (`auto`, `temperate`, `arid_hot`…) | `auto` |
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
| `--no-collision` | No generar colisiones en Godot | — |
| `--offline` | No usar la red: solo lo que ya está en la caché | — |
| `--imagery-url` | Otro proveedor de imagen, como plantilla `{z}/{x}/{y}` | Esri |

`mapgen generate --help` muestra todas. Las descargas se guardan en `.mapgen-cache/`, así que repetir
un lugar es casi instantáneo.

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

## Color de fachadas desde fotos

La herramienta busca fotos a nivel de calle alrededor del punto, calcula qué edificio aparece en cada
parte de cada foto y toma de ahí el color del muro, descartando cielo, vegetación, ventanas y sombras.
Donde no hay fotos, el edificio queda con un color de una paleta neutra.

- **Panoramax** se usa siempre; es abierto y no pide clave. Su cobertura es muy dispareja: buena en Francia y parte de Europa, escasa en casi todo el resto.
- **Mapillary** tiene mucha más cobertura. Crea un token gratuito en
  [mapillary.com/dashboard/developers](https://www.mapillary.com/dashboard/developers) y pásalo con
  `--mapillary-token`, en la variable `MAPILLARY_TOKEN` o en el campo «Fotos de Mapillary» de la interfaz.
  La herramienta no trae ningún token: cada persona usa el suyo. No se escribe en el `.glb` ni en el
  `.json`; la interfaz lo guarda en el navegador solo si marcas «Recordarlo».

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
`paved`, `concrete`, `snow`, `asphalt`, `sidewalk`, `roof_tiles`, `roof_slate`, `roof_metal` y
`roof_flat`. Un archivo `sizes.json` (`{"grass": 3.0}`) indica cuántos metros cubre cada una.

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

![Centro histórico: fachadas de piedra en los edificios patrimoniales y vidrio en las torres](docs/emblematicos.jpg)

Los **techos** dejan de ser siempre planos: se respeta `roof:shape` de OSM (dos aguas, cuatro aguas,
pirámide, cúpula, bóveda, un agua), con `roof:height`, `roof:levels` y `roof:angle`, y, donde falta, una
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
- **Partes elevadas.** `min_height` y `building:min_level` levantan la parte y se cierra por abajo.
- **Zócalo comercial.** Si el edificio trae `shop=*`, es `retail`, `commercial` o `supermarket`, o tiene un
  restaurante, café, banco u hotel, su primer piso lleva vitrinas con letrero. También vale un punto de
  comercio dibujado dentro del edificio, cuando la consulta de OSM los incluye.
- **Detalles de techo.** Pretil en los techos planos, y cajas de equipos (y la sala de ascensores en los
  altos) sobre los techos planos grandes: 10 triángulos por caja.

![Techos a dos y cuatro aguas, pretiles, equipos de techo y vitrinas](docs/techos.jpg)

Todo lo de esta lista se quita con `--no-roof-details`. Los edificios emblemáticos no reciben pretil ni equipos.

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
- **Las orillas calzan:** toda celda del terreno que toca agua queda al nivel del agua, así no hay huecos
  ni agua que trepe una ladera. El fondo sigue hundido bajo el agua abierta.

El resumen trae `"water"` con el nivel de cada cuerpo. `--no-level-water` vuelve al agua apoyada tal cual
sobre la elevación.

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
clima seco) y **matorral**, que también llena las áreas `natural=scrub` y `natural=heath`.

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

Los modelos incluidos se generan por código, así que no tienen licencias de terceros. Si prefieres los
tuyos, deja archivos `.glb` en una carpeta y pásala con `--models`:

| Archivo | Reemplaza | Orientación esperada |
|---|---|---|
| `tree_broadleaf.glb`, `tree_broadleaf_2.glb`, `tree_broadleaf_3.glb` | Árboles de hoja ancha | — |
| `tree_conifer.glb`, `tree_conifer_2.glb` | Coníferas | — |
| `tree_palm.glb`, `tree_palm_2.glb` | Palmeras | — |
| `tree_cypress.glb`, `tree_cypress_2.glb` | Cipreses y álamos | — |
| `tree_acacia.glb`, `tree_acacia_2.glb` | Acacias y otros árboles de clima seco | — |
| `shrub.glb`, `shrub_2.glb`, `shrub_3.glb` | Matorrales | — |
| `lamp.glb` | Faroles | Brazo hacia +X |
| `traffic_light.glb` | Semáforos | Luces hacia −X |
| `bench.glb` | Bancas | Respaldo hacia −Z |
| `bus_shelter.glb` | Paraderos | Abierto hacia +Z |
| `bollard.glb` | Bolardos | — |

Los modelos van con Y hacia arriba, en metros y con la base en el origen. Los árboles se escalan a la
altura de cada ejemplar. Se lee la geometría con su color o textura base; no animaciones.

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

## Complemento para Godot

[`docs/godot/addons/mapgen`](docs/godot/addons/mapgen) es un complemento para Godot 4.5: copia la carpeta
a `addons/mapgen` de tu proyecto y actívalo en *Proyecto → Configuración → Complementos*. Necesita
Python con mapgen instalado en el mismo equipo.

Agrega el panel **Mapgen** al editor:

1. Escribe latitud, longitud y radio (o pega «latitud, longitud» copiado de un mapa).
2. **Generar mapa** llama a mapgen, muestra el avance y deja el `.glb` en `res://maps`.
3. **Añadir a la escena** pone el mapa en la escena abierta y, si corresponde, le cuelga los nodos
   `MapgenNight` (día y noche) y `MapgenTraffic` (semáforos en marcha), ya conectados.

El panel ofrece el tipo de suelo, luces de noche y su color, copias como MultiMesh, fotos de calle y
modo sin conexión. Si Python no está en la ruta del sistema, indica su comando o ruta en el campo
*Python*. El token de Mapillary no se pide en el panel: se toma de la variable de entorno, como en la
línea de comandos.

El complemento trae además:

- `gpu_instancing.gd`: hace que Godot lea los árboles y el mobiliario de `--instancing` como `MultiMeshInstance3D`.
- `mapgen_night.gd` y `mapgen_traffic.gd`: los scripts de noche y de semáforos. Como hijos del mapa
  no necesitan configuración; en otro lugar, asígnales el mapa en `map`.
- `generator.gd`: para llamar a mapgen desde tu propio código (`run(opciones)` devuelve el resumen).

## En Godot 4

1. Copia el `.glb` (y el `.json` si lo vas a usar) dentro de tu proyecto. Godot lo importa solo.
2. Arrastra el `.glb` a una escena.

Detalles de cómo viene el modelo:

- **Ejes y escala:** X es el este, Y es arriba, −Z es el norte. 1 unidad es 1 metro. El punto que elegiste
  queda en el origen, con el suelo en Y = 0.
- **Colisiones:** `Terrain_*`, `Buildings_*`, `Roads` y `Sidewalks` llevan el sufijo `-col`, con el que
  Godot crea un `StaticBody3D` con colisión exacta al importar.
- **Nodos:** `Terrain_x_y`, `Ground_x_y` (parches de otros suelos) y `Buildings_x_y` (uno por baldosa), `Roads`, `Sidewalks`, `Markings`, `Paths`,
  `Rails`, `Bridges`, `Barriers`, `Water`, `Trees_<especie>_<variante>`, `Lamps`, `TrafficLights`, `Benches`, `BusShelters` y `Bollards`.
- **Árboles y mobiliario:** por omisión van como mallas con todas las copias ya puestas, porque Godot
  no lee la extensión `EXT_mesh_gpu_instancing` (deja una sola copia en el origen). Con `--instancing`
  el archivo pesa menos y cada grupo es un solo modelo repetido; para que Godot lo entienda, copia
  [`docs/godot/addons/mapgen`](docs/godot/addons/mapgen) a `addons/` de tu proyecto y actívalo en
  *Proyecto → Configuración → Complementos* antes de importar: cada grupo llega como `MultiMeshInstance3D`.
  Importa con el editor abierto; la importación sin ventana (`--headless`) no guarda las posiciones.
- **Probado en Godot 4.5:** importación sin errores, colisiones, luces, materiales que brillan, los dos
  scripts de ejemplo y el complemento.
- **Materiales:** `Ground_<suelo>` (`Ground_Grass`, `Ground_Paved`…), `RoadsUnpaved`, `Concrete`, `Facade_*`, `Roof_Tiles`, `Roof_Metal`, `Roof_Slate`, `Roof_Flat`, `Roads`, `Sidewalks`, `Markings`, `Water`,
  `Leaves`, `Bark` y `Props`. El color de cada edificio, árbol y mueble va en el color por vértice.
- **Texturas grandes:** para mapas extensos, en la pestaña *Import* del `.glb` conviene dejar las texturas
  en *VRAM Compressed*.

## Puentes y cierres

![Enlace de autopista de varios niveles](docs/puentes.jpg)

![Puente sobre un río, con sus faroles y bancas en el tablero](docs/puente_rio.jpg)

Una vía con `bridge=*` no se apoya en el terreno. Sus extremos quedan a nivel del suelo y entre ellos
el tablero va recto, de modo que cruza quebradas y ríos encajonados sin bajar. Si por debajo pasa otra
calle o una vía férrea, sube 5,5 m por cada nivel (`layer`); sobre agua, al menos 2 m. La subida se
hace con rampas de 7 %: cuando la calle que llega al puente no tiene cruces cerca, la rampa empieza en
ella, como terraplén con muros; lo que falte se resuelve dentro del puente. Cada puente lleva
barandas, pilares donde queda alto y su demarcación. En el `.json`, las vías sobre puente vienen con
`"bridge": true` y la altura real de cada punto. Las vías en túnel (`tunnel=yes`) no se dibujan.

Sobre el agua el tablero nunca queda a ras, y los faroles o bancas que OpenStreetMap dibuja en un
puente se apoyan en él. El catálogo de huellas que completa los edificios faltantes suele confundir
barcos y puentes con edificios: se descarta todo lo que cae sobre agua o está atravesado por una vía.

Las rejas, muros, muros de contención, setos y defensas camineras (`barrier=*`) se levantan siguiendo
el terreno, con el alto de la etiqueta `height` o uno típico. Las rejas usan una textura calada.

## Iluminación de noche

![Vista nocturna: ventanas encendidas y faroles](docs/noche.jpg)

Con `--night-lights` (o la casilla «Luces de noche») el modelo queda listo para una escena nocturna:

- **Una luz por farol** (extensión `KHR_lights_punctual`): un foco cálido que apunta al suelo desde la
  pantalla del farol. Godot las importa como `SpotLight3D`, agrupadas bajo el nodo `LampLights`.
- **Materiales que brillan:** la pantalla de cada farol (`LampGlow`) y parte de las ventanas de cada
  fachada, con una textura de luz propia distinta por estilo.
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
`.json` trae la lista en `traffic_signals` (nombre, posición, giro, cruce y fase).

## Límites conocidos

- **Godot se probó solo con el renderizador *Compatibility*** (4.5, sin tarjeta gráfica): la intensidad de las luces en *Forward+* y *Mobile* puede necesitar ajuste con `lamp_energy`.
- **Los semáforos no distinguen giros ni peatones:** cada cruce tiene solo dos fases. Las ventanas encendidas se repiten con la textura de la fachada.

- **Los puentes ferroviarios no se elevan** y los túneles no tienen boca: la vía simplemente desaparece.
- **Un puente corto sobre otra calle queda empinado** si sus accesos tienen cruces pegados al puente y no hay dónde hacer la rampa.

- **El clima es una aproximación gruesa.** Sale de la latitud, la altura y una tabla de grandes regiones,
  no de datos de clima: en los bordes de una región o en un microclima puede errar. `--climate` lo corrige.
- **El nivel del agua sale de la elevación,** que tiene varios metros de error: un lago puede quedar algo
  más alto o más bajo que el real, y una esclusa o presa de menos de 2,5 m de desnivel se pierde.
- **Las vitrinas van en todos los muros del edificio,** no solo en el que da a la calle, y dependen de que
  el comercio esté etiquetado en el edificio. Los letreros son genéricos, sin texto.
- **Las fachadas no son fotos.** Son texturas genéricas por tipo de edificio; de las fotos solo se toma el color.
- **Un edificio emblemático no queda idéntico al real.** Mejora su tipo de fachada, color, altura y techo,
  pero no se reconstruyen torres, columnas ni ornamentos que no estén dibujados en OSM.
- **No todos tienen ficha.** Sin ficha en Wikidata o sin foto exterior de día, el edificio queda con el color de la paleta.
- **Las plataformas de aeropuerto** son suelo de hormigón liso: no se dibujan sus marcas ni las posiciones de los aviones.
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
- **Puentes y túneles** no se modelan: los puentes siguen el terreno y los túneles se omiten.
- **Cobertura dispareja.** Donde OSM tiene pocos datos, edificios y árboles salen de fuentes automáticas:
  las plantas pueden estar corridas un par de metros o faltar bajo árboles, la altura es estimada, y un
  árbol plantado marca dónde hay copa, no cada tronco real.

## Datos y licencias

El modelo generado contiene datos de terceros; si lo publicas, incluye estas atribuciones
(también vienen dentro del `.json`):

- Geometría: © colaboradores de OpenStreetMap, licencia ODbL.
- Imagen: © Esri, Maxar, Earthstar Geographics y la comunidad de usuarios GIS. Por omisión solo se lee como
  referencia y no queda dentro del modelo. Si usas `--ground satellite`, las texturas sí son la imagen: revisa las
  [condiciones de uso de Esri](https://www.esri.com/en-us/legal/terms/full-master-agreement) antes de
  distribuir un juego con ellas, o usa otro proveedor con `--imagery-url`.
- Texturas de materiales: Poly Haven y ambientCG, licencia CC0 (no exigen atribución).
- Edificios que faltan en OSM: Microsoft Global ML Building Footprints, licencia ODbL.
- Elevación: Mapzen Terrain Tiles (AWS Open Data).
- Fotos de calle: Panoramax y Mapillary, licencia CC BY-SA. Solo se usa su color; las fotos no se incluyen en el modelo.

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
```

Las pruebas no usan la red.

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
