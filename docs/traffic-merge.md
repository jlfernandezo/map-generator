# Separación en confluencias y semáforos

El control anterior es `c63f6ee` y el actualizado es `9d55e19`. En ambos se usa el mismo GLB por lugar, regenerado con la CLI y los modelos de la base de #18. El commit `c31a30c` retiró los cambios visuales de #30. Tanto `mapgen/vehicles.py` como `gpu_instancing.gd` coinciden con `b07a6ceb`. El registro de LOD en `scene.py` también volvió a la base. La colocación sobre el terreno y el filtro de plazas siguen activos. No hay modelos nuevos de buses ni cambios a los juegos.

## Las 17 muestras de Providencia

Dos pares de **tráfico activo**. Ninguna muestra inicial ni contra un vehículo estacionado.

* **7 muestras desde 32,05 s**. Los autos 19 y 20 convergían en los tramos 219 y 12 antes de la zona reservada del nodo 17. Ahora ambas entradas reservan con una distancia calculada a partir del ancho de la salida y el seno del ángulo entre los tramos. Se respeta el orden lateral en la incorporación desde el borde.
* **10 muestras desde 43,00 s**. El camión 65 detenido al inicio del tramo 125 invadía el espacio disponible al sedán 36 en el 124. El seguimiento ahora incluye la parte trasera del siguiente vehículo al frenar por una señal, incluso si hay un segmento corto intermedio. La interpolación casi recta mantiene la distancia longitudinal cuando se unen secciones de longitud desigual.

Las variantes revelaron otro problema en el retorno de vehículos a una rampa. Su inicio se superponía con los carriles de la avenida. Para enlaces sin controles que salen con ángulo agudo de una vía más ancha, se calcula una distancia de reentrada según el ancho y el ángulo. Se limita a la posición de aparición original y se comprueba el espacio delante y detrás. Es una aproximación geométrica. Una vía curva o un punto inicial demasiado próximo pueden invalidarla.

### Godot 4.7.2 con las mismas cámaras y el mismo instante

|Lugar y tiempo|Anterior|Actual|
|---|---|---|
|Confluencia, 32,20 s|![Antes](traffic-scenes/old-merge.jpg)|![Ahora](traffic-scenes/new-merge.jpg)|
|Aproximación completa, 32,20 s|![Antes](traffic-scenes/old-approach.jpg)|![Ahora](traffic-scenes/new-approach.jpg)|
|Cola, 43,30 s|![Antes](traffic-scenes/old-signal.jpg)|![Ahora](traffic-scenes/new-signal.jpg)|

El cambio altera los tiempos de llegada. En el primer acercamiento el auto 20 todavía está en el tramo anterior. En la cola, el camión y el sedán están más atrás. Las imágenes permiten inspeccionar el entorno y el espaciado. Las pruebas aisladas de [road_merge.gd](godot/tests/road_merge.gd) comprueban las reglas a ambos lados de circulación con geometría sintética.

Escena de 411527 triángulos exportados. GL Compatibility sobre llvmpipe, MSAA 4×, 1056 × 594. Llamadas por cuadro, en el orden de las vistas, 909 → 879, 1171 → 1163 y 716 → 795. Primitivas 642500 → 629946, 618242 → 617088 y 501382 → 532228. La visibilidad de la flota varía. Se verificaron tres vínculos por vehículo en todas las importaciones. No se midieron FPS de juego.

## Quince repeticiones por controlador

Cada ejecución dura 60 s, con pasos de 50 ms. Orden de las muestras por columna **original / semilla 17 / semilla 73**. Las semillas multiplican la velocidad inicial por un factor uniforme de 0,70 a 1,00 y conservan las posiciones, rutas iniciales y vehículos detenidos. Las redes y recorridos cambian entre ubicaciones. No son aforos ni 15 redes independientes.

|Lugar|Flota|Muestras de solapamiento|Activos medios|En movimiento >0,1 m/s|CPU mediana µs|CPU p95 µs|
|---|---:|---|---:|---:|---:|---:|
|Providencia|73|17/102/82 → 0/0/0|65.58 → 65.49|27.87 → 26.54|1489 → 1534|1772 → 1742|
|Los Ángeles|40|0/0/0 → 0/0/0|37.39 → 37.39|16.68 → 16.68|805 → 819|900 → 919|
|Londres|44|0/0/0 → 0/0/0|35.96 → 35.96|27.62 → 27.62|746 → 739|1036 → 1161|
|Melbourne|30|0/0/0 → 0/0/0|29.18 → 29.21|15.46 → 15.37|602 → 624|756 → 743|
|Barcelona|22|53/53/0 → 0/0/0|21.84 → 21.70|11.59 → 11.62|438 → 445|691 → 509|

Se promedian los conteos de vehículos de las tres ejecuciones y se informa la mediana de los tres valores de cada estadístico de CPU. Se cronometra el controlador por paso, sin importar ni renderizar. El entorno compartido introduce variación. En Providencia el promedio de activos baja un 0,14 %, el de vehículos en movimiento baja un 4,8 % y el coste mediano sube un 3 %. El cambio de reentrada también acorta algunos recorridos repetidos.

Se cuentan pares de huellas orientadas por paso con el [método anterior](traffic-scenes.md#medición-de-60-s-por-escena). **307 → 0 muestras** en estos ensayos. El resultado no garantiza ausencia de contacto entre pasos, con elementos del entorno o en otras redes. No se simula física de choques.

## Repetición

Seguir la [preparación de la CLI y la caché](traffic-scenes.md#reproducción) con radio 150 m. Se añadieron estos dos extractos de © [OpenStreetMap y colaboradores, ODbL](https://www.openstreetmap.org/copyright).

|Lugar|bbox|País y centro|SHA256 XML|
|---|---|---|---|
|[Melbourne](https://www.openstreetmap.org/#map=18/-37.815/144.9625), izquierda|144.959,-37.818,144.966,-37.812|AU -37.815 144.9625|c1a920d83cd3431f88de3ec033c62d1e289d7aaf15d0e1568da911d7bda9b649|
|[Barcelona](https://www.openstreetmap.org/#map=18/41.39/2.1635), derecha|2.160,41.387,2.167,41.393|ES 41.39 2.1635|5709baed6224f0a178b65d17e36aa8e4963e99f7bc61a4d30e235adf8ce90120|

Usar el mismo archivo de captura actualizado y el mismo GLB en ambos árboles. Para las fotos usar [merge.json](../tests/world/traffic_shots/merge.json) en el comando de captura anterior. Para evaluar cada mapa, definir `map` como ruta absoluta del GLB sin extensión. Usar `--fail-on-overlap` para comprobar el resultado actual. El control anterior retorna 1 cuando reproduce un solapamiento.

```bash
export PYTHONPATH="$PWD"
for seed in 0 17 73; do
  godot --headless --path docs/godot --script tests/traffic_capture.gd -- \
    "$map" trace "$map-$seed.csv" "$seed"
  python tests/world/traffic_clearance.py "$map.json" "$map-$seed.csv" --fail-on-overlap
done
godot --headless --path docs/godot --script tests/road_merge.gd
```
