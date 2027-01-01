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

### Comprobación de los 575,81 m² pendientes

Se trazaron los lotes de la escena de 120 m sin biblioteca externa, reproduciendo el
GLB byte a byte. De los 278,05 m² de `BuildingTrim`, 208,91 corresponden a perfiles
de fachada del ayuntamiento con acabado de acero, 62,93 a puertas de azotea y 6,20
a rejillas. Los 31,77 m² de `CityDetails` son tótems y postes de metro e hidrante.
En los 266,00 m² de `Props` predominan faroles, paradas, papeleras y soportes para
bicicletas. Se mantienen en el denominador por prudencia. No se identificó un lote
mineral o de madera homogéneo que justificase otro mapa. El desglose redondeado
por separado puede diferir del total en una centésima.

## Validación cruzada de catálogo, baldosas y modelos

Prueba temporal en un árbol de trabajo separado con la [biblioteca de #51 en dcbd35e](https://github.com/jlfernandezo/map-generator/tree/dcbd35ebe1658662e46aa8df148af5b8d0f97c47).
Los modelos y el código de esa rama quedan fuera de #46. Se usaron extractos XML de
[OpenStreetMap © sus colaboradores](https://www.openstreetmap.org/copyright) en lugar de las
consultas de red de geometría, mobiliario y señales, siguiendo el ejemplo de revisión de la
biblioteca. La CLI ejecutó `generate` a 100 m de (40.415, −3.6885) y (−33.4375, −70.65055)
y `corridor` en Madrid desde (−3.68945, 40.41495) hasta (−3.68755, 40.41505) en orden GeoJSON,
con ancho 60 m y tramos de 100 m. Opciones comunes tras poblar la caché

```sh
--offline --flat --visual high --no-photos --no-landmarks --texture-size 256 --no-clouds --no-haze --instancing
```

Se descargaron 11 entradas CC0 de [Poly Haven](https://polyhaven.com/license) y
[ambientCG](https://docs.ambientcg.com/license/). Se compararon los bytes procesados por el
catálogo con los exportados en hormigón, tierra, césped, pavimento, asfalto, cubierta plana
y vereda, además de chapa y tejas en Santiago. La cubierta plana conservó la normal y el
albedo descargados y recibió ORM generado al faltar ese mapa en la fuente.

### Copias y transparencia

* Madrid conservó 18 bancas, 12 faroles y 9 papeleras, también al hornear la geometría
  y al repartirla en cuatro baldosas de 100 m. La ruta contiene 9, 6 y 6 respectivamente.
  Santiago incluyó 18 bancas, 32 faroles de dos alturas, 8 papeleras y 6 arbustos.
  El LOD lejano excluye el mobiliario según las capas de `tiles.py`.
* Los cuatro GLB conservaron albedo, normal y ORM idénticos byte a byte, factores, modos
  alfa y doble cara. La imagen compartida por oclusión y metal/rugosidad queda visible
  en `orm_image` por referencia. El importador mantiene los dos usos glTF con sus factores
  y parámetros independientes. El error máximo de UV indexadas fue 0,00000766 tras
  cuantizar, incluida la segunda UV de la banca. Las normales de las instancias eran
  unitarias. Godot generó tangentes para los modelos sin ellas y activó normal, AO,
  rugosidad y metal en los cinco usos de material.
* Dimensiones antes de girar, en metros (ancho × alto × fondo) para la banca de
  1,700 × 0,865 × 0,671 y papelera 0,647 × 0,906 × 0,554. El farol se adapta a
  3,8 o 4,5 m y los arbustos a 0,857–2,002 m de altura.
* El arbusto conserva `MASK` a 0,5, pero su JPEG no contiene alfa y los vértices son
  opacos. No se inventó un recorte de hojas. En un control RGBA reexportado, el mismo
  píxel con alfa 100/255 dejó ver el fondo RGB (76,76,76) con `MASK` y dio (150,62,62)
  con `BLEND`. Las zonas transparentes y opacas coincidieron en ambos modos.

### Coste observado

Godot 4.5.1 Forward+ sobre Vulkan llvmpipe, 640 × 360. Para revisar copias,
ejecutar el script anterior desde un proyecto con `addons/mapgen/gpu_instancing.gd`
y añadir `--instancing` **después** de la ruta del GLB. Sin la extensión, Godot 4.5
muestra una sola copia por grupo en el origen. Se comprobó el recuento en MultiMesh.
Para medir conjuntos se cargó cada GLB en un GLTFDocument separado dentro del mismo
proceso, con desplazamientos X de −64 y +64 m para la ruta. Cámara en (0,95,55)
hacia el origen y sol a (−45,−35,0) grados. MB decimales, una ejecución por fila.

| Escena | GLB MB | Importación ms | Llamadas | Texturas MB | Vídeo total MB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Madrid instanciado | 8,09 | 589 | 131 | 96,52 | 120,49 |
| Madrid horneado | 14,50 | 1431 | 131 | 96,52 | 124,11 |
| Santiago instanciado | 9,85 | 741 | 190 | 138,57 | 162,47 |
| Madrid 4 baldosas cercanas | 3,40 | 924 | 223 | 179,85 | 203,92 |
| Madrid 4 lejanas | 1,33 | 1097 | 60 | 109,85 | 128,07 |
| Ruta 2 tramos cercanos | 3,05 | 645 | 149 | 97,68 | 121,58 |
| Ruta 2 lejanos | 1,33 | 273 | 35 | 54,92 | 73,15 |

Se suman en disco 5,14 MB de texturas compartidas por ambos niveles de las baldosas
y 4,54 MB por los de la ruta. Cargar todas las baldosas simultáneamente elevó la
memoria de texturas un 86 % frente al GLB único. Compartir archivos en disco no
garantiza compartir recursos entre importaciones. Esta prueba carga niveles completos
por separado y no mide la transición del streamer. Los contadores de RenderingServer
corresponden al renderizador por software. Quedan sin medir VRAM física y FPS de GPU.

En Madrid la generación tardó 31,4 s con instancias, 35,2 s horneada y 32,7 s con
baldosas. En Santiago tardó 42,1 s. En el acercamiento a la banca de Madrid, con la
misma cámara y luz, la diferencia absoluta media entre instancias y geometría horneada
fue 0,29 niveles de 255 por canal RGB. En la vista aérea fue 0,026.
