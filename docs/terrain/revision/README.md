# Paños, desgaste y coste desde el tren

Revisión de #52. Cada par compara `1dc5c1a` a la izquierda con `0baad58` a la derecha, en high sin descarga de texturas. Se mantiene la [misma cámara, luz y resolución](../../../examples/terrain_review/render.gd) en Godot 4.5.1 Forward+ por Vulkan llvmpipe. Las comparaciones low y ultra del [estudio inicial](../README.md) corresponden a la primera versión.

## Valparaíso y Londres

En la integración con #44 a `8b62802` usamos el mismo patio y la misma cámara del estudio inicial. La vía portuaria es distinta del trazado comercial de EFE. Se sustituye la retícula uniforme y se eliminan las huellas de neumáticos repetidas en cada baldosa. La variación de tono entre vertidos y las marcas de tránsito se calculan a escala de patio. El lado del mapa de detalle del hormigón pasa de 16,8 a 10,4 m para los mismos 512 píxeles, de 3,28 a 2,03 cm por texel. Las juntas varían de grosor y los bordes se desgastan de forma irregular.

![Vista de tren en el patio](val0.jpg)
![Hormigón junto a la línea pintada](val2.jpg)
![Aparejo de las veredas de Londres](lon1.jpg)

En la vereda típica de 2 m de repetición, las hiladas de 50 cm alternan tres y cuatro piezas. El pavimento de terreno repite cada 6 m y combina siete y ocho piezas por hilada. El tamaño declarado por la biblioteca o el usuario se conserva. Son dimensiones supuestas para síntesis, sin un inventario de paños. En patios de hormigón, `smoothness` tiene prioridad. Solo se estima antigüedad si se conocen tanto `surface:date` como `check_date`. La fecha de apertura del inmueble no fecha una repavimentación. No había evidencia para localizar reparaciones concretas en el patio. Las variaciones de edad se probaron con etiquetas sintéticas.

## Corredor de Merval y Santiago

Se generaron pares adicionales con #44 `7e724fa`, #45 `1accaee` y #49 `ccb6245` en dos copias temporales. Los conflictos entre esas revisiones se resolvieron de igual manera para ambas copias. Se mantuvo la altura del agua de 12 cm y las ondas de #45, las reservas del puerto de #44 y los amarres y filtros de navegación de #49. No se publica código de esas tres revisiones. La prueba importa el GLB en Godot y no comprueba animación de barcos ni circulación en el simulador.

La cabina apunta hacia Puerto sobre [la vía 483135138 de EFE](https://www.openstreetmap.org/way/483135138), cerca de la estación, con cámara a unos 2,3 m sobre el riel. Los 1 406 m de riel en el recorte incluyen vías vecinas. Se mantiene visible el encuentro oblicuo entre terreno y vereda. La intersección geométrica ya existía y no se corrigió cambiando cotas. El control urbano informa de 3 errores y 27 avisos en ambas versiones, incluidas calles o veredas tapadas y un edificio sobre vía. En el patio se mantienen 5 errores y 77 avisos. En Londres persisten dos avisos. Santiago no presenta incidencias del control automático.

![Vía de EFE](metro0.jpg)
![Vereda próxima al ferrocarril](metro1.jpg)
![Encuentro de superficies en pendiente](metro2.jpg)
![Pavimento de plaza en Santiago](stgo1.jpg)
![Detalle de losas en Santiago](stgo2.jpg)

## Medidas

El primer coste se originaba en quince superficies opacas repetidas por material entre nueve sectores, además de las franjas de césped. Reunir todas las opacas en tres superficies redujo las llamadas desde la cabina del patio de 382 a 355, pero elevó las primitivas procesadas, con sombras, de 1 316 522 a 1 483 140. Los sectores grandes perdían descarte independiente. La versión final conserva separados los parches de más de 4 096 triángulos. Solo agrupa por material dentro de bloques de hasta 3 × 3 sectores y 1,2 km de lado en la exportación monolítica. Conserva por separado mapas de color, transiciones y exportaciones por teselas.

La síntesis conserva albedo y normales a resolución completa y filtra los canales de oclusión, rugosidad y metalicidad de 512 a 128 píxeles en high. En el patio, seis juegos procedurales ahorran 7,5 MiB. La estimación suma imágenes embebidas en RGBA8 con mipmaps, sin memoria de geometría, sombras ni compresión de GPU. Las llamadas incluyen sombras en orden de cámara alta, peatón y detalle. No se midieron FPS en hardware de juego.

| Escena high | Triángulos iguales | GLB MB | Texturas MiB | Llamadas por vista |
|---|---:|---:|---:|---:|
| Patio con #44 inicial | 744 972 | 46,97 → 46,69 | 290,3 → 282,8 | 382/332/912 → 363/318/896 |
| Patio con #44, #45 y #49 | 852 471 | 50,17 → 49,89 | 290,3 → 282,8 | 382/332/912 → 363/318/896 |
| Merval | 82 119 | 11,50 → 11,31 | 206,8 → 201,8 | 209/223/454 → iguales |
| Santiago | 211 495 | 17,80 → 17,58 | 174,1 → 167,8 | 1124/934/650 → iguales |
| Londres | 153 811 | 15,43 → 15,21 | 189,3 → 183,1 | 1063/1186/650 → iguales |

En la cabina del patio de #44 las primitivas procesadas quedan en 1 327 869 (+0,86 % frente a la primera versión de #52). Respecto a las 346 llamadas y 274,3 MiB originales de #44 quedan 17 llamadas y 8,5 MiB adicionales. Los cinco pares conservan el grafo byte a byte y los buffers de posiciones e índices de mallas ajenas al terreno. Los recortes de una sola baldosa no pasan por la agrupación. Las pruebas finales seleccionadas pasaron en la rama (49) y en otra copia con #46 (35, con solapamiento).

## Repetición de los recortes nuevos

Geometría © [colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright) y [Mapzen Terrarium](https://registry.opendata.aws/terrain-tiles/). Guardar [Santiago](https://api.openstreetmap.org/api/0.6/map?bbox=-70.655,-33.447,-70.650,-33.444) como `xml/stgo` y [Merval](https://api.openstreetmap.org/api/0.6/map?bbox=-71.6275,-33.0415,-71.6235,-33.038) como `xml/metroxml`. Para cada copia de código repetir la preparación de caché con el módulo mapgen de esa copia, usando los scripts de la revisión nueva. Los resultados varían con las actualizaciones del mapa.

```bash
export PYTHONPATH="$PWD:$PWD/examples"
python examples/terrain_review/prepare.py xml cache-local --cases metro stgo
for caso in metro stgo; do
    if [ "$caso" = metro ]; then set -- -33.03975 -71.6255
    else set -- -33.4455 -70.6525
    fi
    glb="$PWD/${caso}high.glb"
    python -m mapgen generate "$@" -r 125 --visual high --ground catalog --no-download-textures \
        --no-photos --no-ml-buildings --no-landmarks --no-clouds --no-haze \
        --cache-dir cache-local --offline -o "$glb"
    godot --path examples/terrain_review --rendering-method forward_plus --audio-driver Dummy \
        --script render.gd -- "$glb" "$caso" > "${caso}high.vk"
done
```
