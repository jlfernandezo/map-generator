# Verificación de cubiertas y continuidad de hileras

**Antes arriba y revisión abajo.** A la izquierda, cámara fija a 3 m del datum local. En el centro,
vista norte arriba. A la derecha, ortofoto de la campaña 2025 de Beeldmateriaal.nl vía PDOK,
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), redimensionada. No se conoce el día de
captura. © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL.
Perales según RVO BRP vía PDOK, PDM-1.0. Las dos versiones usan el mismo terreno de #52
(`d4d5f42`) en copias temporales con la capa de #56 de `248627a` y la revisada.

![Cubiertas de distinta luminosidad](gl.jpg)

En 52.02778, 4.49983 no hay un intercambio espacial. Se aplicaba película clara sin evidencia
al oeste y vidrio azulado al este. Se conservan las huellas y su orientación. Este y norte se
miden en metros desde el centro. El rumbo es axial respecto al norte, módulo 180°.

| Huella OSM | Este, norte | Rumbo | Material | Foto RGB | Antes RGB | Después RGB |
|---|---|---|---|---|---|---|
| [253304233](https://osm.org/way/253304233) | −48,79 / +66,17 | 179,45° estimado | desconocido | 102 124 114 | 196 200 192 | 92 110 101 |
| [253305107](https://osm.org/way/253305107) | +52,68 / +58,28 | 179,49° por patrón | vidrio | 239 244 245 | 115 143 146 | 184 190 192 |

El material prioriza `roof:material` y luego las etiquetas generales. La mediana interior
modula el color de vértice de la cubierta. No cambia la transparencia, rugosidad o paredes.
Se exige un interior de 30 m², cobertura del 90 %, 64 muestras y rango intercuartílico por canal
de hasta 42. Sin señal suficiente se conserva el tono por defecto, como en 253304156.
La imagen no permite distinguir pantalla, blanqueo, cultivo interior o reflejo. El año de la
campaña se registra por separado de la fecha simulada y la de las etiquetas del edificio.

## Control ciego nuevo

![Otra explotación de vidrio](gx.jpg)

Se seleccionó [253305187](https://osm.org/way/253305187) por las etiquetas de vidrio,
a aproximadamente un kilómetro al sur, antes de abrir la imagen. La regla de tono quedó fijada
antes de la descarga (objeto local de agricultura `2eb8f305122303450340c7f1a6c5160dec91548a`).
La cámara baja parte dentro de la explotación. Es una prueba en la misma fuente y región.
[Medición](measure_tone.py) de las [medianas](tone.json) sobre máscaras OSM erosionadas
6 m para reducir el paralaje. Error medio absoluto por canal con igual peso por huella
con más de 50 m² interiores, en niveles sRGB sobre 255. En gl bajó de 63,5 a 37,5
(cuatro huellas) y en gx de 51,2 a 37,5 (dos). En 253305655 empeoró, de 2,7 a 28,7.
La iluminación fija y el terreno visto a través del vidrio limitan el ajuste. Es una prueba
de transferencia de tono desde los mismos píxeles empleados para generar, sin calibración radiométrica.
La [auditoría del GLB](audit.json) registra 24.883,102 y 26.622,398 m² de cubierta
respectivamente, con menos de 0,001 m² proyectado fuera de las huellas en cada escena.

## Peral y arbolado

![Peral de tres parcelas y restos OSM](or.jpg)

En vez de cortar la tercera parcela a las 1.031 copas restantes, se conservan 233 copas y
se proyectan 434 tramos de hilera (2.218,4 m). Se prolongan las filas cercanas completas si
caben, evitando una transición circular frente a la cámara. El total es de 3.202 copas individuales.
El suelo cubre los mismos 40.000 m². Los dos fragmentos estrechos siguen sin copas.
El límite de segmentos sigue siendo finito, y el modelo de fila simplifica el volumen del follaje.

Prueba de integración temporal con #55 `3b9ba33`. La CLI sin inventario produjo cero árboles
globales en el peral. Un CSV de control sintético con cabecera `id,lat,lon,source,license` y fila
`1,51.78331,4.35079,QA,CC0-1.0` pasado con `--tree-inventory` produjo un solo tronco en el origen,
una reserva y 1.911 copas en la parcela central frente a 1.912. Los tramos permanecen iguales.
La reserva evita duplicar el tronco. No se comprueba el solape entre ramas de árboles vecinos.

## Coste y reproducción

Godot 4.5.1 Forward+, Vulkan llvmpipe, 960 × 540. Un pase por versión, CPU de generación
incluido el sistema, RSS pico en KiB, llamadas por fotograma de cabina y cenital. Hubo pruebas
concurrentes, por lo que las pequeñas variaciones de tiempo no son concluyentes.

| Caso | Triángulos | Llamadas | CPU s | RSS KiB | GLB MB |
|---|---|---|---|---|---|
| gl | 30.115 → 30.115 | 191/213 → 191/213 | 20,22 → 21,18 | 226.056 → 227.512 | 6,77 → 6,77 |
| gx | 18.482 → 18.482 | 153/176 → 153/176 | 18,37 → 19,39 | 221.344 → 224.928 | 4,60 → 4,60 |
| or | 96.364 → 90.712 | 30/31 → 33/35 | 2,76 → 3,05 | 110.948 → 112.972 | 4,04 → 3,73 |

[Costes](cost.json) · [Centros, fuentes y URLs](cases.json) · [Instrucciones y fuentes](../README.md).
Utilizar el mismo flujo con `python "$QA/prepare.py" gl --verification` y repetir con gx y or.
Para gx extraer de Zuid-Holland la caja `4.49,52.01,4.51,52.023`. Usar sufijos rev y final
con bench.py, radio 100, render.gd actualizado y después ejecutar measure_tone.py en el mismo
directorio. La cartografía y los servicios en línea pueden cambiar.
