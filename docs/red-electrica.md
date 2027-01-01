# Red eléctrica vista desde el corredor

**[Comparación actual en cuatro barrios y control sin anotaciones](red-electrica/calles/README.md)**

## Histórico de la comparación sintética en Godot (4c45e11)

Misma escena de 160 × 160 m, terreno plano, vía férrea, avenida de cuatro carriles, tres viviendas, una subestación, distribución y transmisión. La geometría procede del caso de prueba `CrossingFetcher`. Las coordenadas centrales solo fijan la proyección. No representa un barrio real.

| Medida | main 81d768d | Rama |
| --- | ---: | ---: |
| Torres / postes | 8 / 0 | 4 / 4 |
| Vanos / subestaciones | 6 / 1 | 6 / 1 |
| Transformadores de poste / acometidas | 0 / 0 | 1 / 2 |
| Triángulos del GLB completo | 35 889 | 28 301 |
| Primitivas del fotograma en Godot | 32 837 | 25 761 |
| Llamadas de dibujo del fotograma | 33 | 33 |

Antes, una línea menor de 400 V se interpretaba como si fuesen 400 kV. En la segunda imagen se mantienen las torres del fondo y aparecen la cruceta, los aisladores y el transformador del primer plano. La tercera casa queda al otro lado de la avenida y no recibe un cable inventado. La reducción del 21,1 % de triángulos corresponde a este caso concreto.

### Antes

![Torres de transmisión en primer plano por error de unidades](red-electrica/base.png)

### Después

![Poste con transformador delante de la casa, subestación y torres al fondo](red-electrica/power.png)

Godot 4.7.2, Compatibility, Mesa llvmpipe, 1280 × 720, MSAA 2×. Se cargó cada GLB con GLTFDocument, con cámara y luz idénticas. Los recuentos son de la escena completa y un único encuadre. No se midieron FPS en GPU física. Al exportar con baldosas de 80 m, el LOD eléctrico de esta escena aporta 168 triángulos en total, repartidos en dos baldosas, sin duplicarse en la vista próxima.

## Muestras cartográficas reales

Se usaron recortes del [mapa público de OpenStreetMap](https://www.openstreetmap.org/copyright) de aproximadamente 1 km de lado, datos © colaboradores de OpenStreetMap, ODbL. Se resolvieron los nodos de cada vía en el JSON de la API para formar la geometría que espera `fetch_power`. Se proyectaron los datos y se ejecutaron `power_layout`, `support_spec`, `add_support` y `add_span` a cota cero. Solo se publican resultados agregados. Los vanos pueden incluir un extremo fuera del recorte. La cuenta de triángulos incluye los vanos sin recortar y excluye edificios e instalaciones.

| Muestra | Apoyos / vanos, ambas versiones | Modelos obtenidos | Triángulos antes → después |
| --- | ---: | --- | ---: |
| Chile, región de Valparaíso | 10 / 12 | 5 barrel y 5 delta | 14 092 → 14 092 |
| Estados Unidos, California | 24 / 26 | 24 monopostes | 18 816 → 18 672 |
| Alemania, Baden-Württemberg | 7 / 7 | 4 barrel, 2 Donau y 1 delta | 11 500 → 11 500 |

Estas comprobaciones cubren la lectura de trazados y la construcción de mallas. Las capturas de arriba son sintéticas. No hubo cotejo fotográfico de cada apoyo ni recorrido de esos tres lugares en un simulador. Referencias visuales y de etiquetas de la wiki OSM para [postes](https://wiki.openstreetmap.org/wiki/Tag:power=pole), [torres](https://wiki.openstreetmap.org/wiki/Tag:power=tower), [líneas menores](https://wiki.openstreetmap.org/wiki/Tag:power=minor_line) y [subestaciones](https://wiki.openstreetmap.org/wiki/Tag:power=substation).

## Integración y límites

- Se mantienen la consulta OSM y las reglas de países de la base. La geometría de subestaciones procede del perímetro cartografiado. Se omiten recintos indicados como interiores o enterrados. Se conservan los generadores eólicos existentes. No se deducen enlaces desde una central a viviendas.
- Los postes de calle, enlaces entre postes sueltos, acometidas y transformadores sin etiqueta son ambientación. El JSON informa de `street_poles`, `power_inferred_spans`, `power_service_drops` y `power_inferred_transformers` cuando corresponden. Los apoyos deducidos de vértices sin etiquetas en un trazado OSM siguen incluidos en `power_supports`. Los materiales y familias por país son supuestos cuando faltan etiquetas.
- En `scene.py` se reutilizan las calzadas, huellas, ejes ferroviarios y alturas de riel del generador. Se prioriza la acometida corta y se descartan cruces inferidos. Se reserva visualmente el ancho de vía del generador más el haz, y 8 m sobre el perfil de riel para el cable. Es un parámetro gráfico del simulador. Ante un vano que no cabe se omite y se cuenta en `power_omitted_spans`. Los apoyos que invaden directamente la franja se filtran antes de esa cuenta. No se garantiza el despeje frente a todos los objetos de terceros ni una reproducción física de la catenaria.
- En `streetlife.py` la cruceta compartida es la del primer trazado. Un haz coincidente entre los mismos apoyos se representa una sola vez. En `corridor.py` se conservan enteros los vanos asignados por punto medio. En bordes sin datos vecinos pueden faltar vanos largos. En `tiles.py`, `PowerDistant` solo se escribe en el GLB lejano con contornos de transmisión y un conductor simplificado. El GLB único mantiene la vista completa. Para otras integraciones basta consumir los GLB e índices habituales.
- En una fila sintética de 500 postes sueltos separados 34 m, `power_layout` mantuvo 499 vanos. La mediana de tres ejecuciones locales pasó de 2395 a 58,5 ms al buscar vecinos por celdas. Es una medición aislada del trazado, no del tiempo total de generación.

## Reproducción

Desde la raíz con las dependencias de desarrollo instaladas se puede ejecutar lo siguiente.

```sh
python -m pytest -q tests/test_power_corridor.py tests/test_power.py tests/test_cableado.py tests/test_corredor.py
```

Para las imágenes, usar un proyecto temporal de Godot con la configuración anterior. En cada checkout, con el mismo archivo de pruebas de esta rama, invocar el CLI desde Python como sigue. Usar el nombre base.glb para el checkout de referencia y power.glb para la rama. Copiar [comparar.gd](red-electrica/comparar.gd) junto a ambos archivos y ejecutar `godot --path . --script comparar.gd` desde el proyecto temporal con pantalla disponible.

```python
from pathlib import Path
from tests.test_power_corridor import CrossingFetcher, export_crossing, scene

scene.Fetcher = CrossingFetcher
assert export_crossing(Path("power.glb")) == 0
```
