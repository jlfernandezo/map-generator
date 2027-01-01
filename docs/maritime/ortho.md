# Filas de contenedores contrastadas con el PNOA

Se comparó el modo estimado de `8b62802` (izquierda) con el mismo recorte OSM y una ortofoto local (derecha). Arriba se ve la terminal y abajo la cámara de referencia a nivel de tren. Las imágenes del juego se generaron con Godot 4.5.1 Forward+, Vulkan por software y sombras. El pavimento usa el catálogo local. Las ortofotos sólo aportan indicios de posición, orientación y color. **Ninguna cifra es inventario real**.

## Barcelona · BEST

![BEST, antes y después desde el aire y junto al ferrocarril](best-ortho.jpg)

El eje largo de [OSM 385316853](https://www.openstreetmap.org/way/385316853) daba 53,04° desde el este. Las franjas de techos del ortomosaico discurren en sentido transversal. El detector seleccionó 143,04°. El límite gráfico dejó bloques incompletos y omitió parte del patio.

## Valencia · APM

![APM, antes y después con las mismas cámaras](apm-ortho.jpg)

En [OSM 21216340](https://www.openstreetmap.org/relation/21216340), el eje de 118,94° coincidió con el patrón de filas. El nuevo modelo concentra más bahías en los bloques coloreados, con huecos entre ellos.

## Contraste y presupuesto

| Medida | BEST | APM |
|---|---:|---:|
| Fecha del fotograma central según OI.MosaicElement | 2024-07 | 2024-05 |
| Superficie OSM recortada / útil, m² | 660 935 / 576 831 | 323 708 / 255 766 |
| Bahías detectadas antes de exclusiones y presupuesto | 7 045 | 2 250 |
| Bahías modeladas antes → después | 1 390 → 3 553 | 1 346 → 2 072 |
| Cajas estimadas antes → después | 4 800 → 11 807 | 4 800 → 6 627 |
| ISO 20 / 40 pies estimados después | 5 714 / 6 093 | 2 970 / 3 657 |
| Huella GLB en planta, m² | 41 228 → 105 401 | 39 928 → 61 475 |
| Ocupación de superficie útil | 7,15 % → 18,27 % | 15,61 % → 24,04 % |
| Correlación con color por celda | 0,067 → 0,332 | 0,016 → 0,614 |
| Triángulos de cajas | 48 000 → 48 000 | 48 000 → 35 390 |
| Triángulos GLB | 313 438 → 310 142 | 240 478 → 224 908 |
| Draw calls, vista general | 323 → 317 | 421 → 421 |
| Distancia mínima a calzada / edificio, m | 2,22 / 2,53 | 2,34 / 17,06 |
| Distancia a eje de vía / mar, m | 5,70 / 36,80 | 4,91 / 35,31 |

La auditoría proyectó los techos del GLB y verificó normales PBR y mapas de rugosidad/metal. Ambos casos dieron **0 m²** fuera del terminal y **0 m²** superpuestos con mar, vías, edificios y calzadas cartografiados. El margen perimetral de 5 m se aplica al límite real de la terminal, no al recorte. Se comprueba la bahía completa de 12,8 × 2,8 m y se descartan pendientes con desnivel mayor de 42 cm. No se verificaron obstáculos ausentes de OSM ni cotas topográficas de precisión.

Como control espacial se comparó la proporción de superficie de cajas y la de píxeles con diferencia entre canales RGB de al menos 45/255. Se muestreó cada metro y se calculó Pearson en celdas interiores de 25 m (1 002 y 459 respectivamente). Usa la misma imagen que el detector. También responde a grúas y omite cajas grises, de modo que sólo indica concordancia espacial. No mide precisión absoluta ni valida las alturas.

## Método y límites

* El tensor de gradientes estima un eje por terminal y se ajusta al eje OSM más próximo o su perpendicular a menos de 5°. En cada bahía se buscan techos con contraste en ambos flancos y un vecino a entre 3 y 4,5 m. Se conservan los huecos entre grupos sin pintar carriles ficticios. Sombras, techos de bodegas sin cartografiar, filas oblicuas secundarias y pilas aisladas pueden inducir errores.
* En la vista cenital no se pudieron medir alturas. Se estiman entre uno y cuatro niveles, longitud y tipo high cube. Los pórticos RTG son inferidos según el espacio disponible. Con referencia local se omite el resto de maquinaria auxiliar inferida.
* Se prioriza el entorno ferroviario y se distribuye el resto por bloques de 55 m hasta agotar el presupuesto. A partir de 48 m del eje ferroviario se agrupan los niveles visualmente con un atlas PBR procedural común de cuatro alturas. Se reduce la variedad de color vertical en esos bloques. Los cierres, bisagras y huecos de esquina de hasta 48 puertas próximas usan un único prototipo con alcance de 100 m en el cargador de teselas.
* Para Valparaíso no se encontró una toma con resolución y licencia abierta verificadas. Se mantiene [la estimación anterior de 870 cajas](yards.md). Una imagen sin detecciones deja el patio vacío.
* En una prueba temporal con #45 (`1accaee`) y #49 (`ccb6245`) se añadieron cuatro nodos fijos de Valparaíso y BEST a la escena de ensayo de dos barcos. Las transformaciones originales permanecieron iguales durante movimiento y pausa, con diez sondas y desplazamientos de aproximadamente 0,05 y 0,11 m en los barcos. Fue una prueba de escena aislada, sin integrar las ramas ni modificar shaders.

## Procedencia y reproducción

[© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright), [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) y [PNOA MA © IGN/CNIG, scne.es](https://www.ign.es/wms-inspire/pnoa-ma?SERVICE=WMS&REQUEST=GetCapabilities), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). El WMS de máxima actualidad cambia con el tiempo. Fecha y resolución nominal de 0,25 m corresponden al centro de cada recorte según GetFeatureInfo de OI.MosaicElement. Se solicitó JPEG a 0,4 m/píxel. No se redistribuyen las fotos.

Descargar [best.jpg](https://www.ign.es/wms-inspire/pnoa-ma?SERVICE=WMS&REQUEST=GetMap&VERSION=1.1.1&LAYERS=OI.OrthoimageCoverage&STYLES=&SRS=EPSG:4326&BBOX=2.139720428,41.305108424,2.151679572,41.314091576&WIDTH=2500&HEIGHT=2500&FORMAT=image/jpeg) y [vlc.jpg](https://www.ign.es/wms-inspire/pnoa-ma?SERVICE=WMS&REQUEST=GetMap&VERSION=1.1.1&LAYERS=OI.OrthoimageCoverage&STYLES=&SRS=EPSG:4326&BBOX=-0.322002580,39.448537244,-0.311997420,39.456262756&WIDTH=2150&HEIGHT=2150&FORMAT=image/jpeg). Guardar junto a cada imagen un JSON homónimo con la fecha correspondiente a la versión descargada. Para otras localidades se requiere imagen norte arriba en EPSG:4326, cobertura de toda la escena, hasta 40 megapíxeles y como máximo 0,8 m/píxel.

```sh
echo '{"bbox":[2.139720428,41.305108424,2.151679572,41.314091576],"image":"best.jpg","date":"2024-07","attribution":"PNOA MA © IGN/CNIG, scne.es, CC BY 4.0"}' > bestref.json
echo '{"bbox":[-0.32200258,39.448537244,-0.31199742,39.456262756],"image":"vlc.jpg","date":"2024-05","attribution":"PNOA MA © IGN/CNIG, scne.es, CC BY 4.0"}' > vlcref.json
flags="--visual high --ground catalog --no-download-textures --no-photos --no-ml-buildings --no-landmarks --no-clouds --no-haze"
mapgen generate 41.3096 2.1457 -r 500 $flags --cache-dir cache-best --yard-ortho bestref.json -o best.glb
mapgen generate 39.4524 -0.317 -r 430 $flags --cache-dir cache-vlc --yard-ortho vlcref.json -o vlc.glb
python examples/maritime/audit.py best.glb cache-best --yard --ortho bestref.json
python examples/maritime/audit.py vlc.glb cache-vlc --yard --ortho vlcref.json
godot --path examples/maritime --rendering-method forward_plus --script render.gd -- "$PWD/best.glb" best-photo yard
godot --path examples/maritime --rendering-method forward_plus --script render.gd -- "$PWD/vlc.glb" valencia yard
```

La prueba se ejecutó con `--offline` y cachés preparadas con la API de OSM y Terrarium, sin imagen satelital general. Para la columna izquierda se omitió `--yard-ortho` en el generador anterior y se usó el mismo script de cámara actualizado. Los datos actuales en línea pueden diferir.

## Validación externa · Maasvlakte, Róterdam

![ECT Delta, estimación a la izquierda y ortofoto a la derecha, desde arriba y a nivel de vía](rotterdam.jpg)

Se repitió la prueba fuera de España sobre [Hutchison ECT Delta Terminal](https://www.openstreetmap.org/way/145664537), sin cambiar los parámetros de detección. El [registro neerlandés de metadatos de la capa 2025_ortho25](https://www.nationaalgeoregister.nl/geonetwork/srv/api/records/7b424340-25c5-4c95-8dbf-bf1d87888566/formatters/xml) exige atribución a **Beeldmateriaal.nl**, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Imagen de 2025 vía PDOK, resolución nominal 25 cm, solicitada a 40 cm. Se usa como referencia sin redistribuirla. Cartografía © colaboradores de OpenStreetMap (ODbL). Relieve Mapzen Terrarium.

El eje del polígono OSM era 177,89° desde el este. Los bloques de cajas cruzan el frente de atraque. El detector eligió **103,34°**. Como control independiente, la perpendicular a la recta ajustada por mínimos cuadrados a diez centros de grúas OSM resultó 101,89° (diferencia de 1,45°). Es una comprobación de orientación en este puerto. La regla global no exige que las pilas sean perpendiculares al muelle.

| Mismo generador y cámara | Estimación OSM | OSM + foto |
|---|---:|---:|
| Recinto / superficie útil, m² | 616 078 / 412 195 | 616 078 / 412 195 |
| Bahías representadas | 1 389 | 2 347 |
| Cajas estimadas | 4 800 | 7 808 |
| Huella GLB, m² | 41 202 | 69 619 |
| Ocupación útil | 10,00 % | 16,89 % |
| Pearson en 948 celdas de 25 m | 0,002 | 0,554 |
| Triángulos de cajas | 48 000 | 31 190 |
| Triángulos de escena | 197 140 | 176 018 |
| Draw calls de vista general con sombras | 411 | 411 |

Las longitudes y alturas siguen estimadas. De 2 589 candidatos se conservaron 2 347 tras las exclusiones. La foto y OSM pueden representar momentos diferentes. El color también capta equipos y sombras. No se deduce el inventario de la terminal.

* Se reconocieron diez grúas de muelle `crane:type=gantry_crane` sobre carriles. Las grúas interiores situadas a más de 100 m del agua no se convirtieron en grúas STS. Se reserva el espacio entre apoyos con dos metros adicionales antes de repartir las pilas. Las defensas siguen el borde del agua independientemente del centro del pórtico.
* Los techos del GLB y los apoyos STS dieron 0 m² fuera del recinto y 0 m² sobre las exclusiones auditadas. Distancias de las pilas a los apoyos, calzada, edificio, vía y agua respectivamente de 2,48 / 2,43 / 2,42 / 69,67 / 40,41 m. La auditoría incluye dársenas OSM interiores.
* Cuatro teselas de 425 m en Godot 4.5.1 Forward+ por software. Aislando el equipamiento sin sombras, se midieron 8 llamadas y 46 650 triángulos cerca, 4 y 24 410 lejos y cero en ambas versiones al girar la cámara en sentido contrario. La versión distante usa una caja por bahía y una silueta de 94 triángulos por STS, sin herrajes ni colisiones. La prueba carga los dos niveles por separado.
* Control sin ortofoto en Valparaíso, con la [vía de servicio del puerto](https://www.openstreetmap.org/way/1166205014). Se mantuvieron las 870 cajas estimadas en 251 bahías y 7 447 m² sobre 69 696 m² útiles. Las siete grúas son inferidas. Los mismos controles de intersección dieron 0 m². Distancias mínimas de las cajas a vía, muelle construido y mar de 8,49 / 20,15 / 43,33 m. El informe de la escena urbana completa conserva cuatro calles obstruidas y una señal flotante presentes antes de este cambio.

### Reproducción

Descargar [rot.jpg](https://service.pdok.nl/hwh/luchtfotorgb/wms/v1_0?SERVICE=WMS&REQUEST=GetMap&VERSION=1.1.1&LAYERS=2025_ortho25&STYLES=&SRS=EPSG:4326&BBOX=4.050805578,51.94718216,4.063194422,51.95481784&WIDTH=2125&HEIGHT=2125&FORMAT=image/jpeg) y usar las opciones de generación anteriores. Para replicar el modo sin foto se necesita una caché sin imagen general y ejecutar con `--offline`.

```sh
echo '{"bbox": [4.050805578, 51.94718216, 4.063194422, 51.95481784], "image": "rot.jpg", "date": "2025", "attribution": "Beeldmateriaal.nl via PDOK, CC BY 4.0"}' > rotref.json
mapgen generate 51.951 4.057 -r 425 $flags --cache-dir cache-rot --yard-ortho rotref.json -o rot.glb
python examples/maritime/audit.py rot.glb cache-rot --yard --ortho rotref.json
godot --path examples/maritime --rendering-method forward_plus --script render.gd -- "$PWD/rot.glb" rotterdam yard
mapgen generate 51.951 4.057 -r 425 $flags --cache-dir cache-rot --yard-ortho rotref.json --tiles 425 --instancing -o rot-tiles.glb
godot --path examples/maritime --rendering-method forward_plus --script cull.gd -- "$PWD/rot-tiles"
```
