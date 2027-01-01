# Volúmenes escalonados por partes de edificio

[Control de siluetas, 800 Columbia y compatibilidad con el importador actualizado](silhouettes.md).

[Actualización por cuerpo con contraste de pasadas de LiDAR y edificios reservados](bands.md).

Ver [ajuste opcional por cubierta y comparación Forward+](roofs.md). Esta página conserva el ensayo inicial de 892393f con OSM como única fuente de alturas.

El motor de `mapgen generate` reconoce una composición cuando las partes cartografiadas cubren la planta, tienen alturas o niveles utilizables y producen al menos dos secciones distintas. La misma regla sirve para un inmueble bajo, varios pabellones o una torre. No necesita fichas de edificio.

En las comparaciones, la columna izquierda corresponde a `c0a1646` y la derecha al nuevo algoritmo. La fila superior muestra la planta y las terrazas. La inferior muestra la silueta desde el lado opuesto. Cámaras ortográficas, mismo encuadre, luz y tamaño por pareja. Son recortes aislados de edificios reales de OSM sobre suelo neutro plano, sin fotos como texturas. El motor anterior ya dibujaba partes. Esta prueba mide la continuidad de la envolvente y sus cotas, no supone que el modelo anterior fuera un prisma.

## Validación independiente

Las fuentes municipales se consultaron después de extraer la geometría. No intervienen en la generación. La intersección sobre unión (IoU) se mide sin ajustar posición, escala ni orientación. Los volúmenes excluyen la falda bajo el suelo. [Valores sin redondear](measurements.json).

| Edificio | Planta OSM / municipal (m²) | IoU de planta | Cota superior del modelo | Volumen (m³) |
|---|---:|---:|---:|---:|
| [Kollhoff-Tower, Berlín](https://www.openstreetmap.org/way/658563176) | 2612 / 2624 | 0,994 | 115 m | 165157 |
| [One Rockefeller Plaza, Nueva York](https://www.openstreetmap.org/way/42500728) | 1639 / 1636 | 0,932 | 149 m | 193241 |
| [John Alden, Seattle](https://www.openstreetmap.org/way/164129842) | 1199 / 1228 | 0,881 | 19,2 m estimados | 16736 estimados |

### Berlín

Las 30 partes definen soportes, pasos bajos y nueve bandas. El contorno indica 25 pisos y 115 m. Una parte indica 26 pisos. El algoritmo conserva 115 m y distribuye las cotas según el máximo de 26. El [Umweltatlas de Berlín](https://gdi.berlin.de/geonetwork/geonetwork/api/records/d8b0505d-f1a8-433b-a8e0-867f106cecb3) ofrece 17 piezas catastrales coincidentes con alturas de escáner láser. Su máximo es 98,784 m y su volumen prismático de referencia es 146938 m³. La IoU volumétrica es **0,834**. El modelo sobreestima el volumen un 12,4 %. Los escalones altos de la silueta evidencian el límite de extrapolar niveles con una sola altura de planta. La referencia extruye desde el suelo y puede incluir espacios abiertos. [Vista del operador del mirador](https://panoramapunkt.de/kollhoff-tower/).

![Proyección ortográfica sobre el eje este, misma escala vertical y horizontal](berlin.svg)

![Kollhoff-Tower antes y después](berlin.jpg)

### Nueva York

Cinco partes con cotas explícitas de 25, 29, 138 y 149 m. El máximo coincide con [The Skyscraper Center](https://www.skyscrapercenter.com/building/one-rockefeller-plaza/9810). La [huella municipal, BIN 1077286](https://data.cityofnewyork.us/resource/5zhs-2jue.geojson?bin=1077286) indica 422,72 pies (128,85 m) en el campo de cubierta. No se sustituye la altura arquitectónica por esa cifra ni se trata la huella como un volumen de control. La textura genérica de oficina no reproduce la piedra del edificio.

![One Rockefeller Plaza antes y después](plaza.jpg)

### Seattle

Seis piezas de uno, cuatro, cinco y seis pisos. La mayor parte del bloque es de cinco pisos, con un cuerpo más alto retranqueado. La [presentación municipal de conservación histórica, pág. 27](https://www.seattle.gov/documents/departments/neighborhoods/historicpreservation/landmarks/landmarkspreservationboard/meetingdocuments/casselcrag_designation_presentation_2021_09_15.pdf#page=27) permite contrastar la fachada. La [huella de 2023 de Seattle](https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/Building_Outlines_2023/FeatureServer/0) procede de ortofotos. No incluye alturas. El paso estimado es 3,2 m. No se verificaron los metros ni el volumen de este inmueble de forma independiente.

![John Alden antes y después](alden.jpg)

### Control sin escalones

La [Tour Swiss Life de Lyon](https://www.openstreetmap.org/way/62339403) mantiene su huella y cubierta plana. El GLB se conservó byte a byte. [Referencia de calle](../offices/sites/survey.md).

![Control prismático](swiss.jpg)

## Método y límites

* Se conservan las rutas especializadas con perfiles explícitos y se da prioridad a las secciones de oficinas ya resueltas. El camino general evita edificios incompletos, componentes con propietario ambiguo, techos inclinados, vías ferroviarias próximas y recortes de borde. Si faltan datos o hay contradicciones métricas, sigue disponible el manejo anterior de partes. Un contorno sin evidencia ya no genera escalones al azar por defecto. El estilo opcional se registra como `estimated_style`.
* La interfaz `massing.envelope(outline, solids, maximum)` recibe sólidos verticales `Solid(footprint, bottom, top)` en coordenadas locales métricas desde una misma referencia. Permite suministrar prismas de otro productor 3D sin un lector de CityJSON o GML adicional. El adaptador de formatos y la integración con #41 no se probaron. Se admiten hasta 64 piezas y 32 intervalos por conjunto.
* Se intersectan las cotas de cambio con el conjunto de sólidos activos. Las uniones conservan patios, partes separadas y retiros laterales. Se dibuja el perímetro exterior y de patios de cada corte, la diferencia superior para las terrazas y la inferior invertida para los voladizos. Las cubiertas comparten proyección UV métrica y material PBR. Se evita el oclusor macizo de la huella completa. El reporte `stats.massing` incluye fuente, módulo estimado de fachada, cortes, cantidad de cuerpos y volumen.
* Los niveles solos producen `osm_levels_estimated`. Se usa altura documentada dividida por el recuento dominante cuando está disponible y, en su defecto, el paso base del proyecto. `osm_heights` significa cotas métricas cartografiadas. No implica exactitud topográfica. Las huellas de paso peatonal en el grafo y el acondicionamiento del terreno siguen usando el contorno agregado. El gálibo geométrico se preserva en la malla. No se verificó circulación bajo los voladizos.
* La envolvente comparte material de fachada y cubierta del conjunto. No conserva cada acabado interior ni los equipos, balcones y remates procedurales de cada parte. Se evita poner estas piezas dentro de las terrazas o sobrepasar la altura indicada. Puede haber un cambio de fase de la textura cuando cambia el perímetro.

## Coste medido

Godot 4.5.1, OpenGL Compatibility, Mesa llvmpipe, ventana de 680 × 680. Se importaron ambos GLB por GLTFDocument. Se omitieron oclusores de la vista y se leyó `RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME` tras seis cuadros. Las dos vistas dieron el mismo conteo. Las cifras incluyen suelo y elementos de escena. La reducción incluye detalles omitidos y agrupación de materiales. No son pruebas de FPS en SMS2, Merval o una GPU dedicada.

| Caso | Triángulos visibles antes → después | Llamadas por cuadro antes → después |
|---|---:|---:|
| Berlín | 9441 → 5123 | 23 → 5 |
| Nueva York | 6451 → 3429 | 21 → 5 |
| Seattle | 6196 → 3464 | 18 → 5 |
| Lyon | 4878 → 4878 | 13 → 13 |

## Repetición

Extractos de vías y etiquetas seleccionadas © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL 1.0. Los identificadores solo se usan en los datos de prueba. Se llama a la CLI con el servicio de mapas sustituido por la captura, sin descarga de texturas, fotos, hitos ni ML. La prueba de regresión también activa la ruta de hitos para Berlín.

```sh
export PYTHONPATH=.
git worktree add --detach /tmp/base-steps c0a1646
PYTHONPATH=/tmp/base-steps python examples/massing/export.py /tmp/base-steps-out
python examples/massing/export.py /tmp/steps-out
cmp /tmp/base-steps-out/swiss.glb /tmp/steps-out/swiss.glb
python -m pytest -q tests/test_massing.py tests/test_iconic.py tests/test_residential.py tests/test_office_sites.py tests/test_offices.py tests/test_volumes.py tests/test_architecture.py tests/test_residential_sites.py
mkdir -p /tmp/gproject
echo 'config_version=5' >/tmp/gproject/project.godot
godot --path /tmp/gproject --rendering-method gl_compatibility --audio-driver Dummy --resolution 680x680 --script "$PWD/examples/massing/check.gd" -- /tmp/base-steps-out/*.glb /tmp/steps-out/*.glb
```

Las consultas de contraste se descargan por separado y pueden cambiar con las actualizaciones municipales. El diagrama resume alturas del Umweltatlas de Berlín, Geoportal Berlin / Gebäudehöhen, a escala común.

```sh
curl -fsSL 'https://gdi.berlin.de/services/wfs/ua_gebaeudehoehen?service=WFS&version=1.0.0&request=GetFeature&typeName=ua_gebaeudehoehen:gebaeudehoehen&outputFormat=application%2Fjson&srsName=EPSG:4326&bbox=13.3744,52.5088,13.3754,52.5093,EPSG:4326' -o /tmp/berlinref
curl -fsSL 'https://data.cityofnewyork.us/resource/5zhs-2jue.geojson?bin=1077286' -o /tmp/nygeo
curl -fsSL 'https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/Building_Outlines_2023/FeatureServer/0/query?geometry=-122.32705365,47.60924610&geometryType=esriGeometryPoint&inSR=4326&outSR=4326&outFields=*&f=geojson' -o /tmp/searef
python examples/massing/compare.py /tmp/berlinref /tmp/nygeo /tmp/searef
```
