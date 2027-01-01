# Materiales PBR en Godot 4.5.1

## Primera revisión de la Plaza de Armas de Santiago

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

## Cobertura por superficie en la segunda revisión

La comparación parte de `3f16788` y usa los mismos datos de la plaza. Se suman los metros
cuadrados de los triángulos opacos de suelo, calzada, veredas, hormigón, fachadas,
cubiertas, garajes, corteza, toldos y los tres lotes mixtos. Se incluye su geometría
reclasificada. El área de capas superpuestas se cuenta por separado. Es superficie
modelada, no superficie visible ni porcentaje de píxeles de pantalla.

Se exige normal, oclusión, rugosidad-metal y un triángulo UV de área no nula. Por eso
los pretiles, zócalos y caballetes con UV en un único píxel no contaban como cubiertos.
Se mantienen como pendientes incluso las partes lisas que no se pueden distinguir de
otras piezas en los lotes mixtos. Este criterio conservador evita mejorar el porcentaje
simplemente excluyendo materiales difíciles.

| Medida | `3f16788` | Segunda revisión |
| --- | ---: | ---: |
| Superficie cubierta de 241 277,19 m² | 223 398,95 m² (92,590 %) | 240 701,38 m² (99,761 %) |
| Área pendiente en los tres lotes mixtos | 6 100,79 m² | 575,81 m² |
| Materiales opacos con los tres mapas | 32/57 | 35/59 |
| Materiales usados con los tres mapas | 35/70 | 38/72 |
| GLB en bytes | 16 201 512 | 16 312 636 |
| Generación en segundos | 61,3 | 53,8 |
| Importación con tres cámaras en ms | 3 596 | 3 275 |
| Llamadas aérea / calle / banca | 291 / 195 / 127 | 293 / 197 / 129 |
| Texturas en bytes | 157 121 024 | 157 514 240 |
| Memoria de vídeo informada en bytes | 184 249 368 | 184 649 236 |

Los 193 560 triángulos coinciden en posición y orden de esquinas al comparar como
multiconjunto. La oclusión ambiental sigue procesando 21 489 vértices de muro.
Las tres cámaras usan la misma luz. Godot 4.5.1 Forward+ con llvmpipe confirmó
los mapas y las tangentes en los 38 materiales, sin errores de shader.
El incremento fue de 384 KiB en texturas. Las dos llamadas adicionales corresponden
a los lotes de obra con y sin colisión. La cantidad puede variar con las baldosas
y con la combinación de materiales de otras ciudades.

| Banca original | Atlas compartido de madera y acero |
| --- | --- |
| ![Banca original](banca-antes.png) | ![Banca con atlas](banca-despues.png) |

### Los 25 opacos sin mapas completos en la primera revisión

| Materiales | Decisión |
| --- | --- |
| `Props` | Las 20 bancas pasan a `BenchWoodSteel`. El atlas de 2 × 2 m separa las vetas de madera del acero liso en una primitiva por modelo. Quedan 266,00 m² de mobiliario heterogéneo, incluidos faroles y soportes. |
| `BuildingTrim` | Losas de balcón, cornisas, bandas y casetas de azotea pasan a `MineralDetail`. Permanecen 278,05 m² de piezas mixtas, entre ellas puertas y rejillas. |
| `CityDetails` | Se separan fuentes de piedra, pedestales, gradas, lápidas y peldaños donde existen. Permanecen 31,77 m² de piezas de calle, entre ellas el hidrante y elementos del metro. |
| `Awnings` | Trama fina de lona cada 10 cm, con doble cara. Se conservan las franjas de color originales. |
| `Rooftop`, `RoofGear` | Equipos, depósitos, conductos y accesorios con acabado liso. No se separa cada componente de las instancias. |
| `IconicGlass`, `Water`, `FountainWater` | Vidrio y agua conservan sus propios acabados. |
| `ShopSigns`, `StationNames`, `StationLogos`, `HouseNumbers`, `Markings` | Señalización, rotulación y pintura lisa. |
| `TrafficRedOff`, `TrafficAmberOff`, `TrafficGreenOn`, `TrafficWalkRedOn`, `TrafficWalkGreenOff`, `TrafficRedOn`, `TrafficGreenOff`, `Uplights` | Lentes de semáforo y luminarias. Se conserva la emisión. |
| `Leaves`, `Occluders` | Follaje simplificado y geometría de oclusión. |
| `Bronze` | Figuras, placas y cadenas con metal y rugosidad uniformes. Sin pátina inferida. |

Los tres lotes iniciales ceden 5 524,98 m² a acabados específicos (90,56 %).
Las piezas restantes conservan su agrupación. Separarlas por color confundiría
pintura y metal, y fragmentaría las copias de mobiliario. Las caras minerales
comparten una pareja de mapas por metro de repetición. Los mapas nuevos son PNG
procedimentales de hasta 128 × 128. Las caras de fachada de UV constante se separan
después de hornear la oclusión y conservan el color lineal de su muestra original.

En la repetición con `--models` y `--instancing` se verificó la igualdad binaria
de las cinco imágenes del modelo externo. Se comparte cada imagen idéntica entre
materiales y se conservan samplers distintos. No se vuelven a comprimir los JPEG
ni se reduce su resolución. El modelo de prueba tenía cinco imágenes distintas.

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
  de vegetación, sombras, oclusores, agua y elementos con acabado liso. Se respetan las fachadas simplificadas solicitadas con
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
PYTHONPATH=. python examples/pbr_area.py /tmp/primera.glb /tmp/map.glb
python -m pytest -q tests/test_pbr.py
```
