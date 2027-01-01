# Vivienda colectiva con altura externa y varias vistas

[Auditoría por inmueble](survey.csv) · [Créditos de las vistas utilizadas](survey-credits.csv) · [Código](../../mapgen/residential_survey.py) · [Ensayo anterior](validation.md)

## Qué cambia

El preprocesador opcional toma geometría Overpass y admite alturas de cualquier colección GeoJSON WGS84, pasando el nombre del campo y el factor de conversión a metros. Se conservan los edificios completos residenciales inequívocos que deja el filtro común de partes. Las partes y los vecinos bloquean rayos. Los conjuntos resueltos por partes mantienen sus propias alturas OSM y quedan fuera de la transferencia de alturas de edificios completos. Se descartan identificadores ambiguos y relaciones descompuestas en varios polígonos.

La coincidencia exige intersección sobre unión (IoU) de al menos 0,78, sin segundo candidato superior a 0,15 y con un solo destino por polígono externo. Se respeta la altura OSM. Si falta evidencia se deja la altura vacía en la auditoría y se omite la regla. El generador general todavía puede mostrar un volumen estimado en tales casos. Los valores externos son atributos de la fuente, con posibles diferencias de criterio entre alero y coronación.

Cada segmento exterior de 8 a 55 m en edificios de 8 a 55 m de altura conocida se busca en panorámicas completas con rumbo, autor y precisión horizontal declarada de hasta 3 m. Se exigen cámaras exteriores, separación de al menos 1,8 m y trece rayos sin edificios interpuestos. El último punto de vista se reserva antes de comparar imágenes. Las otras dos o tres tomas se rectifican sobre el plano del muro a 16 píxeles por metro. Se elige la pareja con mayor correlación del detalle tras una traslación acotada, con mínimo 0,48 y al menos tres huecos persistentes con una fila repetida. El control no interviene en el ajuste ni en la selección.

Las cajas de huecos oscuros comunes a ambas vistas se miden en metros. Los cantos y barras repetidos sugieren antepechos, y los huecos altos próximos al suelo sugieren accesos. Dos intervalos admisibles entre filas permiten estimar un ritmo de planta. El GLB conserva la huella y el techo, superpone sólo la parte superior de la fachada rectificada y añade alféizares, barandillas someras y marcos como geometría de detalle. El plano se comprueba de nuevo por centro geográfico, orientación, longitud, altura y medianera. Se descartan los 2,75 m inferiores de textura para reducir la exposición de peatones y autos. Los marcos son hipótesis y no modifican el grafo de acceso. El ritmo se incluye en la auditoría, sin sobrescribir pisos OSM. La profundidad de balcones, el cielo visible tras las buhardillas, reflejos y obstrucciones por árboles siguen sin resolverse.

## Alturas ocultas

Se repitió el [ensayo de 80 etiquetas](validation.md) con la geometría de [NYC Building Footprints](https://data.cityofnewyork.us/Housing-Development/Building-Footprints/5zhs-2jue), campo `height_roof` en pies, y [IGN BD TOPO](https://geoservices.ign.fr/bdtopo), campo `hauteur` en metros. Ningún valor de altura OSM interviene en el cruce geométrico. Se obtuvieron 25 de las 32 referencias de Nueva York y 2 de 9 de París. Para estos mismos 27 controles el error absoluto medio frente a OSM pasó de 10,34 a 2,00 m y la mediana de 6,95 a 0,04 m. Las fuentes pueden compartir origen. Quedaron 53 sin altura externa validada, incluidos los 39 casos en zonas sin capa externa. El promedio anterior de 7,95 m cubría las 80 referencias y no es directamente comparable con 2,00 m.

## Seis recortes nuevos sin anotación

| Zona | Polígonos | Altura OSM | Altura externa aplicada | Sin altura | Frentes candidatos | Frentes aceptados |
|---|---:|---:|---:|---:|---:|---:|
| Burdeos | 69 | 0 | 46 | 23 | 2 | 0 |
| Grenoble | 185 | 0 | 109 | 76 | 3 | 0 |
| Lille | 33 | 0 | 20 | 13 | 1 | 1 |
| Lyon | 107 | 0 | 80 | 27 | 16 | 3 |
| Nantes | 266 | 0 | 197 | 69 | 17 | 4 |
| Rennes | 141 | 7 | 73 | 61 | 0 | 0 |
| Total | 801 | 7 | 525 | 269 | 39 | 8 |

El denominador incluye viviendas sin número de plantas y edificios bajos. Dos series incompletas, 29 rechazos por evidencia insuficiente y ocho ajustes. Sólo cuatro de los ocho alcanzaron también 0,48 en la toma reservada. Entre los ocho se detectaron 65 huecos, siete posibles barandillas, dos posibles accesos y dos ritmos de planta. No se dispone de verdad de campo para estas detecciones. Las categorías de confianza describen el tipo de evidencia, sin calibración probabilística. Una vista reservada puede pertenecer a la misma pasada. Esta prueba no demuestra cobertura mundial.

## Antes, después y control

Se eligió automáticamente la mejor pareja de entrenamiento por recorte. Izquierda y centro son renders ortográficos del GLB, con la misma altura externa, cámara y luz. Derecha es otra foto pública del mismo frente rectificada a la misma escala. Se aísla el edificio para medir el frente. Para las comparaciones del entorno completo véanse [las vistas peatonales y aéreas](sites.md).

### [Lille](https://www.openstreetmap.org/way/42819531)

![Lille, base, reconstrucción y control](survey-lille.jpg)

El aparejo, arcos y miradores se reconocen. El cielo entre las buhardillas permanece impreso en el plano. Productor Métropole Européenne de Lille, septiembre de 2026 según metadatos.

### [Lyon](https://www.openstreetmap.org/way/62307956)

![Lyon, base, reconstrucción y control](survey-lyon.jpg)

La proyección conserva las cornisas y huecos, pero la cubierta estimada tapa la fila superior y queda un poste en la vista. Productor Grand Lyon, mayo de 2020.

### [Nantes](https://www.openstreetmap.org/way/74546101)

![Nantes, base, reconstrucción y control](survey-nantes.jpg)

Se recuperan los arcos y parte de la modulación. La exposición del control, vehículos, vegetación y cubierta estimada limitan la correspondencia. Productor panoramax_nm, julio de 2025.

Geometría © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Alturas IGN BD TOPO. Imágenes derivadas de [Panoramax](https://panoramax.fr/) bajo [Licence Ouverte 2.0](https://alliance.numerique.gouv.fr/licence-ouverte-open-licence/). [Autor, fecha y enlace por toma](survey-credits.csv). Conservar la atribución al distribuir derivados. No se incluyen panorámicas completas.

## Reproducción

Instalar el extra `fusion`. El lector usa archivos locales JPEG equirectangulares nombrados por UUID y metadatos STAC compatibles con Panoramax. Admite `etalab-2.0` y `CC0-1.0`. Usar únicamente catálogos verificados. La entrada normal usa las reglas generadas con la misma zona y versión OSM.

```sh
python -m mapgen.residential_survey osm.json vistas --center "$LAT" "$LON" --catalog stac.json --heights edificios.geojson --field altura --units 1
python -m mapgen generate "$LAT" "$LON" --rules vistas/rules.json -o zona.glb
```

Los comandos de ensayo usan fuentes vivas que pueden cambiar. El ejemplo limita STAC a la primera página de 1.000 registros. El ensayo alimenta el transporte de Overpass con datos XML de la API OSM y ejecuta el CLI sobre terreno plano. El directorio temporal conserva imágenes, identificadores de las tomas, cajas medidas, reglas y controles. Revisar las licencias y la privacidad de los recortes antes de difundirlos.

```sh
export PYTHONPATH=.
python examples/residential_heights.py /tmp/resval /tmp/survey
python examples/residential_field.py /tmp/survey
blender -b -t 4 -P examples/residential_strip_render.py -- /tmp/survey
python examples/residential_field_report.py /tmp/survey /tmp/report
python examples/residential_metrics.py /tmp/survey/*.glb
```

## Controles del render y coste

Correlación del detalle de luminancia contra la vista reservada tras redimensionar y permitir el mismo desplazamiento acotado para ambos renders. Es sensible a oclusiones, escala, paralaje y exposición. La columna `control` del CSV compara la **foto de ajuste** con la foto reservada. Aquí se compara el **render** con esa misma referencia.

| Vista | Correlación antes → después | Triángulos GLB | Materiales | Primitivas |
|---|---:|---:|---:|---:|
| Lille | 0,137 → 0,844 | 6.605 → 6.667 | 16 → 17 | 13 → 14 |
| Lyon | 0,157 → 0,175 | 6.574 → 7.022 | 16 → 17 | 14 → 15 |
| Nantes | 0,135 → 0,147 | 2.980 → 3.332 | 14 → 15 | 13 → 14 |

Godot 4.7.2 headless cargó directamente los seis GLB mediante `examples/residential_runtime.gd`. Los dos modelos de Lille y los de Lyon dieron 11 mallas cada uno y los de Nantes 10. El plano de dos triángulos se agrupa con el edificio y el relieve usa la capa común de detalle. La regresión cubre el comportamiento de LOD del proyecto. Las primitivas son un indicador de coste, sin medición de llamadas reales, GPU, cambios de LOD en marcha o conducción en SMS2/Merval. El ensayo enfocado no probó el servicio Overpass en vivo ni la interfaz gráfica.
