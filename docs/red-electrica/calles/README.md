# Postes, veredas y alumbrado en cuatro barrios

## Resultado automático sin anotaciones por objeto

La prueba usa el mismo perfil en las cuatro zonas. Con `{"overhead_lines":{"observed_only":true}}` solo se admiten trazados con apoyos cartografiados y se suprimen los enlaces de proximidad, filas sintéticas, acometidas y transformadores estimados. Quedan los postes aislados. Los equipos sin geometría detallada, la altura de montaje, la flecha y el aspecto de los cables son representaciones visuales aproximadas. El alumbrado municipal independiente, la vegetación, el tránsito y las fachadas siguen las reglas habituales del proyecto. La opción es voluntaria para conservar compatibilidad.

|Zona y datos OSM | Calle | Aérea | Apoyos / vanos | Ajustes de posición | Edificios (de ML) |
|---|---|---|---:|---:|---:|
|[Valparaíso](https://www.openstreetmap.org/#map=19/-33.04311111/-71.6279)|![Valparaíso](val_control_calle.jpg)|![Entorno](val_control_aire.jpg)|10 / 0|8|37 (10)|
|[Yanaka, Tokio](https://www.openstreetmap.org/#map=19/35.723643/139.77024)|![Yanaka](jpn_control_calle.jpg)|![Entorno](jpn_control_aire.jpg)|1 / 0|1|69 (2)|
|[Mission, San Francisco](https://www.openstreetmap.org/#map=19/37.761846/-122.410037)|![Mission](sf_control_calle.jpg)|![Entorno](sf_control_aire.jpg)|14 / 12|0|12 (0)|
|[Thompson Street, Wellington](https://www.openstreetmap.org/#map=19/-41.2998932/174.7707023)|![Thompson](nz_despues_calle.jpg)|![Entorno](nz_despues_aire.jpg)|12 / 14|0|57 (0)|

El generador conserva las huellas y las calzadas del proyecto. En un conflicto con la calzada, fachada u otro obstáculo, prueba el borde de la calle elegible más próxima, a 42 cm hacia afuera. Busca hasta 2 m en sentido longitudinal, con desplazamiento total máximo de 5,5 m y en el mismo lado salvo incertidumbre en el eje. Descarta candidatos en accesos, árboles, paradas, huellas y la reserva ferroviaria. Si no hay alternativa conserva el punto original para los filtros posteriores. El desplazamiento es una estimación visual. Los vértices coincidentes acompañan al apoyo. Un ajuste contado no garantiza la posición exacta en terreno.

Los brazos apuntan hacia el eje de la calle. Se reutiliza una luminaria coincidente y se evita duplicar el mástil. En modo estricto se admite una tolerancia de 60 cm. El material, la altura, `pole:shape` o `mapgen:shaft`, `mapgen:coil` y `mapgen:lamp_height` describen objetos individuales. La sección cuadrada o rectangular exige una etiqueta. Sin material declarado se conservan los supuestos regionales preexistentes. Las nuevas reglas geométricas son iguales en todos los países. La paleta procedural de 256 × 128 conserva los tonos de madera, metal, cemento y aisladores en visores que ignoran el color de vértice del GLB.

## Comparación con referencias públicas

La columna inicial usa `4c45e11` con generación de filas desactivada. La segunda activa además el modo estricto. Ambas reciben las mismas [anotaciones experimentales](observaciones.json) en las primeras tres zonas. El código anterior ignoraba las anotaciones en la consulta eléctrica separada. Son estimaciones a partir del aspecto del entorno, incluidas las alturas, anchuras, acabados y correspondencia de postes. Ningún ID de estos ejemplos se incluye en las reglas del producto. Las fotos históricas permiten contrastar tipologías y esquinas. Las cámaras son aproximadas y solo coinciden exactamente entre renders. Los enlaces a vista satelital permiten comparar manzanas.

|Calle|Antes|Después|Referencia real|
|---|---|---|---|
|Almirante Montt y Dimalow|![Antes](val_antes_calle.jpg)|![Después](val_despues_calle.jpg)|![Barcex](val_real.jpg)|
|Yanaka|![Antes](jpn_antes_calle.jpg)|![Después](jpn_despues_calle.jpg)|![Alexey Komarov](jpn_real.jpg)|
|18th y Bryant|![Antes](sf_antes_calle.jpg)|![Después](sf_despues_calle.jpg)|![Pi.1415926535](sf_real.jpg)|
|Thompson, control adicional sin anotaciones|![Antes](nz_antes_calle.jpg)|![Después](nz_despues_calle.jpg)|[Mapa local](https://www.openstreetmap.org/#map=20/-41.2998932/174.7707023)|

|Vista satelital del sector|Antes|Después|
|---|---|---|
|[Valparaíso](https://www.arcgis.com/apps/mapviewer/index.html?center=-71.6279,-33.04311111&level=19&basemap=satellite)|![Antes](val_antes_aire.jpg)|![Después](val_despues_aire.jpg)|
|[Tokio](https://www.arcgis.com/apps/mapviewer/index.html?center=139.77024,35.723643&level=19&basemap=satellite)|![Antes](jpn_antes_aire.jpg)|![Después](jpn_despues_aire.jpg)|
|[San Francisco](https://www.arcgis.com/apps/mapviewer/index.html?center=-122.410037,37.761846&level=19&basemap=satellite)|![Antes](sf_antes_aire.jpg)|![Después](sf_despues_aire.jpg)|
|[Wellington](https://www.arcgis.com/apps/mapviewer/index.html?center=174.7707023,-41.2998932&level=19&basemap=satellite)|![Antes](nz_antes_aire.jpg)|![Después](nz_despues_aire.jpg)|

En Valparaíso se despeja la calzada y en Yanaka se reconoce el brazo corto con bucle y tambor. Estas dos luminarias adosadas dependen de las anotaciones. En ambos casos las fotos muestran haces que faltan en las líneas de la muestra OSM. Quedan sin reproducir esos cables, el empedrado chileno, los aleros y el árbol de esquina japonés. En Bryant el poste de madera sustituye al fuste blanco y se descarta un vano inferido. La fachada industrial sigue siendo aproximada y el autobús de la foto carece de réplica. Thompson conserva 14 vanos y pierde 17 acometidas y dos transformadores inferidos. Las escenas pequeñas muestran el límite del recorte y el relieve suavizado. No se ha validado una coincidencia fotogramétrica.

## Coste en Godot

Godot 4.7.2, GL Compatibility, Mesa llvmpipe, 1280 × 720, MSAA 2×. Una captura por encuadre. Triángulos del informe de exportación y llamadas de dibujo del fotograma completo con sombras. Las diferencias incluyen el cambio de inferencias. No miden FPS ni rendimiento en la máquina del simulador.

|Caso|Triángulos antes → después|Llamadas calle|Llamadas aérea|Triángulos control sin anotaciones|
|---|---:|---:|---:|---:|
|Valparaíso|92 278 → 95 368|472 → 477|304 → 311|95 512|
|Tokio|79 228 → 79 973|373 → 379|286 → 290|97 426|
|San Francisco|35 814 → 38 804|215 → 214|167 → 165|37 786|
|Wellington|98 295 → 99 791|458 → 450|303 → 303|99 791|

En la tesela `tile_0_0` de Wellington, los nodos eléctricos suman 1 749 triángulos cercanos en tres superficies y 134 lejanos en una. La malla lejana conserva fustes, crucetas y un hilo simplificado. El caso de cruces ferroviarios y de avenidas es [sintético](../../red-electrica.md). La validación real de barrios cubre distribución urbana.

## Repetir la prueba

Con las dependencias del proyecto y Godot 4 en PATH, usar dos checkouts separados. Para reproducir la recolección alternativa se necesita un directorio de caché nuevo. El adaptador de prueba copia nodos y vías etiquetados del [API de mapa](https://wiki.openstreetmap.org/wiki/API_v0.6#Retrieving_map_data_by_bounding_box:_GET_/api/0.6/map) a la caché de las tres consultas del proyecto. Omite relaciones y aporta el código de país de cada muestra. Los datos públicos pueden cambiar. La generación posterior se ejecuta sin conexión y sin Wikidata. Se puede omitir la preparación y quitar `--offline` para usar los proveedores normales.

```sh
D=docs/red-electrica/calles
PYTHONPATH=. python "$D/preparar.py" /tmp/muestras-red
python "$D/comparar.py" antes --source /ruta/al/checkout-4c45e11 --output /tmp/vistas-red --cache /tmp/muestras-red --offline --render
for fase in control despues; do
  python "$D/comparar.py" "$fase" --source . --output /tmp/vistas-red --cache /tmp/muestras-red --offline --render
done
python -m mapgen generate -41.2998932 174.7707023 -r 76 --tiles 76 --offline --cache-dir /tmp/muestras-red --no-download-textures --no-photos --texture-size 768 --resolution 0.5 --parked-cars --traffic --visual high --rules /tmp/vistas-red/reglas_nz_despues.json -o /tmp/vistas-red/nz_lod.glb
cp "$D/verificar_lod.gd" /tmp/vistas-red/
godot --headless --path /tmp/vistas-red --script verificar_lod.gd -- nz_lod/tile_0_0.glb nz_lod/tile_0_0_lod.glb
```

## Créditos

- Geometría © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright) y [Microsoft Global ML Building Footprints](https://github.com/microsoft/GlobalMLBuildingFootprints), ODbL. Etiquetas de [postes](https://wiki.openstreetmap.org/wiki/Tag:power=pole) y [farolas](https://wiki.openstreetmap.org/wiki/Tag:highway=street_lamp).
- Relieve [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/). [World Imagery](https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9) © Esri, Maxar, Earthstar Geographics y GIS User Community como referencia de clasificación y color. Las texturas de los modelos se generan sin incorporar estas fotografías.
- Miniaturas originales de Wikimedia Commons, sin edición, solo para comparación. Barcex, [Valparaíso - 20081207-26](https://commons.wikimedia.org/wiki/File:Valpara%C3%ADso_-_20081207-26.jpg), [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). [Otra perspectiva del sector](https://commons.wikimedia.org/wiki/File:Valpara%C3%ADso_-_20081207-23.jpg).
- Alexey Komarov (Alexkom000), [2024-10-20 Tokyo, Yanaka 5](https://commons.wikimedia.org/wiki/File:2024-10-20_Tokyo,_Yanaka_5.jpg), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Otra vista del barrio](https://commons.wikimedia.org/wiki/File:2024-10-20_Tokyo,_Yanaka_2.jpg).
- Pi.1415926535, [Muni route 27 Bryant bus at 18th Street, April 2025](https://commons.wikimedia.org/wiki/File:Muni_route_27_Bryant_bus_at_18th_Street,_April_2025.jpg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). [Referencia adicional en Treat Avenue](https://commons.wikimedia.org/wiki/File:Ocean_View_Branch_tracks_on_Treat_Avenue,_August_2019.JPG).
