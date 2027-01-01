# Evaluación automática de accesos

Esta prueba evalúa un rasgo localizable sin anotar cada inmueble. Es independiente del [ensayo asistido con tres fotografías](../grounds/README.md), donde una persona marcó los elementos de las fachadas.

Desde la raíz, con las dependencias del generador, ejecutar

```sh
PYTHONPATH=. python examples/temples/access/evaluate.py /tmp/access-eval
```

El ensayo ejecuta `mapgen generate` con cada recorte en una caché local, sin reglas adicionales, fotos, relieve ni descarga de texturas. Guarda 22 GLB y sus informes. Al terminar lee [las etiquetas reservadas](checks.json) y actualiza [las predicciones](predictions.json). Para uso normal basta generar un área con detalles de fachada activos. El detector opera sobre las geometrías de la escena y no consulta estos archivos.

## Qué se infiere

* El índice espacial se comparte con el cálculo de espacio libre. Se consideran extremos de caminos peatonales y escaleras a un máximo de 80 cm de un segmento exterior de al menos 3 m. La dirección de salida debe proyectar al menos 0,55 sobre la normal exterior. Una acera solo se admite si termina a 15 cm o menos de la arista y la proyección es al menos 0,8. Se descartan aceras paralelas, cruces, pasajes cubiertos, puentes y contactos demasiado próximos a una esquina. Se fusionan accesos coincidentes, con un máximo de ocho por templo.
* En `stats.iconic_buildings[].evidence`, la posición corresponde a metros locales este y norte. La confianza geométrica es alta para una separación menor de 20 cm y proyección mayor de 0,8. Es media para los demás candidatos admitidos. No es una probabilidad calibrada. El ancho se estima desde la senda y el espacio disponible. La geometría no distingue la entrada principal de una lateral.
* Se respetan fachadas observadas, calibraciones y orientación explícita. La ruta de templos ajusta umbrales y evita poner ventanas sobre ellos. Si se conserva un generador especializado de silueta o falta espacio vertical, detectar un acceso no implica dibujarlo. `path_linked_portals` cuenta los dibujados. `procedural_temple` identifica una aproximación aunque algún rasgo tenga evidencia. Un frente sin senda válida puede conservar una puerta estimada.
* El detector no usa nombres, ciudades, coordenadas absolutas ni listas de identificadores. El motor puede usar la fracción de ventanas de sus propias muestras de calle si existen. Este ensayo sin fotos no evalúa esa fracción, la altura, las torres ni la similitud completa de una fachada.

## Muestra y límites

[Recortes](samples.json) © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Se seleccionaron áreas urbanas y se conservaron las vías cerradas de culto y caminos peatonales a 10 m o menos del contorno en los extractos de la API 0.6. Se redujeron las etiquetas y se omitieron partes de edificios, relaciones y vecinos. Es una prueba de acceso en condiciones acotadas. No es una muestra mundial representativa.

Las posiciones de los nodos del perímetro con etiqueta de entrada, salvo no, salida, emergencia y servicio, se separaron del conjunto de entrada. El evaluador asigna primero las parejas más cercanas, con distancia máxima de 1 m y sin reutilizar nodos. Las etiquetas no participaron en el cálculo. Como las referencias y los caminos proceden del mismo mapa, pueden compartir vértices y errores. No hay comprobación de campo independiente.

## Resultado y análisis de las veinte omisiones

Se pasó de 10 a **12 de 30** entradas de referencia (40 %) en los mismos 22 edificios de 15 ciudades. El cambio se diseñó después de estudiar las omisiones. Es una regresión sobre la muestra conocida. Hubo 14 predicciones en 9 edificios y 13 se dibujaron. La iglesia ortodoxa 30779529 mantiene la silueta especializada y solo registra la posición. Berlín y Washington siguen sin etiquetas para contrastar sus dos predicciones. No se suman como aciertos. En los cuatro recortes de Santiago faltan tanto predicciones como etiquetas. Godot 4.7.2 cargó los 22 GLB.

| Ciudad | Omitidas antes | Distancia al extremo peatonal más cercano en el recorte, m | Recuperadas ahora sin etiquetas |
|---|---:|---|---:|
| Aarhus | 4 | 14,15 · 24,54 · 13,81 · 11,58 | 0 |
| Dresde | 7 | 21,77 · 34,06 · 21,76 · 6,19 · 17,58 · 29,67 · 14,42 | 0 |
| Lund | 4 | 30,08 · 13,51 · 39,82 · 22,31 | 0 |
| Melbourne | 1 | 0 | 1 |
| Oslo | 1 | 0 | 1 |
| Sídney | 2 | 7,58 · 5,29 | 0 |
| Uppsala | 1 | 31,90 | 0 |

Las aceras 700017172 y 949865941 terminan en el perímetro con proyección normal superior a 0,999. El clasificador de calles las excluía para evitar duplicar pavimento. Ahora se evalúan como indicios de acceso sin cambiar la malla vial. Errores de 0,005 y 0,085 m respecto de las etiquetas cartográficas tras simplificar. Los otros 18 extremos quedan demasiado lejos para proyectarlos con seguridad.

## Nodos explícitos, ensayo independiente del recuento anterior

Con las referencias de nodos de las vías originales y etiquetas de entrada restauradas en [mapped.json](mapped.json), ejecutar `PYTHONPATH=. python examples/temples/access/mapped.py`. Se vincularon **28 de 30** nodos mediante pertenencia única a la vía y proximidad a una única arista. Se excluyeron los dos privados, uno en Lund y otro en Sídney. Esta cifra mide lectura y asociación de datos conocidos. No evalúa la predicción ni significa que los 28 hayan sido renderizados.

La [herramienta de panorámicas y nodos](../views/README.md) permite obtener esas etiquetas desde Overpass sin anotar el edificio. La consulta habitual de Map Generator no incluye todos los nodos de entrada. La opción `--nodes-only` evita solicitar fotos.

## Partes de la Frauenkirche

En [Dresde](https://www.openstreetmap.org/way/23040893) las sendas no llegan a la iglesia. Al activar los nodos directos, el mapa completo sustituye la huella por partes. Se exige una única arista compatible en posición y orientación a nivel de suelo para conservar cada acceso. La [parte 1573181524](https://www.openstreetmap.org/way/1573181524) mide 3,82 m² y se descartaba antes del cálculo de accesos. Ahora se conserva si soporta una entrada explícita. El nodo divide un mismo muro en dos tramos, colineales con desviación inferior a 1 mm. Al asociar el nodo se simplifica hasta 5 mm, sin cambiar la malla. [Recorte reducido de la prueba](parts.json).

```bash
python -m mapgen.temple_views --center 51.0519514 13.741603 /tmp/nodos --nodes-only
PYTHONPATH=. python examples/temples/views/run.py /tmp/prueba /tmp/nodos
```

El recorte completo contiene un error de calidad ajeno a las entradas. En [la pieza 462406697](https://www.openstreetmap.org/way/462406697), la altura mínima de 86 m supera la altura calculada de 85,7 m. Se mantiene el aviso.

La ejecución con nodos produjo siete `node_linked_portals`. Godot 4.7.2 headless importó 64 superficies y 94 781 triángulos en la escena completa. Antes de conservar la pequeña pieza importaba las mismas 64 superficies y 94 527 triángulos, con seis portales.
