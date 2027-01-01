# Estadios y monumentos por partes

[Revisión actual de cotas, cubiertas y relieve con cuatro comparaciones y auditoría GLB](surfaces/README.md).
[Registro fotográfico automático con el selector de vistas de #37, ejemplos y controles](panoramas/README.md).
[Comparativa actual de distritos con terreno, vecinos, seis fotos de referencia y pruebas sin anotaciones](districts/README.md). Los ejemplos de abajo documentan la primera iteración.
Comparación de modelos generados con datos reales de [OpenStreetMap © sus colaboradores, ODbL](https://www.openstreetmap.org/copyright). Son recortes aislados sobre terreno plano. La cámara ortográfica, la luz, las anotaciones locales y los datos de cada par son iguales. Las fotos enlazadas sirven para contrastar las formas y no se distribuyen con los modelos.

## Ñuñoa · Estadio Nacional Julio Martínez Prádanos

Base 4f2475f | Con equipamiento de OSM
---|---
![Estadio antes](cl-before.jpg) | ![Estadio después](cl-after.jpg)

[Anillo](https://www.openstreetmap.org/relation/8647176) · [Pista](https://www.openstreetmap.org/relation/8647177) · [Marcador](https://www.openstreetmap.org/node/11258835749) · [Foto de referencia](https://commons.wikimedia.org/wiki/File:Estadio_Nacional_de_Chile,_Juegos_Panamericanos_de_2023.jpg)

La pista ocupa el multipolígono real con sus tres huecos. Cuatro puntos de iluminación a 1,2–3,3 m del borde sustituyen las ocho torres inferidas. Dejan de aparecer también como torres genéricas. Se mantienen las luces independientes de las canchas vecinas. El marcador de 7,68 m mira al centro. Su ancho se estima al doble del alto y coincide en este caso con la descripción de OSM.

El rojo de los asientos y la cubierta occidental son observaciones visuales aplicadas a ambos modelos mediante [reglas locales](../../examples/landmark_reference.json). La forma de la cubierta es aproximada. Se estiman el color de la pista, la elevación del marcador, la altura de los focos sin cota y la inclinación de las gradas. OSM declara 32 m y dos niveles para todo el estadio. El control de calidad señala esta discordancia y se conserva la altura explícita. Faltan carriles y detalles de la marquesina.

## París · Arc de Triomphe

Base 4f2475f | Con las partes acotadas
---|---
![Arco antes](par-before.jpg) | ![Arco después](par-after.jpg)

[Contorno](https://www.openstreetmap.org/way/226413508) · [Vano principal](https://www.openstreetmap.org/way/226413522) · [Arquitectura y fotografías del Centre des monuments nationaux](https://www.paris-arc-de-triomphe.fr/content/download/9819261/file/Dossier%20p%C3%A9dagogique%20-%20Arc%20de%20Triomphe.pdf?inLanguage=fre-FR&version=14#page=10)

Quince piezas conservan sus huellas y alturas, incluido el remate piramidal de medio metro. El vano central y los dos laterales se reconocen en las piezas elevadas estrechas. El intradós semicircular se estima a partir del ancho y la orientación de cada pieza. No se han reconstruido los relieves, los casetones ni las inscripciones.

## Berlín · Puerta de Brandeburgo

Base 4f2475f | Con las partes acotadas
---|---
![Puerta antes](ber-before.jpg) | ![Puerta después](ber-after.jpg)

[Cuerpo central](https://www.openstreetmap.org/way/518071791) · [Columna](https://www.openstreetmap.org/way/206159275) · [Referencia visual](https://www.travual.com/blog/berlin/highlights-berlin/)

Se mantienen las 23 partes del cuerpo central con doce columnas de 13,5 m, cinco pasos y una cornisa de 0,8 m. Desaparecen las ventanas y se estiman capiteles a partir del radio. Las partes alcanzan 20 m frente a los 26 m del conjunto. Faltan la cuadriga y su soporte escultórico. El recorte excluye las alas laterales.

## Integración

- `scene.generate` asocia partes tras el filtrado de contornos. Solo activa la ruta para monumentos y puertas compatibles, con propietario inequívoco y alturas válidas. Conserva las partes completas y usa un suelo común. Las partes recortadas, usos independientes y alturas ausentes siguen el flujo anterior. Se respeta la opción de desactivar hitos o arcos.
- `extras.fetch_details` recupera pantallas y pistas junto con las torres en la consulta opcional. Cambia la clave de caché de esa consulta. El estadio busca puntos de iluminación a un máximo de 8 m del perímetro. La proximidad es una inferencia que puede fallar en instalaciones contiguas. Sin datos se conserva la colocación por capacidad o área, salvo si consta `lit=no`. El color de fachada etiquetado tiene prioridad.
- `landmark_forms.py` reutiliza las mallas agrupadas y registra en `stats.building_details` las piezas cartografiadas (`mapped_*`), cotas etiquetadas de luces y aproximaciones (`estimated_*`). Los valores OSM son declaraciones de los colaboradores y pueden ser estimaciones. No se hizo una medición de campo ni se usó reconocimiento automático de fotos.

## Coste observado

GLB completo | Triángulos | Materiales | Primitivas | Bytes
---|---:|---:|---:|---:
Ñuñoa | 56 966 → 56 850 | 22 → 22 | 18 → 18 | 3 746 980 → 3 741 752
París | 6 164 → 3 263 | 13 → 9 | 12 → 5 | 1 418 140 → 302 120
Berlín | 4 684 → 3 433 | 10 → 7 | 9 → 3 | 1 384 960 → 325 952

Las primitivas aproximan los envíos de dibujo por pasada. No se perfilaron draw calls efectivos, FPS, SMS2 ni Merval. Godot 4.7.2 cargó las seis escenas con GLTFDocument en modo headless. El modo `--visual low` limita las gradas concéntricas a diez filas y reduce los lados de los mástiles. Solo la malla sólida de graderías de Ñuñoa, sin luces ni cubierta, pasó de 27 312 a 9 456 triángulos en la prueba de detalle. El LOD de teselas conserva el flujo del proyecto.

## Reproducción desde la raíz

Instala las dependencias del proyecto. El ejemplo baja tres recortes pequeños de la API OSM una sola vez y prepara cachés temporales del formato Overpass para la CLI. No comprueba la disponibilidad del servicio Overpass ni de Wikidata. Los datos de OSM pueden cambiar. Conserva el mismo directorio de recortes para las dos versiones.

```sh
git worktree add --detach /tmp/mapgen-base 4f2475f6feef82054fc2ff6cf559b3e6af99fe47
PYTHONPATH=/tmp/mapgen-base python examples/landmark_cases.py /tmp/before /tmp/landmark-osm
PYTHONPATH=. python examples/landmark_cases.py /tmp/after /tmp/landmark-osm
python -m pytest -q tests/test_landmark_forms.py
```

Los archivos cl.glb, par.glb y ber.glb se abren en Godot. Para repetir las vistas de 720 × 480 px se usaron trimesh 5.2.6, pyrender 0.1.45 y PyOpenGL 3.1.10 en un entorno de render aparte con EGL. Se excluye el material auxiliar de oclusión.

```sh
PYOPENGL_PLATFORM=egl python examples/render_landmark_cases.py /tmp/before /tmp/after
```
