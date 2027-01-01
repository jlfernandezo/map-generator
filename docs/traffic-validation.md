# Tráfico en Godot 4.7.2
[Validación vigente con cinco ubicaciones y tres condiciones iniciales](traffic-merge.md).
[Segunda revisión con accesos y escenas georreferenciadas](traffic-scenes.md). Las cifras siguientes corresponden a la primera revisión.

Comparamos la base `b07a6ceb` con `e3c1f4c`. Todas las velocidades, colas y
maniobras son simuladas. Los gráficos vienen de trazas de Godot sin pantalla.
[Contrato de integración](road-flow.md#driving-behavior-and-integration).

## Dos controles sintéticos

En dos rectas de 100 m, un auto parte a 36 km/h en el metro 20. Al cambiar
el límite a 18 km/h en el metro 100, excede el límite durante 1,70 s en la
base y 0 s después, con tolerancia de 0,01 m/s. La curva usa la posición del
centro. El auto anticipa el límite antes de la transición entre tramos.

![Velocidad según distancia](traffic-limite.svg)

Un bus de 12 m parte en reposo en el metro 20. Con el mismo control opcional
en el metro 90, la base pasa de largo. Ahora el centro queda en el metro 84.
La traza completa de 22 s registra 8,10 s por debajo de 0,1 m/s junto a la
parada y posterior salida. El gráfico corta en 19 s para mostrar la aproximación.

![Posición del bus](traffic-parada.svg)

## West Oakland, California

Geometría de [OpenStreetMap](https://www.openstreetmap.org/copyright)
© OpenStreetMap contributors, ODbL, a través del [extracto de pruebas de OSMnx](https://github.com/gboeing/osmnx/blob/6a020608f2b0a98bf18e7a9b6511e7b7af133366/tests/input_data/West-Oakland.osm.bz2).
El grafo de 61 aristas conserva los cruces del extracto. Usamos terreno plano,
circulación derecha, reglas US, densidad multiplicada por cuatro y 71 vehículos
generados por Mapgen. Sin reconstrucción de semáforos físicos en esta prueba.
El escenario prueba la carga por JSON, la vinculación MultiMesh con geometría
sustituta y `mapgen_traffic.gd._process`. Los tiempos cubren simulación y escritura
de instancias, excluyen preparación y métricas. Tres repeticiones alternadas,
60 s por ejecución, pasos de 50 ms, mediana de cada estadístico.

| Indicador | Base | Cambio |
|---|---:|---:|
| CPU por paso, mediana | 328 µs | 371 µs |
| CPU por paso, p95 | 372 µs | 421 µs |
| Transferencias a otro carril de salida entre tramos | 198 | 189 |
| Vehículos por debajo de 0,1 m/s, media | 23,01 | 22,92 |
| Máximo simultáneo por debajo de 0,1 m/s | 39 | 40 |
| Muestras sobre el límite por más de 0,01 m/s | 0 | 0 |
| Solapamientos longitudinales mayores de 1 cm en un carril | 0 | 0 |
| Grupos MultiMesh / triángulos de cajas asignados | 29 / 852 | 29 / 852 |

![Cola durante un minuto](traffic-cola.svg)

El coste mediano aumenta un 13 % y las transferencias bajan un 4,5 %.
No se demuestra una reducción de congestión. El contador de solapamiento
excluye contactos laterales, cruces entre carriles y vehículos reciclados
fuera del mapa. No se añadieron mallas ni superficies. Son 71 cajas de
12 triángulos, con 29 grupos de una superficie. El número real de llamadas
de dibujo y FPS depende de visibilidad, materiales, sombras y LOD y queda
sin medir. No se ejecutaron los juegos ni el importador de GLB en el editor.

## Reproducción

Con Mapgen instalado y Godot 4 en PATH, ejecutar desde la raíz de la rama.
Para la base, copiar los mismos dos guiones de medición a una copia limpia
de `docs/godot` de la base y usar su ruta en `--path` con el mismo JSON.
El archivo de entrada se verifica con el identificador de objeto de Git.

```sh
gh api repos/gboeing/osmnx/git/blobs/8cf84a8abccdf84f110ecf315654c68c77f9b496 --jq .content | base64 -d > /tmp/oak.bz2
git hash-object /tmp/oak.bz2
python tests/world/traffic_replay.py /tmp/oak.bz2 US right /tmp/oak.json
godot --headless --path docs/godot --script tests/road_replay.gd -- /tmp/oak.json /tmp/queue.csv
godot --headless --path docs/godot --script tests/road_trace.gd -- /tmp/trace.csv
for t in road_flow road_turns road_behavior; do
  godot --headless --path docs/godot --script tests/$t.gd
done
MAPGEN_GODOT="$(command -v godot)" python -m pytest -q tests/test_datos.py tests/test_transito.py tests/test_transito_sin_choques.py
```

Los ensayos sintéticos en ambos lados cubren carril ocupado, cambio gradual,
seguimiento del líder original, prioridad en una T, paso peatonal ocupado,
velocidad por dirección, bus en vía exclusiva y regreso a vía común.
Las pruebas heredadas cubren rojo, ámbar, cola, STOP, giros y enlace corto.
