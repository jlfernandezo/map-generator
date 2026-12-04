# mapgen

Pones unas coordenadas y un radio, y obtienes un modelo 3D de ese lugar listo para Godot:
terreno con relieve e imagen satelital real, edificios, calles, agua y árboles, en un solo archivo `.glb`.

![Centro de Santiago generado con mapgen](docs/preview.jpg)

## Qué genera

| Capa | De dónde sale | Cómo queda |
|---|---|---|
| Terreno | Elevación abierta (Mapzen Terrain Tiles) | Malla con relieve, cortada en baldosas, con la imagen satelital encima |
| Imagen satelital | Esri World Imagery (hasta ~0,25 m por píxel) | Textura del terreno y de los techos |
| Edificios | OpenStreetMap | Plantas extruidas a su altura real si OSM la trae; techo con la foto satelital; fachadas con ventanas repartidas por muro |
| Calles y senderos | OpenStreetMap | Mallas apoyadas sobre el terreno, con el ancho según el tipo de vía |
| Agua y mar | OpenStreetMap | Mallas planas; el mar se aplana a nivel 0 |
| Árboles | OpenStreetMap | Árboles individuales, hileras, y relleno de bosques y parques |

Junto al `.glb` se escribe un `.json` con el origen geográfico, el eje de cada calle (para `Path3D`,
navegación o tráfico) y la posición de cada árbol (para reemplazarlos por los tuyos con `MultiMesh`).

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
| `--no-buildings`, `--no-roads`, `--no-water`, `--no-trees` | Quitar una capa | — |
| `--no-collision` | No generar colisiones en Godot | — |
| `--imagery-url` | Otro proveedor de imagen, como plantilla `{z}/{x}/{y}` | Esri |

`mapgen generate --help` muestra todas. Las descargas se guardan en `.mapgen-cache/`, así que repetir
un lugar es casi instantáneo.

## En Godot 4

1. Copia el `.glb` (y el `.json` si lo vas a usar) dentro de tu proyecto. Godot lo importa solo.
2. Arrastra el `.glb` a una escena.

Detalles de cómo viene el modelo:

- **Ejes y escala:** X es el este, Y es arriba, −Z es el norte. 1 unidad es 1 metro. El punto que elegiste
  queda en el origen, con el suelo en Y = 0.
- **Colisiones:** los nodos `Terrain_*` y `Buildings_*` llevan el sufijo `-col`, con el que Godot crea un
  `StaticBody3D` con colisión exacta al importar.
- **Nodos:** `Terrain_x_y` y `Buildings_x_y` (uno por baldosa, para que Godot descarte lo que no se ve),
  `Roads`, `Paths`, `Rails`, `Water` y `Trees`. Puedes ocultar o reemplazar el material de cualquiera.
- **Materiales:** `Satellite_x_y`, `Facade_Residential`, `Facade_Office`, `Facade_Industrial`,
  `Roof_Generic`, `Roads`, `Paths`, `Water` y `Vegetation`. El color de cada edificio y de cada árbol va
  en el color por vértice.
- **Texturas grandes:** para mapas extensos, en la pestaña *Import* del `.glb` conviene dejar las texturas
  en *VRAM Compressed*.

## Límites conocidos

- **Las fachadas no son fotos.** Son texturas genéricas con ventanas; solo el techo y el suelo usan imagen real.
- **La altura depende de OSM.** Donde no hay altura ni número de pisos, se estima por el tipo y el tamaño del edificio.
- **Los edificios altos se ven «acostados» en la foto.** La imagen satelital no es perfectamente vertical,
  así que sobre 30 m de altura el techo usa una textura genérica en vez de la foto.
- **La elevación tiene unos 30 m de detalle real.** Sirve para cerros y pendientes, no para escalinatas ni muros.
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

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
```

Las pruebas no usan la red.
