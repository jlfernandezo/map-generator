# Fachadas públicas desde panorámicas georreferenciadas

> Versión histórica del commit d0f7e25. La [comparación del mosaico multivista](../mosaic/README.md) documenta el funcionamiento actual.

La entrada es un extracto OSM con geometría y edificios vecinos. El algoritmo asocia las tomas a los muros sin anotaciones por edificio. Solo reconstruye el **52 % central de un frente** con imagen rectificada, color y posibles nervios en relieve. El resto de esa pared usa el color mediano estimado. Los otros frentes, alturas sin medir, cubiertas, vehículos, postes, árboles sin cartografía y patios inferidos son **aproximaciones**. Ninguna escena es un levantamiento completo. Las fotos no prueban el estado actual.

## Comparación desde la calle y el aire

Primera fila de cada escuela, fuente rectificada y control reservado. Ambas se proyectan sobre el mismo plano. Luego se muestran dos cámaras, con el resultado anterior a la izquierda y el actual a la derecha. La perspectiva de calle parte del punto Panoramax y apunta al centro del tramo. Incluye más entorno que los recortes frontales. La vista aérea compara modelos, no hay ortofoto de control. Las cámaras son parámetros del visor, nunca del selector.

### [École primaire privée Saint-Sauveur et Saint-Eubert](https://www.openstreetmap.org/way/61669850), Lille

![Fuente](lille-source.png) ![Control](lille-check.png)

![Calle antes y después](lille-walk.jpg)
![Aire antes y después](lille-air.jpg)

[Mediciones y fuentes](lille-report.json). En el tramo de 16,14 m se distinguen el acceso claro y las ventanas horizontales en ladrillo. La altura de 11,3 m es estimada. La corrección inferior prolonga el acceso hasta el suelo. La junta con las franjas lisas laterales es visible. El poste es estimado. Correlación 0,869 y control 0,828. Confianza moderada.

### [École maternelle Cavenne](https://www.openstreetmap.org/way/52438084), Lyon

![Fuente](lyon-source.png) ![Control](lyon-check.png)

![Calle antes y después](lyon-walk.jpg)
![Aire antes y después](lyon-air.jpg)

[Mediciones y fuentes](lyon-report.json). Dos niveles en OSM, 7 m estimados. Se conservan ocho de los diez picos verticales claros del recorte. La posición del acceso en sombra y los extremos quedan incompletos. Correlación 0,658 y control 0,624, inferior al mínimo usado para seleccionar el par. **Confianza baja**. Otra fachada del entorno, way/52438458, también obtiene confianza baja con 0,460 en control. No usar estas asociaciones como evidencia de exactitud métrica.

### Prueba adicional sin ajuste por inmueble

En la [Médiathèque Municipale Jean Lévy](https://www.openstreetmap.org/way/40995416) el mismo código obtiene [0,915 y control 0,936](library-report.json). Es una validación del selector y el recorte. No se exportó esta biblioteca en la serie de renders. Los reflejos sobre vidrio pueden coincidir sin revelar la geometría detrás del cristal.

## Selección y rechazo

* Se reutilizan el lector OSM, Projection, Fetcher, la búsqueda Panoramax de photos, su altura de cámara de 2,2 m y su filtro de cielo y plantas. El catálogo STAC mantiene precisión, licencia, productor, fecha y orientación que la miniatura simplificada no conserva.
* Solo ways de uso admitido. Se exigen 360°, error horizontal declarado de hasta 4 m, distancia normal de 5 a 30 m, toma frontal, cámara exterior y nueve visuales despejadas contra huellas y partes OSM. Hasta cinco posiciones por pared separadas por 1,5 m. No se detectan todos los vehículos, reflejos, personas o ramas. Revisar recortes y permisos antes de distribuir resultados.
* La rectificación calcula rumbo y elevación de cada muestra. Se omiten los extremos por incertidumbre de posición. La banda va de 0,75 m a la altura estimada menos 0,85 m, con tope de 12 m. La imagen se ajusta hasta el suelo. Un panel de dos triángulos usa la vista más frontal del par. La profundidad de las nervaduras es estimada.
* Se descartan imágenes idénticas, sin contraste o con diferencia absoluta media de luminancia superior a 32. Se exige al menos 0,65 en la menor correlación de luminancia y perfil horizontal. Si hay tres o más vistas útiles se aparta la segunda antes de elegir el par. Esta foto no produce textura ni geometría. Confianza moderada requiere 0,75 en el par y 0,65 en control. Las demás aceptadas se marcan bajas. Son indicadores heurísticos, no probabilidades. Las tomas reservadas provienen de la misma secuencia y no garantizan independencia de los errores GPS.
* Se validan ambos extremos del tramo al exportar. La opción sin detalles omite los paneles. Los casos sin par quedan como aproximación en report.json. Las etiquetas de elevaciones y frentes manuales previas tienen prioridad.

## Reproducción desde la raíz

```sh
python -m mapgen.public_views extracto.json /tmp/vistas
python -m mapgen generate LAT LON -r 90 --rules /tmp/vistas/rules.json -o mapa.glb
python examples/public_facades/generate.py /tmp/antes --survey --before
python examples/public_facades/generate.py /tmp/despues --survey
python examples/public_facades/generate.py /tmp/simple --survey --coarse
blender -b -t 6 -P examples/public_facades/render_context.py -- /tmp/antes /tmp/despues
godot --headless -s "$PWD/examples/public_facades/check.gd" -- /tmp/{antes,despues,simple}/*.glb
python -m mapgen.public_views examples/public_facades/validation/library.json /tmp/biblioteca --catalog examples/public_facades/validation/library-catalog.json
python -m pytest -q tests/test_public_views.py tests/test_public_grounds.py tests/test_public_facades.py tests/test_architecture.py tests/test_typology.py tests/test_recognize.py tests/test_datos.py tests/test_tipos_fachada.py tests/test_color_fachadas.py
```

Para datos nuevos sustituir LAT y LON y usar las mismas huellas. La consulta en vivo está limitada a 500 entradas. Para otros proveedores usar un catálogo del mismo esquema con --catalog y --images apuntando a JPEG públicos UUID.jpg de relación 2:1 y ancho de 2048 a 8192 px. La descarga automática admite las derivadas SD del almacenamiento Panoramax verificado por UUID. Se aceptan etalab-2.0 y CC0-1.0. Los ejemplos congelan el catálogo, necesitan red o caché para los JPEG. Los informes conservan la atribución que debe acompañar a los GLB. No distribuir la caché.

| Área de 180 m | Triángulos antes / después / simple | Superficies Godot | MB GLB |
|---|---|---|---|
| Lille | 57 687 / 57 790 / 51 868 | 145 / 146 / 128 | 8,76 / 8,82 / 6,01 |
| Lyon | 104 377 / 104 273 / 90 737 | 183 / 185 / 155 | 12,58 / 12,73 / 8,23 |

Godot 4.7.2 headless. Superficies importadas, sin medición de llamadas GPU o FPS. Un material adicional por frente. Se comprobó la variante sin detalle de fachada, no la transición dinámica entre teselas ni SMS2/Merval. El control geométrico registra cero obstrucciones de calzada. En Lille no hay avisos de vereda. En Lyon se conservan los siete avisos anteriores en vecinos, ninguno en las dos huellas con panel. El control no prueba la ausencia de interferencias visuales de mobiliario. El terreno es plano.

Geometrías recortadas © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Recortes y proyecciones transformados de Panoramax bajo [Licence Ouverte 2.0](https://alliance.numerique.gouv.fr/licence-ouverte-open-licence/), Grand Lyon del 15 de abril de 2021 y Métropole Européenne de Lille del 23 de septiembre de 2026 según el catálogo. UUID, fechas y enlaces de origen en los informes y [catálogos](../../../examples/public_facades/survey). No se publican panoramas completos.
