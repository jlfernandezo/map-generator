# Materiales PBR en Godot 4.5.1

## Plaza de Armas de Santiago

Misma caché de OpenStreetMap, cámara a 1,70 m, luz direccional, 640 × 360 y Forward+ sobre
Vulkan por software (Mesa llvmpipe). A la izquierda se ve la base `c0a1646`. A la derecha
se distinguen las juntas de la vereda y la variación de rugosidad de los adoquines.

| Antes | Después |
| --- | --- |
| ![Vereda y calle originales](antes.png) | ![Vereda y calle con mapas](despues.png) |

Geometría © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL.
La imagen satelital se usó solo para clasificar y estimar tonos. Los materiales de esta
prueba se generaron localmente. El catálogo en línea sigue usando Poly Haven y ambientCG (CC0).

| Medida | Antes | Después |
| --- | ---: | ---: |
| Materiales usados con normal | 30/70 | 36/70 |
| Con normal, oclusión y rugosidad-metal | 19/70 | 35/70 |
| Solo opacos con los tres mapas | 19/57 | 32/57 |
| Primitivas con los tres mapas | 19/298 | 73/298 |
| Triángulos | 193 560 | 193 560 |
| GLB en bytes | 15 312 304 | 16 201 512 |
| Generación en segundos | 73,2 | 61,3 |
| Importación GLTFDocument en ms | 1 116 | 2 065 |
| Llamadas de dibujo, aérea / calle | 291 / 195 | 291 / 195 |
| Texturas en bytes | 147 356 160 | 157 121 024 |
| Memoria de vídeo informada en bytes | 174 483 992 | 184 249 368 |

Se cuentan índices de material referenciados por primitivas, excluyendo cuatro sin uso.
Godot confirmó en los 35 materiales la presencia de tangentes y texturas de normal,
AO, rugosidad y metal, con normal y AO activados en StandardMaterial3D. No hubo errores
de compilación de shader. Los tiempos corresponden a una ejecución por caso con carga
variable. La memoria es la que informa RenderingServer en software. Quedan por medir
la VRAM dedicada y el rendimiento en una GPU física.

## Modelos propios

El repositorio no trae archivos GLB. Se probó [Damaged Helmet de ctxwing, CC BY 4.0](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/DamagedHelmet)
sin redistribuirlo. Al reexportarlo se conservan 5/5 imágenes frente a 1/5 en la base
(3 825 200 frente a 1 546 844 bytes). También se usó como sustituto de prueba de
`bench.glb` con `--models`, `--instancing`, `--no-buildings` y `--no-trees` en la misma zona.
Godot confirmó el cambio de los cuatro mapas de datos desactivados a activos para ese material.
La escena pasó de 0/32 a 11/32 materiales completos, de 4 777 452 a 7 636 796 bytes y de
48 052 736 a 120 404 480 bytes de texturas, manteniendo 128/119 llamadas y 341 057 triángulos.
La generación tardó 29,5/32,9 s y la importación 664/1 203 ms. El coste depende de las
imágenes originales que antes se descartaban. Los modelos conservan su resolución.

## Qué se completa

- En superficies repetibles de suelo, asfalto, vereda, hormigón y cubiertas, además de
  balasto, adoquines, losas y corteza, se conservan los mapas disponibles. Para los ausentes
  se estima microrrelieve a partir del contraste local periódico. Es una aproximación.
  Las normales nuevas usan hasta 512 px por lado y el ORM hasta 256, con el límite de
  `--texture-size` y sin modificar metros por repetición, UV ni distancias de LOD.
- Color y emisión se interpretan como sRGB. Normal OpenGL (+Y), AO y rugosidad-metal
  son datos lineales. En el catálogo local los canales separados ausentes toman valores
  de 255, 230 y 0 respectivamente. El ORM generado contiene los valores finales.
  En GLB los factores siguen multiplicando los mapas. Si faltan tangentes, Godot las genera.
- Se dejan sin relieve añadido cristal, luces, señales, pintura vial, adhesivos, tarjetas
  de vegetación, sombras, oclusores, agua y elementos con acabado liso. Lotes de geometría
  mixta con color por vértice como Props, BuildingTrim y CityDetails carecen de una superficie
  y escala UV comunes. Se respetan las fachadas simplificadas solicitadas con
  `--no-facade-details`, los atlas de observaciones y los materiales definidos por el autor
  de un GLB. Los modos de terreno con imagen por baldosa mantienen su tratamiento propio.

## Reproducción

Crear `rules.json` con `{"shop_signs":{"logos":false}}`. Usar la misma caché en ambas
revisiones, quitar `--offline` al poblarla por primera vez y cambiar el nombre de salida.
Ejecutar el script de revisión desde un proyecto Godot vacío con ventana y rutas absolutas.

```sh
python -m mapgen generate -33.4372 -70.6506 -r 120 --flat --no-photos \
  --no-download-textures --no-ml-buildings --no-landmarks --cache-dir /tmp/cache \
  --offline --rules rules.json -o /tmp/map.glb
godot --rendering-method forward_plus --resolution 640x360 \
  -s /ruta/examples/pbr_review.gd -- /tmp/map.glb
python -m pytest -q tests/test_pbr.py
```
