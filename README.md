# mapgen

Pones unas coordenadas y un radio, y obtienes un modelo 3D de ese lugar listo para Godot:
terreno con relieve e imagen satelital real, edificios, calles, agua y árboles, en un solo archivo `.glb`.

![Centro de Santiago generado con mapgen](docs/preview.jpg)

## Qué genera

| Capa | De dónde sale | Cómo queda |
|---|---|---|
| Terreno | Elevación abierta (Mapzen Terrain Tiles) | Malla con relieve, cortada en baldosas, con la imagen satelital encima |
| Imagen satelital | Esri World Imagery (hasta ~0,25 m por píxel) | Textura del terreno y de los techos |
| Edificios | OpenStreetMap + fotos de calle | Plantas extruidas a su altura; techo con la foto satelital; fachadas con ventanas y, donde hay fotos, su color real |
| Calles | OpenStreetMap + [reglas](docs/reglas.md) | Calzada, veredas con solera, pistas demarcadas y pasos de cebra |
| Mobiliario | OpenStreetMap + reglas | Faroles, semáforos, bancas, paraderos y bolardos |
| Agua y mar | OpenStreetMap | Mallas planas; el mar se aplana a nivel 0 |
| Árboles | OpenStreetMap | Hoja ancha, coníferas y palmeras según la especie etiquetada; relleno de bosques y parques |

![Avenida con pistas, veredas, pasos de cebra y faroles](docs/calles.jpg)

Junto al `.glb` se escribe un `.json` con el origen geográfico, el eje de cada calle (con pistas, sentido
y veredas, para `Path3D`, navegación o tráfico), la posición de cada árbol y de cada mueble urbano
(por ejemplo, para poner una luz en cada farol) y las fotos de calle usadas como referencia.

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
| `--resolution` | Metros por píxel de la imagen satelital | 0.3 |
| `--terrain-step` | Tamaño de celda del terreno, en metros | 4 |
| `--chunk-size` | Lado de cada baldosa de terreno, en metros | 512 |
| `--flat` | Terreno plano | no |
| `--flatten-window`, `--flatten-slope` | Qué subidas y bajadas se consideran falsas y se aplanan | 200 m y 5° |
| `--no-buildings`, `--no-roads`, `--no-water`, `--no-trees`, `--no-furniture` | Quitar una capa | — |
| `--rules` | Archivo JSON con tus reglas de calles | reglas incluidas |
| `--models` | Carpeta con tus propios modelos `.glb` | modelos incluidos |
| `--no-photos` | No usar fotos de calle para el color de fachadas | — |
| `--mapillary-token` | Sumar las fotos de Mapillary | solo Panoramax |
| `--no-instancing` | Árboles y mobiliario como mallas fundidas | instanciado |
| `--no-collision` | No generar colisiones en Godot | — |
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

- **Panoramax** se usa siempre; es abierto y no pide clave. Su cobertura en Chile es parcial.
- **Mapillary** tiene mucha más cobertura. Crea un token gratuito en
  [mapillary.com/dashboard/developers](https://www.mapillary.com/dashboard/developers) y pásalo con
  `--mapillary-token` o en la variable `MAPILLARY_TOKEN`.

## Árboles, mobiliario y modelos propios

![Palmeras, árboles de hoja ancha y coníferas](docs/arboles.jpg)

Los modelos incluidos se generan por código, así que no tienen licencias de terceros. Si prefieres los
tuyos, deja archivos `.glb` en una carpeta y pásala con `--models`:

| Archivo | Reemplaza | Orientación esperada |
|---|---|---|
| `tree_broadleaf.glb`, `tree_broadleaf_2.glb`, `tree_broadleaf_3.glb` | Árboles de hoja ancha | — |
| `tree_conifer.glb`, `tree_conifer_2.glb` | Coníferas | — |
| `tree_palm.glb`, `tree_palm_2.glb` | Palmeras | — |
| `lamp.glb` | Faroles | Brazo hacia +X |
| `traffic_light.glb` | Semáforos | Luces hacia −X |
| `bench.glb` | Bancas | Respaldo hacia −Z |
| `bus_shelter.glb` | Paraderos | Abierto hacia +Z |
| `bollard.glb` | Bolardos | — |

Los modelos van con Y hacia arriba, en metros y con la base en el origen. Los árboles se escalan a la
altura de cada ejemplar. Se lee la geometría con su color o textura base; no animaciones.

## En Godot 4

1. Copia el `.glb` (y el `.json` si lo vas a usar) dentro de tu proyecto. Godot lo importa solo.
2. Arrastra el `.glb` a una escena.

Detalles de cómo viene el modelo:

- **Ejes y escala:** X es el este, Y es arriba, −Z es el norte. 1 unidad es 1 metro. El punto que elegiste
  queda en el origen, con el suelo en Y = 0.
- **Colisiones:** `Terrain_*`, `Buildings_*`, `Roads` y `Sidewalks` llevan el sufijo `-col`, con el que
  Godot crea un `StaticBody3D` con colisión exacta al importar.
- **Nodos:** `Terrain_x_y` y `Buildings_x_y` (uno por baldosa), `Roads`, `Sidewalks`, `Markings`, `Paths`,
  `Rails`, `Water`, `Trees_<especie>_<variante>`, `Lamps`, `TrafficLights`, `Benches`, `BusShelters` y `Bollards`.
- **Instanciado:** árboles y mobiliario usan la extensión `EXT_mesh_gpu_instancing`, que Godot importa
  como `MultiMeshInstance3D`. Si tu versión no los muestra, genera con `--no-instancing`.
- **Materiales:** `Satellite_x_y`, `Facade_*`, `Roof_Generic`, `Roads`, `Sidewalks`, `Markings`, `Water`,
  `Leaves`, `Bark` y `Props`. El color de cada edificio, árbol y mueble va en el color por vértice.
- **Texturas grandes:** para mapas extensos, en la pestaña *Import* del `.glb` conviene dejar las texturas
  en *VRAM Compressed*.

## Límites conocidos

- **Las fachadas no son fotos.** Son texturas genéricas con ventanas; de las fotos de calle solo se toma el color.
- **El color real depende de que haya fotos.** Sin token de Mapillary, en muchas zonas de Chile habrá pocas o ninguna.
- **Las veredas siguen la regla, no la realidad.** Su ancho es el de la regla o la etiqueta de OSM, no una medición.
- **La altura depende de OSM.** Donde no hay altura ni número de pisos, se estima por el tipo y el tamaño del edificio.
- **Los edificios altos se ven «acostados» en la foto.** La imagen satelital no es perfectamente vertical,
  así que sobre 30 m de altura el techo usa una textura genérica en vez de la foto.
- **La elevación tiene unos 30 m de detalle real.** Sirve para cerros y pendientes, no para escalinatas ni muros.
  Los lomos falsos que dejan los edificios se aplanan con una [regla ajustable](docs/reglas.md#relieve-falso-terrainflatten).
- **Puentes y túneles** no se modelan: los puentes siguen el terreno y los túneles se omiten.
- **Cobertura dispareja.** En zonas donde OSM tiene pocos edificios, el modelo tendrá pocos edificios.

## Datos y licencias

El modelo generado contiene datos de terceros; si lo publicas, incluye estas atribuciones
(también vienen dentro del `.json`):

- Geometría: © colaboradores de OpenStreetMap, licencia ODbL.
- Imagen: © Esri, Maxar, Earthstar Geographics y la comunidad de usuarios GIS. Revisa las
  [condiciones de uso de Esri](https://www.esri.com/en-us/legal/terms/full-master-agreement) antes de
  distribuir un juego con estas texturas, o usa otro proveedor con `--imagery-url`.
- Elevación: Mapzen Terrain Tiles (AWS Open Data).
- Fotos de calle: Panoramax y Mapillary, licencia CC BY-SA. Solo se usa su color; las fotos no se incluyen en el modelo.

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
```

Las pruebas no usan la red.
