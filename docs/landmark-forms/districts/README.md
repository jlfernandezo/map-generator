# Hitos en su entorno

Cada par compara el borrador `fb4cbec` con la revisión actual, en Blender Cycles, a 1100 × 680, con idéntica cámara, luz y recorte geográfico por par. La primera columna es una referencia externa con otra óptica, fecha y distancia. Las dos siguientes son renders de GLB. Las cámaras de calle están a 1,68 m sobre el terreno. Las vistas elevadas permiten revisar la implantación. Pulsar una imagen abre el archivo completo.

## Ñuñoa · Estadio Nacional Julio Martínez Prádanos

| Referencia | Antes | Después |
|---|---|---|
| ![Acceso sur real](cl-street-real.jpg) | ![Antes, sur](cl-street-before.jpg) | ![Después, sur](cl-street-after.jpg) |
| ![Aérea real](cl-aerial-real.jpg) | ![Antes, este](cl-aerial-before.jpg) | ![Después, este](cl-aerial-after.jpg) |

La [relación 8647176](https://www.openstreetmap.org/relation/8647176) da el anillo de 283,55 × 192,99 m. La posición del acceso viene de la [parte 1204042654](https://www.openstreetmap.org/way/1204042654). El contraste de la foto sur da cuatro bandas oscuras y el paso de la galería. Se extrapolan 166 módulos y 14 nervios en la cubierta occidental. La pista, cinco posiciones de iluminación y la pantalla vienen del mapa. El jardín y los caminos son los que recupera el motor del entorno. Faltan murales, banderas, detalle de rejas y vegetación de la fecha del evento. La aérea histórica cubre una zona mucho mayor que los 500 m del modelo.

Fotos de [Aeveraal, 2023](https://commons.wikimedia.org/wiki/File:20231101_Coliseo_Estadio_Nacional_2.jpg) bajo [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) y del [Gobierno de Chile, 2011](https://commons.wikimedia.org/wiki/File:Vista_aerea_del_Estadio_Nacional_de_Chile.jpg) bajo [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). Solo se trasladan medidas de la fachada al modelo.

## Berlín · Puerta de Brandeburgo

| Referencia | Antes | Después |
|---|---|---|
| ![Pariser Platz real](ber-street-real.jpg) | ![Antes, este](ber-street-before.jpg) | ![Después, este](ber-street-after.jpg) |
| ![Desde el Reichstag](ber-aerial-real.jpg) | ![Antes, noroeste](ber-aerial-before.jpg) | ![Después, noroeste](ber-aerial-after.jpg) |

La [puerta](https://www.openstreetmap.org/way/518071791) y sus cuatro alas suman 87 partes acotadas. Los pórticos sustituyen las falsas ventanas sobre las columnatas. El [grupo de cubierta](https://www.openstreetmap.org/node/3786417057) ocupa el intervalo de 20 a 26 m y mira al este. Los caballos son aproximaciones. Se ven los pasos hacia la plaza y la vía occidental. La farola, el color de piedra, la alineación de árboles y el fondo urbano difieren de las referencias. La vista elevada está más cerca que la terraza original.

Foto frontal de [Cezary p, Wikipedia polaca](https://commons.wikimedia.org/wiki/File:Berlin-Brandenburg_Gate_overview.jpg). La miniatura, los recortes de relieve y los renders que los incorporan se ofrecen bajo la misma [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). Vista elevada de [DimiTalen, 2017](https://commons.wikimedia.org/wiki/File:View_of_Brandenburger_Tor_from_the_Reichstag_roof_terrace,_Berlin,_2017.jpg), [CC0](https://creativecommons.org/publicdomain/zero/1.0/).

## París · Arco de Triunfo

| Referencia | Antes | Después |
|---|---|---|
| ![Arco real oblicuo](par-street-real.jpg) | ![Antes, sureste](par-street-before.jpg) | ![Después, sureste](par-street-after.jpg) |
| ![Ortofoto real](par-aerial-real.jpg) | ![Antes, cenital](par-aerial-before.jpg) | ![Después, cenital](par-aerial-after.jpg) |

El [contorno](https://www.openstreetmap.org/way/226413508) contiene quince partes. Las cotas alcanzan 50 m. Se miden la losa central y las dos laterales entre apoyos, se estiman intradós de medio punto y se respetan 22 tramos de cadenas de la plaza. El [volumen subterráneo](https://www.openstreetmap.org/way/680443640) deja de cruzar la rotonda en superficie. La vista peatonal es más frontal y despejada que la foto. Los bajorrelieves tienen textura plana y algunos se repiten en la cara opuesta. Las marcas de calzada y las fachadas vecinas siguen incompletas.

Foto de [Guillaume Baviere, 2012](https://commons.wikimedia.org/wiki/File:Arc_de_Triomphe_de_l%C3%89toile,_Paris_7_June_2012.jpg) bajo [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). Ortofoto de [IGN France, 2018](https://commons.wikimedia.org/wiki/File:Paris_-_Orthophotographie_-_2018_-_Place_Charles-de-Gaulle_02.jpg) bajo [Licence Ouverte 1.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence).

Las seis miniaturas se redimensionaron y recomprimieron. Se conserva la licencia indicada de cada una. Se rectificaron, desaturaron y normalizaron los fragmentos arquitectónicos de París y Berlín. Los avisos de atribución también están en los metadatos del exportador. Las licencias de imágenes son independientes del código. Cartografía de [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright) y elevación [Terrarium](https://registry.opendata.aws/terrain-tiles/).

## Qué se obtiene automáticamente

* La ruta normal del generador agrupa las partes por contención, rechaza propietarios ambiguos, respeta alturas y cotas inferiores y estima vanos por orientación, proporción y continuidad de los apoyos. Una losa que cubre toda la planta no genera una bóveda. Los pórticos contiguos se asocian por identidad compartida y los cuerpos de guardia por contacto, protección patrimonial y autoría. En Berlín se recuperan las cuatro alas incluso sin el archivo de observaciones.
* La cancha y los sectores determinan el graderío. La pista debe estar dentro del campo y las torres y pantallas junto al perímetro. Cuando faltan datos se conservan las aproximaciones del motor. `stats.landmark_evidence` distingue cotas cartografiadas, cobertura parcial y sustitución genérica (`fallback`). Es confianza cualitativa sobre la procedencia. No equivale a una probabilidad de fidelidad. Los contadores `estimated_*` identifican inferencias.
* La fotografía calibrada es una ampliación opcional. En los tres ejemplos se revisaron a mano la identidad, la licencia y las zonas de muestreo. El compilador comprueba la huella digital de la imagen, rectifica paneles o calcula intervalos por umbral de Otsu. El motor verifica el objeto de las reglas locales, Wikidata, centro a menos de 5 m y dimensiones con tolerancia del 4 %. `stats.landmark_surveys` identifica fuentes usadas. No hay descubrimiento ni calibración fotográfica automática mundial. Las aéreas se reservan para comparación visual. Vehículos, peatones y parte de la vegetación son procedurales.

## Comprobación independiente sin reglas locales

Se ejecutó el mismo CLI con reglas vacías. Las fuentes siguientes se usaron para contraste, sin intervenir en la extracción. Los anchos son proyecciones de la losa antes de inscribir la curva. Sólo la altura total y el número de vanos se contrastan externamente.

| Lugar | Lectura automática | Contraste |
|---|---|---|
| [Barcelona](https://www.openstreetmap.org/way/377875377) | 3 partes, altura 29 m, un vano de 9,85 m | [Bus Turístic](https://www.barcelonabusturistic.cat/es/arc-de-triomf) publica 30 m. Falta 1 m y el detalle de ladrillo. |
| [Bucarest](https://www.openstreetmap.org/way/217851530) | 26 partes, altura 27 m, un vano de 11,07 m | [Archivo patrimonial rumano](https://cartipostale.cimec.ro/Detaliu.php?criteriu=Her%C4%83str%C4%83u&id=1693) indica 27 m y un vano. Sin validación de frisos. |
| [Nueva York](https://www.openstreetmap.org/way/248166269) | Sin partes acotadas, contorno y altura OSM 20,5 m. El JSON señala `fallback`. | [Washington Square Arch](https://www.history101.nyc/building-the-washington-square-arch-1870) recoge 77 pies, unos 23,47 m. Aquí hay casi 3 m de discrepancia y faltan las [esculturas](https://nycgovparks.org/parks/washington-square-park/monuments/1657). |

## Coste y reproducción

Cada fila incluye terreno, calles, vecinos, vegetación, mobiliario, tráfico y peatones. Se cuentan los triángulos reportados por Map Generator, los materiales y las primitivas almacenadas en los GLB. Las llamadas de dibujo en ejecución dependen de visibilidad, instancias y motor.

| Escena | Triángulos antes → después | Materiales | Primitivas | MB decimales |
|---|---:|---:|---:|---:|
| Ñuñoa | 617664 → 621484 | 74 → 74 | 932 → 932 | 34,81 → 35,06 |
| Berlín | 662877 → 659378 | 86 → 86 | 1231 → 1231 | 42,47 → 42,41 |
| París | 791617 → 801301 | 85 → 85 | 1644 → 1653 | 50,96 → 51,67 |

En Ñuñoa el graderío y la galería aislados, sin pista ni focos, pasan de 31542 a 11122 triángulos al activar detalle bajo. Godot 4.7.2 sin ventana cargó las seis escenas y creó los nodos con GLTFDocument. Las imágenes se renderizaron con Blender, que puede mostrar variantes simultáneas de vehículos. No se midieron FPS, llamadas de dibujo ni circulación en SMS2/Merval.

Desde la raíz del repositorio, con Blender en PATH y conexión para poblar la caché inicial, se pueden reproducir los pares y los controles así.

```bash
python -m pip install -e '.[dev,recognition]'
git worktree add --detach /tmp/landmark-old fb4cbec
PYTHONPATH=/tmp/landmark-old python examples/landmark_districts.py /tmp/before /tmp/district-cache --baseline
PYTHONPATH=. python examples/landmark_districts.py /tmp/after /tmp/district-cache
PYTHONPATH=. python examples/landmark_districts.py /tmp/checks /tmp/district-cache bcn rom ny
for f in /tmp/{before,after}/*.glb; do
  blender -b --factory-startup --python-exit-code 1 --python examples/render_landmark_districts.py -- "$f"
done
python -m pytest -q tests/test_{landmark_context,landmark_forms,iconic,marcas,typology,extras,lejania,architecture}.py
python -m pytest -q tests/test_mapgen.py -k 'landmark or barrier'
```

El script convierte extractos de la API pública OSM en caché local para `python -m mapgen generate` en modo offline con terreno Terrarium y calidad alta. Se desactivan consultas fotográficas en vivo, huellas ML y descargas de texturas del motor. Los cambios futuros del mapa pueden variar las cifras. Se debe conservar la caché local para repetir una captura concreta. No se comprobó Overpass en vivo.
