# Evaluación automática de accesos

Esta prueba evalúa un rasgo localizable sin anotar cada inmueble. Es independiente del [ensayo asistido con tres fotografías](../grounds/README.md), donde una persona marcó los elementos de las fachadas.

Desde la raíz, con las dependencias del generador, ejecutar

```sh
PYTHONPATH=. python examples/temples/access/evaluate.py /tmp/access-eval
```

El ensayo ejecuta `mapgen generate` con cada recorte en una caché local, sin reglas adicionales, fotos, relieve ni descarga de texturas. Guarda 22 GLB y sus informes. Al terminar lee [las etiquetas reservadas](checks.json) y actualiza [las predicciones](predictions.json). Para uso normal basta generar un área con detalles de fachada activos. El detector opera sobre las geometrías de la escena y no consulta estos archivos.

## Qué se infiere

* El índice espacial se comparte con el cálculo de espacio libre. Se consideran extremos de caminos peatonales y escaleras a un máximo de 80 cm de un segmento exterior de al menos 3 m. La dirección de salida debe proyectar al menos 0,55 sobre la normal exterior. Se descartan aceras paralelas, cruces, pasajes cubiertos, puentes y contactos demasiado próximos a una esquina. Se fusionan accesos coincidentes, con un máximo de ocho por templo.
* En `stats.iconic_buildings[].evidence`, la posición corresponde a metros locales este y norte. La confianza geométrica es alta para una separación menor de 20 cm y proyección mayor de 0,8. Es media para los demás candidatos admitidos. No es una probabilidad calibrada. El ancho se estima desde la senda y el espacio disponible. La geometría no distingue la entrada principal de una lateral.
* Se respetan fachadas observadas, calibraciones y orientación explícita. La ruta de templos ajusta umbrales y evita poner ventanas sobre ellos. Si se conserva un generador especializado de silueta o falta espacio vertical, detectar un acceso no implica dibujarlo. `path_linked_portals` cuenta los dibujados. `procedural_temple` identifica una aproximación aunque algún rasgo tenga evidencia. Un frente sin senda válida puede conservar una puerta estimada.
* El detector no usa nombres, ciudades, coordenadas absolutas ni listas de identificadores. El motor puede usar la fracción de ventanas de sus propias muestras de calle si existen. Este ensayo sin fotos no evalúa esa fracción, la altura, las torres ni la similitud completa de una fachada.

## Muestra y límites

[Recortes](samples.json) © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Se seleccionaron áreas urbanas y se conservaron las vías cerradas de culto y caminos peatonales a 10 m o menos del contorno en los extractos de la API 0.6. Se redujeron las etiquetas y se omitieron partes de edificios, relaciones y vecinos. Es una prueba de acceso en condiciones acotadas. No es una muestra mundial representativa.

Las posiciones de los nodos del perímetro con etiqueta de entrada, salvo no, salida, emergencia y servicio, se separaron del conjunto de entrada. El evaluador asigna primero las parejas más cercanas, con distancia máxima de 1 m y sin reutilizar nodos. Las etiquetas no participaron en el cálculo. Como las referencias y los caminos proceden del mismo mapa, pueden compartir vértices y errores. No hay comprobación de campo independiente.

## Resultado

En 22 edificios de 15 ciudades hubo predicciones en 8 y abstención en 14. Se localizaron 12 entradas y se dibujaron 11. La iglesia ortodoxa 30779529 conserva la geometría especializada y solo registra el acceso. Godot 4.7.2 cargó los 22 GLB con GLTFDocument.

De las 30 entradas de referencia distribuidas en 10 edificios se recuperaron 10 (33 %). Dos predicciones adicionales en Berlín y Washington carecen de etiquetas de contraste. No se cuentan como aciertos. En Sídney se recuperaron 4 de 6, en Dresde 0 de 7. Los cuatro recortes de Santiago no dieron predicciones ni etiquetas de contraste. Esta cobertura parcial impide extrapolar fidelidad a un edificio cualquiera.
