# Accesos y circulación sobre geometría real
> **Registro histórico.** [Resultados vigentes y separación de los modelos 3D](traffic-merge.md). El cambio de modelos, colores y LOD mostrado aquí se retiró en `c31a30c`.

Comparación de la primera versión del PR 30 (`e83a11e`) con `9b29542`. Los edificios, la red y la topografía proceden de los mismos datos en ambas versiones. Las rutas, los conductores y la demanda son simulados. Ninguna regla consulta nombres, coordenadas o identificadores concretos. Los códigos de país se suministran como contexto del extracto al generador existente.

## Qué cambia en un lugar nuevo

* En una aproximación de varios carriles, un vehículo ligero en el carril exterior puede tomar un giro hacia el borde correspondiente al sentido de circulación. Se reserva una llegada por aproximación. El selector sigue hasta cuatro tramos para tolerar cortes por pasos de peatones.
* En vías de servicio busca una salida dirigida por anchura hasta ocho tramos y 24 aristas visitadas. Rechaza pasos bloqueados por autos estacionados y subtipos de entrada particular, autoservicio o emergencia. Los buses siguen su itinerario. No se deduce un acceso solo por la presencia de una bencinera.
* La generación filtra plazas sintéticas que ocupan carriles de circulación principales o accesos. Conserva el estacionamiento compartido en calles locales. El controlador anticipa el giro, modera la velocidad y retrasa la reincorporación cuando falta espacio. La carrocería se orienta según el terreno bajo los ejes. Se recuperan los colores en Godot y se añade detalle cercano en furgones, buses y camiones.
* El grafo no representa todas las restricciones de giro, servidumbres ni límites de parcela. Una conexión cartográfica no garantiza permiso legal. No hay búsqueda de plaza libre, maniobra de aparcamiento marcha atrás ni repostaje. Las preferencias y velocidades son estimaciones de animación.

Los planos representan 240 m de ancho con norte arriba. **Naranja discontinuo** indica la trayectoria anterior y **azul** la nueva del mismo vehículo hasta reciclarlo. En gris se muestran ejes y huellas simples de vías OSM, sin reconstruir multipolígonos en este diagrama. Datos © [OpenStreetMap y colaboradores, ODbL](https://www.openstreetmap.org/copyright). Terreno de [Terrain Tiles, Terrarium](https://registry.opendata.aws/terrain-tiles/).

Las imágenes de Godot mantienen cámara y tiempo entre versiones. Las fotos públicas enlazadas documentan el entorno desde otros ángulos, sin usarlas como texturas. Los enlaces a vistas reales orientan el visor a la posición solicitada. La cobertura, fecha y panorámica disponibles pueden variar y no se comprobó alineación fotogramétrica.

## Providencia, Santiago · circulación por la derecha

El sedán que seguía por 128 → 129 ahora recorre 128 → 156 → 157 → 154 → 155 → 130 en el entorno de [Copec](https://www.openstreetmap.org/way/861075797). Ver [entrada](https://www.openstreetmap.org/way/546952496), [salida](https://www.openstreetmap.org/way/546952493) y [cubierta](https://www.openstreetmap.org/way/444828426). El desnivel del terreno y la cubierta sin apoyos suficientes son visibles. La arquitectura no reproduce los detalles de los pabellones reales.

![Vehículo 37](traffic-scenes/cl2.svg)

Vehículo 37 · [Cámaras](../tests/world/traffic_shots/cl.json)

|Vista|Antes|Después|
|---|---|---|
|[Aérea · real](https://www.google.com/maps/@?api=1&map_action=map&center=-33.43024,-70.62338&zoom=19&basemap=satellite) · 15.5 s|![Antes](traffic-scenes/cl2-before-air.jpg)|![Después](traffic-scenes/cl2-after-air.jpg)|
|[Calle · real](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=-33.430276,-70.623036&heading=149.5) · 15.5 s|![Antes](traffic-scenes/cl2-before-eye.jpg)|![Después](traffic-scenes/cl2-after-eye.jpg)|
|[Segundo ángulo · real](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=-33.430312,-70.623186&heading=126.9) · 18.75 s|![Antes](traffic-scenes/cl2-before-side.jpg)|![Después](traffic-scenes/cl2-after-side.jpg)|

[![Referencia pública](https://thumb.wikimedia.org/wikipedia/commons/thumb/8/86/Av._Providencia._14.01.2023.jpg/500px-Av._Providencia._14.01.2023.jpg)](https://commons.wikimedia.org/wiki/File:Av._Providencia._14.01.2023.jpg)

[Rjcastillo, Av. Providencia, a unos 93 m del centro](https://commons.wikimedia.org/wiki/File:Av._Providencia._14.01.2023.jpg) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Otra vista en [Torres de Tajamar, Thorstenbroda](https://commons.wikimedia.org/wiki/File:Torres_de_Tajamar_-_Pavilions.jpg).

## Sunset y La Brea, Los Ángeles · derecha

El furgón pasa de 22 → 9 → 8 a 22 → 9 → 51 → 52 → 53 → 54 → 18 por la [conexión de servicio](https://www.openstreetmap.org/way/711533171) junto a [Mobil](https://www.openstreetmap.org/way/1395632063). La foto de la biblioteca documenta el frente vecino, no la estación. El render todavía simplifica la edificación y las superficies pavimentadas.

![Vehículo 39](traffic-scenes/us.svg)

Vehículo 39 · [Cámaras](../tests/world/traffic_shots/la.json)

|Vista|Antes|Después|
|---|---|---|
|[Aérea · real](https://www.google.com/maps/@?api=1&map_action=map&center=34.09761,-118.34448&zoom=19&basemap=satellite) · 2.9 s|![Antes](traffic-scenes/us-before-air.jpg)|![Después](traffic-scenes/us-after-air.jpg)|
|[Calle · real](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=34.097808,-118.344762&heading=60.6) · 2.9 s|![Antes](traffic-scenes/us-before-eye.jpg)|![Después](traffic-scenes/us-after-eye.jpg)|
|[Segundo ángulo · real](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=34.097691,-118.344382&heading=301.4) · 6.4 s|![Antes](traffic-scenes/us-before-side.jpg)|![Después](traffic-scenes/us-after-side.jpg)|

[![Referencia pública](https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a9/Will_and_Ariel_Durant_Branch_Library%2C_Los_Angeles%2C_California%2C_US.jpg/500px-Will_and_Ariel_Durant_Branch_Library%2C_Los_Angeles%2C_California%2C_US.jpg)](https://commons.wikimedia.org/wiki/File:Will_and_Ariel_Durant_Branch_Library,_Los_Angeles,_California,_US.jpg)

[Clyde Charles Brown, biblioteca Will and Ariel Durant, a unos 61 m](https://commons.wikimedia.org/wiki/File:Will_and_Ariel_Durant_Branch_Library,_Los_Angeles,_California,_US.jpg) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Otra vista en [North La Brea, Benoît Prieur, CC0](https://commons.wikimedia.org/wiki/File:Yellow_truck_North_La_Brea_Avenue_(July_2023).jpg).

## Park Lane y Mount Street, Londres · izquierda

El furgón deja [Park Lane](https://www.openstreetmap.org/way/301909292) y gira por [Mount Street](https://www.openstreetmap.org/way/4253679), de 78 → 79 → 80 a 78 → 29 → 30. La referencia de [Esso](https://www.openstreetmap.org/node/452415458) no proporciona una entrada conectada que permita enrutar al patio. La fachada de ladrillo y los rótulos de la foto no están reconstruidos.

![Vehículo 43](traffic-scenes/uk2.svg)

Vehículo 43 · [Cámaras](../tests/world/traffic_shots/gb.json)

|Vista|Antes|Después|
|---|---|---|
|[Aérea · real](https://www.google.com/maps/@?api=1&map_action=map&center=51.5089,-0.15446&zoom=19&basemap=satellite) · 26.7 s|![Antes](traffic-scenes/uk2-before-air.jpg)|![Después](traffic-scenes/uk2-after-air.jpg)|
|[Calle · real](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=51.508900,-0.154662&heading=331.7) · 26.7 s|![Antes](traffic-scenes/uk2-before-eye.jpg)|![Después](traffic-scenes/uk2-after-eye.jpg)|
|[Segundo ángulo · real](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=51.509008,-0.154402&heading=266.8) · 28.25 s|![Antes](traffic-scenes/uk2-before-side.jpg)|![Después](traffic-scenes/uk2-after-side.jpg)|

[![Park Lane](https://s0.geograph.org.uk/geophotos/07/48/74/7487490_93134283.jpg)](https://www.geograph.org.uk/photo/7487490)

[David Bremner, Park Lane, mayo de 2023](https://www.geograph.org.uk/photo/7487490) · [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/).

## Medición de 60 s por escena

Godot 4.7.2, 1.200 pasos de 50 ms. Cada muestra cuenta un par de rectángulos orientados superpuestos en ese instante. Se toman poses de la simulación, dimensiones según el tipo de vehículo y 4,6 × 1,8 m para cada estacionado. Se excluyen pares de estacionados y diferencias verticales de 1,5 m o más. Un mismo par puede repetirse en muchos pasos. No se mide volumen barrido, contacto con inmuebles, peatones o mobiliario ni física de choques.

|Lugar|Pares distintos|Muestras|De ellas contra estacionados|Activos medios|En movimiento >0,1 m/s|CPU mediana / p95 por paso en µs|
|---|---:|---:|---:|---:|---:|---:|
|Providencia|24 → 2|919 → 17|73 → 0|72,96 → 65,49|33,81 → 27,98|892 / 1115 → 1473 / 1548|
|Los Ángeles|2 → 0|82 → 0|0 → 0|39,95 → 37,40|17,34 → 16,69|529 / 856 → 802 / 876|
|Londres|6 → 0|274 → 0|0 → 0|43,84 → 36,63|30,07 → 27,46|406 / 479 → 738 / 833|

La espera de reentrada reduce la densidad efectiva. Se mantienen 73, 40 y 44 vehículos iniciales, respectivamente. En Providencia se eliminan tres de 43 plazas sintéticas. Con menos vehículos simultáneos y trayectorias distintas, la reducción de solapamientos no aísla el efecto de cada regla. Persisten dos pares en Providencia. La primera muestra de los vehículos 19 y 20 aparece a 32,05 s en las aristas 219 y 12. Los vehículos 36 y 65 se superponen desde una primera muestra a 43 s en las aristas 124 y 125. El aumento de CPU incluye el ajuste al terreno. Medición local de una ejecución del controlador por versión, sin render ni escritura del CSV en el cronómetro. No permite estimar FPS en los juegos.

Godot con GL Compatibility, Mesa llvmpipe, 1056 × 594 y MSAA 4×. Tres vínculos por vehículo en ambas versiones, cercano, lejano y sombra. Las llamadas y primitivas corresponden a la escena completa tras tres cuadros por cámara. No se midieron transiciones LOD continuas en movimiento.

|Lugar|Triángulos exportados|Llamadas aérea / calle / segundo ángulo|Primitivas aérea / calle / segundo ángulo|
|---|---:|---|---|
|Providencia|419069 → 424365|1039 / 634 / 584 → 1007 / 640 / 580|627047 / 505794 / 480769 → 622967 / 511790 / 485609|
|Los Ángeles|400271 → 409145|724 / 783 / 544 → 716 / 757 / 556|513905 / 524464 / 521699 → 512761 / 517654 / 525659|
|Londres|445902 → 461048|1222 / 820 / 939 → 1190 / 809 / 905|1313605 / 991857 / 1262848 → 1309141 / 994797 / 1257694|

## Reproducción

Con las dependencias del proyecto instaladas, usar extractos XML locales pequeños de [OSM API map](https://wiki.openstreetmap.org/wiki/API_v0.6#Retrieving_map_data_by_bounding_box:_GET_/api/0.6/map). Para lotes usar extractos regionales. La caché de prueba requiere conexión inicial para Terrarium. Los datos remotos cambian y pueden cambiar los índices de vehículos. El conversor de prueba toma nodos, vías completas y multipolígonos locales, sin descargar relaciones adicionales.

|Archivo|bbox oeste,sur,este,norte|País, latitud, longitud|Cámara|Vehículo|SHA256 XML|
|---|---|---|---|---:|---|
|cl2.osm|-70.626,-33.433,-70.620,-33.428|CL -33.43024 -70.62338|cl|37|00b4fcf07cdd0b307ab1f12b74a6a2a86f41c8675b88f982e388d6bf170e12ee|
|us.osm|-118.348,34.096,-118.339,34.103|US 34.09761 -118.34448|la|39|c300486fba378b3bd252c880e5d6e65121b268914d8eb991b43273684886bf68|
|uk2.osm|-0.158,51.504,-0.150,51.511|GB 51.50890 -0.15446|gb|43|3fe8e366bce59f0672f18ad4f14613e8c03b2ef43590bfa89885e792a448015b|

Desde la raíz, para la primera fila, con pantalla disponible para capturar imágenes y el proyecto Godot importado. Usar una carpeta temporal para los archivos de salida. Repetir con los parámetros y cámaras de las demás filas. Para el antes usar otro árbol en `e83a11e` con el mismo guion de captura copiado en `docs/godot/tests` y la misma caché.

```bash
export PYTHONPATH="$PWD"
out=$(mktemp -d)
python tests/world/traffic_extract.py cl2.osm CL -33.43024 -70.62338 150 "$out/cache"
python -m mapgen generate -33.43024 -70.62338 -r 150 -o "$out/cl2.glb" --offline \
  --cache-dir "$out/cache" --traffic --parked-cars --instancing --visual high \
  --no-photos --no-landmarks --no-download-textures
godot --path docs/godot --audio-driver Dummy --rendering-method gl_compatibility \
  --resolution 1056x594 --script tests/traffic_capture.gd -- "$out/cl2" \
  "$PWD/tests/world/traffic_shots/cl.json" "$out/cl2-"
godot --headless --path docs/godot --script tests/traffic_capture.gd -- "$out/cl2" trace "$out/cl2.csv"
python tests/world/traffic_clearance.py "$out/cl2.json" "$out/cl2.csv"
# Con la traza de la otra versión guardada en before.csv
python tests/world/traffic_routes.py cl2.osm "$out/cl2.json" before.csv "$out/cl2.csv" 37 > "$out/cl2.svg"
godot --headless --path docs/godot --script tests/road_access.gd
python -m pytest tests/test_vehicle_access.py
```

La prueba sintética comprueba que trasladar la red, rotarla en tres ángulos y cambiar los identificadores OSM conserva la ruta. También refleja la red y las plazas ocupadas a ambos lados, bloquea una salida, verifica que el vehículo vuelve al carril exterior y comprueba continuidad de posición y rumbo. Los casos reales usan la CLI y el importador GLTF de Godot con el controlador del proyecto. No se ejecutaron SMS2 ni Merval.
