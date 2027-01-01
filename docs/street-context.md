# La calle y su entorno

**Izquierda** PR #34 en `2daca8f`. **Derecha** revisión con materiales según OSM, bordes de solera, rebajes y tratamiento de ciclovías. Cada pareja usa la misma cámara, iluminación y fuente de datos. Las fotos reales se enlazan en su publicación original. Los enlaces a Street View solicitan la panorámica más próxima y el rumbo del render, sin garantía de fecha ni de posición exacta. La vista aérea real es cenital y la de Godot es oblicua.

## Santiago · Zenteno y Alonso de Ovalle

[Vista real desde el sur](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=-33.446246,-70.652637&heading=1.6&pitch=-3&fov=90) · [Aérea real](https://www.google.com/maps/@?api=1&map_action=map&center=-33.446021,-70.652629&zoom=20&basemap=satellite) · [Hormigón](https://www.openstreetmap.org/way/449716304) y [adoquines](https://www.openstreetmap.org/way/207822766) · [Foto de contexto del eje Bulnes](https://www.latercera.com/pulso/noticia/estudio-resalta-importante-brecha-en-la-infraestructura-urbana-de-santiago/4WGFG3OBBVBBZHIQZKCJ6J2CS4/)

La transición de material coincide con el cambio de vía. Los cuatro pasos señalizados se ubican en los nodos 13363743484 a 13363743487. Se distinguen los rebajes, el acceso al estacionamiento y el frente comercial. La referencia de Bulnes es del barrio, no de esta esquina. Las huellas incluyen multipolígonos con patios. Los nombres comerciales y acabados de las tiendas generadas requieren verificación.

![Zenteno a altura de cabina](corridors/stgo-walk.jpg)
![Zenteno desde arriba](corridors/stgo-air.jpg)

## Valparaíso · Urriola hacia el plan

[Vista real hacia el norte](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=-33.040734,-71.627739&heading=19.5&pitch=-5&fov=90) · [Aérea real](https://www.google.com/maps/@?api=1&map_action=map&center=-33.040302,-71.627557&zoom=20&basemap=satellite) · [Vía 23704826](https://www.openstreetmap.org/way/23704826) · [Fotos del recorrido por el cerro](https://cromwell-intl.com/travel/chile/valparaiso/uphill.html) · [Frente de Urriola 393](https://baress.cl/bodega-urriola-valparaiso/)

La vía registra dos pistas en un sentido, adoquines y límite de 30 km/h. La pendiente y el encuentro con las veredas condicionan la malla. Los pasos sin demarcación siguen sin franjas. Los edificios se conservan en sus huellas. Faltan detalles de muros de contención, grafitis y fachadas. Más arriba, junto a las escaleras Apolo y Fischer, faltan huellas en el extracto. No se inventaron edificios para rellenar ese vacío.

![Urriola a altura de cabina](corridors/valpo-walk.jpg)
![Urriola desde arriba](corridors/valpo-air.jpg)

## Londres · Victoria Embankment a la altura de Richmond Terrace

[Vista real hacia el norte](https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=51.503024,-0.123519&heading=8.3&pitch=-3&fov=90) · [Aérea real](https://www.google.com/maps/@?api=1&map_action=map&center=51.503392,-0.123432&zoom=20&basemap=satellite) · [Vista peatonal de Stephen Craven](https://www.geograph.org.uk/photo/5139631) · [Vista elevada del corredor](https://www.theguardian.com/environment/bike-blog/2018/nov/30/whos-behind-the-bid-to-get-londons-flagship-bike-lane-ripped-up)

La [ciclovía 1230805886](https://www.openstreetmap.org/way/1230805886) es bidireccional y mide 3,75 m. La [calzada](https://www.openstreetmap.org/way/45114498) indica ciclovía separada. Las fotos muestran asfalto oscuro y una isla pavimentada entre automóviles y bicicletas. La franja se amplía solo si hay una vereda mapeada en el intervalo. El arbolado sigue combinando posiciones OSM y generación procedural. En el recorte falta la orilla opuesta del Támesis.

![Victoria Embankment a altura peatonal](corridors/london-walk.jpg)
![Victoria Embankment desde arriba](corridors/london-air.jpg)

## Evidencia y supuestos

Datos de [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright) y [elevación Terrarium](https://registry.opendata.aws/terrain-tiles/). Cada modelo cubre 250 × 250 m. Se incluyeron las relaciones multipolígono completas, los nodos de señalización y el mobiliario del XML disponible. El terreno se remuestrea a unos 4 m. La geometría de predios se limita a edificios, accesos y superficies mapeadas, sin deslindes catastrales. Las imágenes de terceros se usaron para comparar y no se incorporaron a los materiales.

El patrón de piedra, losas, grosor de borde de 19 cm y abanico de rebaje son estimaciones. La regla urbana solo infiere un delantal de hormigón si un acceso sin material etiquetado comparte nodo con una sola calle y atraviesa su vereda. Se excluye en contexto rural. La prueba específica de acceso es sintética. También son estimados los colores de fachadas, vehículos, peatones y las señales implícitas por las reglas anteriores. El nivel de detalle de edificios depende de los módulos existentes. Una etiqueta de asfalto no garantiza ausencia de pintura en otras ciudades. Se respeta la opción explícita de color de la ciclovía.

## Coste y comprobaciones

Godot 4.7.2 Compatibility con llvmpipe a 1152 × 720. La cámara se sitúa a 1,75 m sobre el terreno. Se habilitó COLOR_0 en los materiales que lo incluyen en ambos GLB. Las llamadas de dibujo incluyen sombras, tráfico, árboles, edificios y mobiliario. Son altas en estas escenas con detalle alto sin instanciación. No se midieron FPS en hardware físico.

| Recorte | Edificios | Desnivel | Triángulos totales | Llamadas a pie | Llamadas aéreas |
|---|---:|---:|---:|---:|---:|
| Santiago | 41 | 3,43 m | 442848 → 443856 | 1998 → 2015 | 2477 → 2486 |
| Valparaíso | 99 | 49,57 m | 275356 → 277444 | 1207 → 1218 | 1567 → 1579 |
| Londres | 49 | 0,84 m | 331799 → 332292 | 997 → 994 | 1140 → 1137 |

Los tres grafos coinciden byte a byte entre revisiones. Los centroides de calzada y pintura bajo el terreno exportado fueron 0 de 9473 antes y 0 de 9845 después, con tolerancia de 1 mm. Separación mínima de 4,22 cm. Esta prueba no cubre todos los puntos ni las caras verticales. Las nuevas mallas RoadsSetts y RoadsSlabs usan el prefijo que conserva el LOD lejano y colisión en la versión cercana. Se probó la selección de capas y la escritura por teselas, sin recorrido interactivo entre LOD.

## Repetir

Descargar los tres XML de [la prueba anterior](corridors.md#repetición) a /tmp/osm. Se añade la relación del río para resolver sus miembros fuera del encuadre. Usar el mismo directorio de entrada para reutilizar la caché de elevación. El adaptador local entrega datos a la entrada `scene.generate` y evita consultas de fotos y descargas de texturas. Las coordenadas solo aparecen en el ejemplo. Usar un proyecto vacío de Godot con pantalla disponible.

```sh
curl -fsSL https://api.openstreetmap.org/api/0.6/relation/28934/full -o /tmp/osm/london-28934.osm
git worktree add --detach /tmp/start34 2daca8f
PYTHONPATH=/tmp/start34 python examples/street_context.py /tmp/osm /tmp/orig
PYTHONPATH=. python examples/street_context.py /tmp/osm /tmp/final
python examples/check_street_context.py /tmp/orig /tmp/final
mkdir -p /tmp/viewer
echo 'config_version=5' > /tmp/viewer/project.godot
godot --path /tmp/viewer --rendering-method gl_compatibility --resolution 1152x720 --script "$PWD/examples/street_context.gd" -- /tmp/orig/*.glb /tmp/final/*.glb
MAPGEN_GODOT="$(command -v godot)" python -m pytest -q tests/test_street_finish.py tests/test_corridors.py tests/test_street_continuity.py tests/test_road_bench.py tests/test_peatones.py tests/test_transito.py tests/test_medidas.py tests/test_datos.py
```
