# Línea 5 · Centro de Innovación UC

La [planta de OpenStreetMap](https://www.openstreetmap.org/way/157740163) agrupa cinco partes. Las reglas de Santiago aplican la torre con terrazas a la parte 1387835690 y hormigón sin ventanas a los dos voladizos y los dos anexos. Se pueden usar las mismas formas en otras ciudades mediante las etiquetas locales `mapgen:form=recessed_tower` y `mapgen:form=concrete_volume`. Sin estas etiquetas se mantiene el comportamiento habitual.

La [ficha del Instituto del Cemento y del Hormigón de Chile](https://hormigonaldia.ich.cl/obra-destacada/centro-de-innovacion-uc-anacleto-angelini-un-icono-de-hormigon/) indica 45 m y 11 pisos. Se estimaron los vanos y sus posiciones a partir de las fotos, con incertidumbre de unos 3 m. Las alturas de los voladizos se interpolaron por nivel y las de los anexos se estimaron en 7 m con margen de un piso. Las fachadas opuestas se simplificaron por simetría. Falta verificar el acceso y el acabado del hormigón.

## Comparación

Izquierda, base 077a706. Derecha, reglas nuevas. Arriba se ve la torre de costado. Al centro se mira hacia Pedrero y abajo hacia Camino Agrícola. Las dos vistas longitudinales usan 2,30 m sobre el riel generado. Se renderizaron ambos GLB en Blender 4.3.2 con las mismas cámaras y luz, ocultando la geometría auxiliar de oclusión. Datos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright).

![Torre y ambas aproximaciones](cabina/l5-uc.jpg)

Para regenerar el sector con datos actuales se puede ejecutar desde la raíz

```sh
python -m mapgen generate -33.49779 -70.61526 -r 208 --flat --traffic --no-download-textures --texture-size 512 --no-photos --no-ml-buildings --rules docs/ejemplos/santiago_etiquetas.json -o output/uc.glb
```

La comparación usó un mismo extracto local de OSM con geometrías reconstruidas desde nodos, sin servicios de fotos ni elevación. La escena completa pasó de 499.755 a 500.701 triángulos según MapGen y de 611 a 613 primitivas de malla del GLB. Ambos archivos cargaron en Godot 4.8 sin interfaz con 344 nodos MeshInstance3D cada uno. Queda pendiente medir llamadas de dibujo y FPS en SMS2.
