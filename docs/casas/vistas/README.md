# De la panorámica al paño de una casa

Esta revisión comprueba si el motor puede atribuir una observación al frente de una vivienda sin una ficha manual. Los nombres de lugares, las coordenadas y las cámaras que siguen solo se usan en los ensayos y sus renders. El cálculo de la fachada prescinde de reglas regionales de ladrillo o balcón. El planificador común de jardines conserva sus alternativas regionales para cierres estimados.

## Nantes · ensayo de desarrollo

[Huella OSM](https://www.openstreetmap.org/way/85946034) · [Panorámica reservada](https://api.panoramax.xyz/api/collections/cc97e65e-46d0-45d8-bbac-67d3b5465551/items/d67f974d-9441-4f2e-840e-69e4111101c7) · [Imagen esférica del proveedor](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/d6/7f/97/4d/9441-4f2e-840e-69e4111101c7/sd.jpg) · [Vista lateral](https://api.panoramax.xyz/api/collections/c06e74a3-ced1-4b4a-927a-fc00eb2b3b4d/items/32fc77eb-77ec-443d-98b7-5138f38f131b) · [Aérea real orientada al norte](https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export?bbox=-175765.23,5978446.54,-175559.09,5978652.68&bboxSR=3857&imageSR=3857&size=400,400&format=jpg&f=image)

Mismo centro óptico aproximado que la panorámica reservada, a 47,223276° N y 1,577588° O, rumbo 294,68°, altura supuesta de 2,2 m, focal 23 mm. En la esfera corresponde al 74 % del ancho, a la derecha del centro. La planta abarca 140 × 140 m. Las seis imágenes de la tabla son renders de Blender. Las referencias reales se consultan en origen.

| Antes · 3312d8c | Después · 7e8b403 |
|---|---|
| ![Calle anterior](nantes-calle-before.jpg) | ![Calle revisada](nantes-calle-after.jpg) |
| ![Aérea anterior](nantes-aerea-before.jpg) | ![Aérea revisada](nantes-aerea-after.jpg) |
| ![Planta anterior](nantes-planta-before.jpg) | ![Planta revisada](nantes-planta-after.jpg) |

De cuatro frentes completos, solo uno tiene consenso. El paño de 9,53 m pertenece a una huella de 90,42 m² con dos plantas en OSM. Se aceptan cuatro de siete vistas geométricamente útiles, con puntuación 0,553. Una franja oscura de 78 cm se descarta al tocar la reserva de la puerta. **La distribución de los vanos sigue estimada.** La vista real muestra un muro bajo, un acceso lateral y un árbol delante de la casa. La reja, el acceso centrado, el porche y la posición del árbol del render difieren. Tampoco se recupera el detalle del cuerpo alto bajo la copa. El cambio visual es limitado.

Se reservó la secuencia más numerosa antes de generar. En nueve vistas utilizables de esa secuencia la mediana de color de muro fue (127,126,114). La métrica compara cada muestra con el tinte del panel leído en el GLB compacto, sin el efecto de luces, atlas o sombras del render. El error absoluto medio por canal en escala 0–255 fue 21,04 en el original, 67,41 con el primer consenso de 6ffa9b2 y 19,74 con la separación posterior de cromaticidad y brillo. El primer consenso favorecía las tomas claras. Se usó este resultado para revisar la exposición, por lo que **Nantes dejó de ser una prueba independiente**. La medida refleja repetibilidad entre tomas y depende del mismo proyector, sin una medición colorimétrica externa.

## Funcionamiento y límites

1. Se reutilizan el buscador de fotos, la caché, el filtro de píxeles, las huellas, la orientación hacia la calle y las puertas del planificador existente. Una miniatura recortada no permite rectificar una esfera. Se solicita la versión SD de Panoramax una vez por cámara próxima o se reutiliza la esfera de Mapillary. Se procesan lotes de seis, con más transferencia de datos que antes.
2. Para cada frente se proyecta una rejilla de 31 × 21 sobre la panorámica 2:1 a partir del rumbo y la posición. Se descartan vistas posteriores, muy oblicuas, a menos de 3 o más de 30 m, con menos de 18 columnas distintas, menos de 80 % de rayos libres de edificios o menos de 44 % de color útil. El filtro no modela los coches o árboles en 3D y asume una cámara nivelada.
3. El grupo debe ser mayoritario y tener al menos dos posiciones a distancia mutua de 2,5 m o más. La diferencia máxima entre pares se limita a 38 niveles por canal. El grupo se busca de forma voraz. La puntuación combina número de tomas, cobertura y dispersión del grupo. Es un indicador heurístico, sin calibración probabilística. Si la luminosidad de las vistas útiles difiere en más de 38 niveles, se conserva el brillo aproximado del muestreo amplio del edificio cuando existe. Puede incluir superficies vecinas. El color explícito de OSM y el material de ladrillo tienen prioridad.
4. Las franjas oscuras persistentes pueden modificar los vanos de planta baja cuando caben entre puertas y garajes. Una sombra puede proceder de una persiana o de vegetación. El JSON distingue en `houses[].facade_match` las candidatas utilizables, las cámaras de apoyo, la puntuación, el color crudo, el brillo aproximado, las franjas detectadas y las aplicadas. Con cobertura insuficiente o desacuerdo se devuelve `estimated_fallback` o `inconsistent_fallback`. Solo el paño frontal de detalle cercano recibe el resultado.

## Controles sin anotaciones individuales

- Tours (47,38, 0,682). Las [casas 69567008](https://www.openstreetmap.org/way/69567008) y [69570538](https://www.openstreetmap.org/way/69570538) comparten las [mismas](https://api.panoramax.xyz/api/collections/08d7f83a-816d-4887-bb21-dfab9446977b/items/b333f91c-2c11-4ed3-98d8-4ca1f8e150ca) [cámaras](https://api.panoramax.xyz/api/collections/08d7f83a-816d-4887-bb21-dfab9446977b/items/594d81a6-c234-448c-a3cb-b27911fb7ff7) y reciben respectivamente (217,203,182) y (232,230,224), con puntuaciones de 0,557 y 0,648. Los otros siete frentes quedan estimados. No hubo vistas de control útiles de las dos aceptadas.
- Rouen (49,445, 1,078). Las 17 casas en hilera carecen de tomas utilizables en las secuencias de entrada. Ninguna se declara reconocida. En el recorte al sur de Nantes (47,220, −1,580) hubo 33 cámaras de entrada y cero frentes elegibles.

### Prueba posterior al ajuste · Nantes este

[Esfera reservada, casa 85948184](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/62/d1/65/a8/942e-4fc0-b8d0-1d4d663221bb/sd.jpg) · [Esfera reservada, casa 85947556](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/d5/32/b4/7c/18b8-468f-9ecf-4d9867c07881/sd.jpg) · [Aérea real](https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export?bbox=-175319.95,5978446.54,-175113.81,5978652.68&bboxSR=3857&imageSR=3857&size=400,400&format=jpg&f=image)

Se seleccionó un recorte sin solapamiento a partir de metadatos de cobertura antes de examinar sus fotos. La colección reservada es la misma que en el primer recorte pero no comparte imágenes. Ninguna se suministró al generador. Cada esfera aporta una muestra de control por frente visible. La cámara de ambos renders de calle coincide en planta con la última casa de la tabla, rumbo 339,4°, altura estimada de 2,2 m.

| Huella | Control útil | Puntuación | Error previo | Error final |
|---|---:|---:|---:|---:|
| [85947123](https://www.openstreetmap.org/way/85947123) | 16 | Sin consenso | — | — |
| [85947556](https://www.openstreetmap.org/way/85947556) | 15 | 0,876 | 133,18 | 130,18 |
| [85948184](https://www.openstreetmap.org/way/85948184) | 16 | 0,929 | 79,07 | 82,07 |

**El error medio por casa aceptada se mantiene en 106,13.** El acuerdo geométrico y cromático entre las vistas de entrada no garantiza precisión bajo otra iluminación. En ambas se recurrió al brillo amplio. En la última casa tres bandas de 0,66, 0,88 y 0,88 m cambian la geometría de planta baja. Las sombras del arbolado dificultan separar ventanas, puerta y garaje. La vista oblicua se corta en el límite de la tesela y las copas tapan parte de la calle. La captura muestra una planta alta bajo la cubierta, remates de piedra y cocheras que el modelo de dos plantas no reproduce bien. Ningún lote de estas tres viviendas tuvo antejardín utilizable.

| Antes · 3312d8c | Después · 7e8b403 |
|---|---|
| ![Calle anterior](east-calle-before.jpg) | ![Vanos estimados](east-calle-after.jpg) |
| ![Aérea anterior](east-aerea-before.jpg) | ![Aérea revisada](east-aerea-after.jpg) |
| ![Planta anterior](east-planta-before.jpg) | ![Planta revisada](east-planta-after.jpg) |

## Coste y reproducción

En el primer recorte de Nantes, 152 847 → 152 681 triángulos, 53 → 55 materiales y 125 → 127 superficies en Godot. Las cuatro teselas suman 152 681 triángulos cercanos y 8 455 lejanos sin la capa de frentes. En el este, 115 504 → 115 530 triángulos y 124 superficies en ambas versiones. Se importaron en Godot 4.7.2 sin interfaz. Las superficies son una aproximación al coste de dibujo. No se midieron llamadas efectivas, FPS ni simulación SMS2/Merval.

Con dependencias instaladas, desde la raíz. Usar un directorio temporal exclusivo por recorte. El ejemplo obtiene las vías de OSM y los nodos de entrada y arbolado, sin resolver relaciones de multipolígonos. Guarda datos locales de prueba y requiere dos colecciones como mínimo. La disponibilidad en línea cambia. La caché del generador solo incluye imágenes de entrada. En modo sin conexión pueden quedar sin datos otras capas opcionales, como la detección de superficies portuarias.

```bash
export PYTHONPATH=.
root=/tmp/ensayo-casas-este
python examples/casas_validacion.py "$root" 47.223 -1.574
mkdir -p "$root/after"
python -m mapgen generate 47.223 -1.574 -r 70 --offline --cache-dir "$root/train" \
  --parked-cars --no-download-textures --no-ml-buildings --no-landmarks \
  --pedestrians --texture-size 256 -o "$root/after/east.glb"
# Repetir generate desde el checkout 3312d8c con salida en before/east.glb.
python examples/casas_contraste.py "$root" "$root/after/east.json" 47.223 -1.574 70
blender -b -t 6 -P examples/casas_barrio_render.py -- "$root"/{before,after}/east.glb
python -m pytest -q tests/test_casas*.py
```

Para el recorte original usar 47.223 -1.578 y el nombre `nantes.glb`. Para comprobar la distancia, repetir la generación con `--tiles 140` y una carpeta de salida. Datos © colaboradores de OpenStreetMap (ODbL), Panoramax (ver autoría y licencia en cada ficha), Mapzen Terrain Tiles y World Imagery de Esri y colaboradores. No se redistribuyen las fotos. Los [tres barrios de la revisión anterior](../barrio/README.md) documentan ese punto de partida, con ejemplos en Chile, Inglaterra y Australia.
