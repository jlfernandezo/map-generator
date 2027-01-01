# Pintura urbana • segunda revisión

Comparación con [14990da](https://github.com/jlfernandezo/map-generator/commit/14990dace16b6b47ce4b66f7b879e9b593f30e7e) en cuatro recortes de 300 × 300 m. La [primera comparación con main](README.md) conserva los encuadres y la procedencia de los extractos. Santiago es el único recorrido en vía. Las otras cámaras bajas están en la calle. Tokio fue el caso de reserva en la primera pasada. Ya se había visto al realizar esta revisión y no se ajustaron coeficientes específicos para ese sitio.

[Ver 48 cuadros en movimiento, anterior arriba y actual abajo](cl-run.mp4). La cámara recorre 18,8 m en Santiago en pasos de 40 cm y conserva su rumbo, inclinación, campo visual de 56° y altura. Reproducción a 12 cuadros/s, independiente del rendimiento del equipo.

| Vista | Primera versión | Revisión |
|---|---|---|
| Santiago, ojos a 1,65 m | ![](cl-review-near.jpg) | ![](cl-final-near.jpg) |
| Londres, ojos a 1,65 m | ![](gb-review-near.jpg) | ![](gb-final-near.jpg) |
| Berlín, ojos a 1,65 m | ![](de-review-near.jpg) | ![](de-final-near.jpg) |
| Tokio, ojos a 1,65 m | ![](jp-review-near.jpg) | ![](jp-final-near.jpg) |
| Berlín, sol bajo | ![](de-review-sun.jpg) | ![](de-final-sun.jpg) |
| Berlín, rasante | ![](de-review-angle.jpg) | ![](de-final-angle.jpg) |
| Santiago, cabina | ![](cl-review-cab.jpg) | ![](cl-final-cab.jpg) |
| Santiago, aérea | ![](cl-review-air.jpg) | ![](cl-final-air.jpg) |
| Londres, calle | ![](gb-review-cab.jpg) | ![](gb-final-cab.jpg) |
| Londres, aérea | ![](gb-review-air.jpg) | ![](gb-final-air.jpg) |
| Berlín, calle | ![](de-review-cab.jpg) | ![](de-final-cab.jpg) |
| Berlín, aérea | ![](de-review-air.jpg) | ![](de-final-air.jpg) |
| Tokio, calle | ![](jp-review-cab.jpg) | ![](jp-final-cab.jpg) |
| Tokio, aérea | ![](jp-review-air.jpg) | ![](jp-final-air.jpg) |

## Atlas completos a 1024²

[Anterior, 11 dibujos](old-atlas.jpg). Estas copias JPEG sobre gris muestran las celdas de los PNG RGBA incrustados en cada GLB, antes del tinte por vértice. Santiago usa la semilla genérica porque su extracto no tiene ISO.

| Santiago | Londres |
|---|---|
| ![](cl-atlas.jpg) | ![](gb-atlas.jpg) |
| Berlín | Tokio |
| ![](de-atlas.jpg) | ![](jp-atlas.jpg) |

Cada atlas tiene 16 firmas, 12 letras infladas y 12 piezas, además de la suciedad compartida. Se combinan trazos inventados, presión variable, inclinación, huecos, degradados, bordes dobles, pulverización, gotas y firmas antiguas parcialmente tapadas. Se evitan las últimas ocho celdas de cada tipo según el orden de generación. La semilla ISO distingue repertorios de formas y tintes de manera artística. La evidencia local de arte en OSM favorece las piezas grandes, con reserva de 4 m alrededor de la obra. La geometría y el uso condicionan la escala y la frecuencia. En los cierres ferroviarios, zonas de 14 m comparten un multiplicador de actividad. Dos paneles alineados al mismo nivel pueden alojar una pieza de hasta 5,6 m. Aún son posibles repeticiones y coincidencias visuales fortuitas.

## Evidencia observacional y límites

Son referencias de **composición y agrupación**. Se contaron de forma manual grupos grandes distinguibles por contorno y soportes ocupados en los encuadres enlazados. Las fotos fueron seleccionadas por contener pintura, sin muestreo de muros limpios, longitud calibrada ni coincidencia exacta con las fachadas del ensayo. No se guardan en el repositorio, no se usan como textura y no se calcan obras.

* Londres. Se distinguen al menos tres grupos contiguos en el cierre de [South Bermondsey, Des Blenkinsopp](https://commons.wikimedia.org/wiki/File:Graffiti_at_South_Bermondsey_Station_-_geograph.org.uk_-_7903152.jpg), dos piezas predominantes bajo el puente de [New Cross, Robin Sones](https://commons.wikimedia.org/wiki/File:Trackside_graffiti,_New_Cross_Station_SE14_-_geograph.org.uk_-_2021830.jpg) y varias escalas superpuestas en [SE1, Christine Matthews](https://commons.wikimedia.org/wiki/File:Graffiti_near_Tunnel_under_Railway,_London_SE1_-_geograph.org.uk_-_4862238.jpg). Fotografías de Geograph, CC BY-SA 2.0. La vista londinense generada es más aislada que esos ejemplos ferroviarios.
* Santiago. En [Rafael Sotomayor con Alameda, Rodrigo Fernández](https://commons.wikimedia.org/wiki/File:Calle_Rafael_Sotomayor_con_Alameda_-graffiti_fRF01.jpg), CC BY-SA 4.0, se ven dos niveles de pintura, una intervención grande arriba y un mural con firmas bajas. Aquí se excluyen las fachadas con huecos, de modo que se pierde ese tipo de superposición de plantas.
* Berlín. En [Berlin 2006 graffiti railway, Smiley.toerist](https://commons.wikimedia.org/wiki/File:Berlin_2006_graffiti_railway.jpg), CC BY-SA 4.0, destacan varias piezas en una franja a un lado de la vía. En el extracto de prueba hay 37 referencias de arte, incluidas las exteriores al recorte, sin garantía de que sigan vigentes.
* Tokio. [Shibuya, Yuya Sekiguchi](https://commons.wikimedia.org/wiki/File:渋谷グラフィティー_Shibuya_Graffiti_(8177791976).jpg), CC BY 2.0, muestra al menos dos superficies contiguas muy cargadas con trazos y adhesivos. El [estudio de Kōenji](https://www.jstage.jst.go.jp/article/journalcpij/45.3/0/45.3_589/_article/-char/en) contó 3720 grafitis en 1294 puntos en un radio de 600 m, unos 2,87 por punto, con un máximo de densidad alrededor de los 130 m. Son otros barrios, fechas y unidades. Un dibujo procedural puede contener varias capas. No se extrapola esa tasa a Akihabara.

Las reducciones iniciales de 1113 a 28 en Londres y de 1006 a 46 en Tokio miden el efecto de descartar fachadas incompatibles. **La prevalencia real sigue sin validar**. No hay inventario independiente de todas las caras pintables en cada barrio. Las intervenciones generadas son estimaciones, incluso cuando hay arte cercano en OSM. No se interpreta la ausencia de etiquetas como un muro limpio.

## Mediciones de los GLB

| Lugar | Dibujos anteriores → actuales | Firmas / infladas / piezas | Celdas distintas | Con vecino a ≤5 m | Ancho mín. / mediana / máx. (m) | Triángulos totales antes → después | Δ bytes | Llamadas baja / aérea en ambas versiones |
|---|---:|---:|---:|---:|---|---|---:|---|
| Santiago | 170 → 165 | 70 / 37 / 58 | 40 | 141 | 0,60 / 1,93 / 5,26 | 232436 → 232390 | +272124 | 72 / 66 |
| Londres | 28 → 21 | 10 / 5 / 6 | 21 | 14 | 0,66 / 1,80 / 4,90 | 390306 → 390284 | +283984 | 162 / 117 |
| Berlín | 11 → 11 | 7 / 2 / 2 | 11 | 4 | 0,67 / 1,21 / 5,40 | 198047 → 198031 | +280628 | 281 / 102 |
| Tokio | 46 → 46 | 34 / 4 / 8 | 28 | 26 | 0,59 / 0,98 / 3,70 | 228380 → 228380 | +285264 | 243 / 103 |

El ancho incluye el margen transparente. Los vecinos se cuentan por distancia entre centros en 3D, incluso en caras opuestas. Santiago tiene 68 dibujos en los 204 m de cierre contando ambos lados y 97 sobre edificios. Londres tiene 4 en medianeras, 4 en estructuras ferroviarias y 13 en muros. Berlín tiene 11 en edificios. Tokio tiene 4 en medianeras, 3 en edificios, 7 en puentes y 32 en estructuras ferroviarias.

El atlas comprimido pasa de 1049328 bytes a entre 1324733 y 1334818. El tamaño decodificado de la base RGBA sigue en 4 MiB. Una llamada fría a `grime.atlas()` con Pillow 13 y NumPy 2.6 costó 2,81 s de CPU frente a los 2,17 s anteriores. Hay caché para cuatro regiones. Se mantiene un material PBR compartido de rugosidad 0,92 y dos triángulos por dibujo antes de recortar. Las manchas van a 30 mm y la pintura a 6 mm. El tinte y la transparencia transmiten parte de la variación de luz y color del soporte. La pintura no copia el mapa de normales del soporte. La prueba de chapa de Berlín representa ondas en el material de un plano. No verifica pintura conformada sobre pliegues geométricos ni sobre relieves profundos.

En los cuatro sitios las dos capturas cercanas sucesivas con cámara quieta coincidieron byte a byte. En los cuadros inspeccionados del trayecto y en los dos ángulos e iluminaciones de Berlín no se apreció alternancia de la pintura con la pared. El sol bajo sobreexpone partes de la chapa. El recorrido presenta aliasing de detalle fino en las vías. La resolución y la compresión limitan la inspección de bordes. No se garantiza la estabilidad en otras cámaras, distancias, precisiones de profundidad ni GPU.

[Auditoría de las mallas](audit.py) sobre 486 triángulos de pintura con normales horizontales y orientación correcta. Cero intersecciones de cajas con los triángulos exportados de calzadas, rieles de acero, señales, escaparates y puertas de garaje reconocidos por nombre de material. No cubre objetos ausentes, ventanas representadas en mapas de textura o mobiliario arbitrario. Se reservan las entradas disponibles en los datos y las puertas de garaje generadas. Se prueban aparte una pendiente sintética del 12 %, una cresta intermedia, accesos y discontinuidades de panel. Las cuatro escenas de ciudad siguen siendo planas.

`mapgen check --max 100` sobre los cuatro GLB dio exactamente los mismos 30 errores de edificios sobre vías y 36 avisos de calles o veredas tapadas en las dos versiones. El diagnóstico interno también conservó sus hallazgos. En el [corredor de 198,17 m de Santiago](README.md#prueba-de-corredor-y-desactivación), `mapgen corridor` propuso 80 dibujos antes del recorte, con 97 triángulos de pintura finales y cero al usar `{"grime":{"graffiti":0}}`. Ambas ejecuciones propusieron 101 manchas, exportaron dos grupos Grime en detalle, ninguno en el LOD y dieron cero hallazgos en `mapgen check` del detalle. Los grupos de 128 m mantienen el corte de 260 m como metadato. El importador GLTF directo usado en la medición no lo aplica.

## Reproducción de la revisión

Geometría © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Seguir los [comandos de descarga, comparación y cámaras](README.md#fuentes-y-reproducción) desde el árbol actual, sustituyendo el SHA del árbol base por `14990dace16b6b47ce4b66f7b879e9b593f30e7e`. Para obtener los detalles, después de la invocación a Godot dentro del bucle, ejecutar también lo siguiente.

```bash
godot --path "$work/project" --rendering-method forward_plus --resolution 800x450 \
    --audio-driver Dummy -s "$PWD/examples/graffiti/review.gd" -- "$work/$variant/$code/map.glb" "$code"
```

El script escribe las capturas al lado del GLB. Los archivos `*.run00.png` a `*.run47.png` de Santiago se apilan verticalmente en el vídeo. Para inspeccionar los atlas originales, abrir la textura de color del material Grime del GLB o escribir a disco los bytes de `mapgen.grime.atlas(region)` para `""`, `"GB"`, `"DE"` y `"JP"`.

### Tiempo de dibujo

Godot 4.5.1 estable f62fdbde1, Forward+, Vulkan 1.4.305 llvmpipe LLVM 19.1.7. Segunda pasada emparejada con `LP_NUM_THREADS=1`, 800 × 450, ocho cuadros medidos tras cinco de calentamiento, con la suite en paralelo. Los promedios en ms por cuadro subieron en tres de los cuatro sitios. La carga compartida de CPU y el tamaño de la muestra impiden aislar el coste o extrapolar a GPU.

| Sitio | Baja anterior → actual | Aérea anterior → actual |
|---|---|---|
| Santiago | 140,5 → 155,9 | 176,9 → 191,4 |
| Londres | 197,1 → 207,6 | 161,9 → 169,1 |
| Berlín | 201,5 → 178,6 | 114,5 → 99,3 |
| Tokio | 250,3 → 264,6 | 93,0 → 99,6 |
