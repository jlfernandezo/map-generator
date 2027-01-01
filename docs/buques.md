# Buques civiles y flotación en Godot 4.5.1

Usa `mapgen generate` con agua nivelada y `--visual high` o `--visual ultra`. Activa el complemento Mapgen y vuelve a importar los GLB previos. En la carga en ejecución registra `gpu_instancing.gd` antes de leer el archivo, como en [la prueba de captura](godot/tests/vessel_capture.gd). El complemento agrega `VesselMotion` a los mapas con buques. Las escenas sin proveedor de olas conservan la altura y pendiente locales. Con `--flat` o `--no-level-water` el generador original omite el cálculo de cuerpos de agua y los barcos.

## Qué representan los modelos

El generador conserva dimensiones, orientación y colores de las detecciones por imagen cuando están disponibles. La clasificación visual es aproximada. En amarres cartografiados usa primero las etiquetas explícitas de servicio, carga y [categoría portuaria](https://wiki.openstreetmap.org/wiki/Key:seamark:harbour:category). Puede heredar un uso inequívoco de la dársena que contiene el amarre. Respeta las restricciones conocidas de manga, eslora y calado, y reserva un 10 % bajo la quilla si hay profundidad indicada. Comprueba el rectángulo completo contra costa, muelles, otros cascos y límite del mapa. En un canal estrecho conserva la barcaza y reconoce amarres de casas flotantes. Sin datos de puerto, amarre o detección no genera tráfico aleatorio.

Los modelos son interpretaciones procedimentales propias. Los tamaños nominales proceden del [catálogo Damen](https://medialibrary.damen.com/m/716b9459b2fa3e81/original/Portfolio-booklet.pdf), la ficha [Gran Turismo 41](https://www.beneteau.com/en-us/gran-turismo-2018-2024/gran-turismo-41) y un [granelero Handysize de Namura](https://vesselforsale.net/vessel/499145-34-382-dwt-bulk-carrier-2016-japan). Solo se usan proporciones y medidas, sin redistribuir planos o fotografías de los fabricantes. Francobordos, detalles y calados sin especificación son estimaciones visuales. No hay inventario AIS, batimetría continua ni identificación de una embarcación individual. Las ubicaciones de ejemplo solo intervienen en las pruebas.

| Tipo y referencia | Eslora × manga en m | Triángulos ultra / lejanos |
|---|---:|---:|
| Granelero Handysize | 180 × 30 | 6000 / 534 |
| Portacontenedores CFe 900 | 150,17 × 21,80 | 6826 / 384 |
| Ferri 2306 | 23,2 × 5,6 | 1626 / 248 |
| Pesquero STr 2607 | 26,45 × 7 | 1618 / 304 |
| Cisterna Ta 8000 | 140,85 × 16,7 | 5336 / 774 |
| Remolcador ASD 2813 | 27,59 × 12,93 | 1810 / 288 |
| Yate Gran Turismo 41 | 12,67 × 3,87 | 1314 / 194 |

Muestras de tono 0 en el orden de la tabla, por filas. Se ajustó la cámara al tamaño de cada modelo.

![Siete modelos en Godot](buques/flota.jpg)

El presupuesto probado de las referencias es inferior a 7500 triángulos cerca y 850 lejos. Las detecciones de otra escala y carga pueden variar. El cambio de nivel ocurre a seis esloras, con mínimo de 65 m. El descarte ocurre a veinte esloras, con mínimo de 700 m. En juego los modelos repetidos comparten MultiMesh en celdas de 80 m. Una superficie por amarre de catálogo, hasta dos por detección con contenedores. Ambos niveles usan el mismo movimiento. El muelle, la carga terrestre y las cajas de colisión opcionales quedan estáticos. Otros lectores GLB deben ocultar los nodos con `mapgen_range_begin` si no aplican distancias de dibujo.

## Contrato de agua

Un único nodo en el grupo `mapgen_water` ofrece este método en GDScript.

```gdscript
func sample_water(world_xz: Vector2, physical_y: float, profile: String, shore_m: float) -> Vector4:
    return Vector4(0, 1, 0, physical_y)
```

La respuesta combina normal mundial unitaria XYZ y altura física absoluta en W, en metros. El proveedor comparte su reloj pausable y fase con la superficie, y aplica la atenuación según el perfil (por ejemplo `WaterPort`) y la distancia del centro del casco a la orilla. Se le consulta en coordenadas mundiales estables entre tramos. La cota física excluye el desplazamiento de dibujo de 0,12 m. El pivote ya lo incorpora una vez. Las cinco sondas parten de la pose de reposo, en el centro y a ±35 % de eslora y manga. El suavizado exponencial depende de la eslora. El ángulo se limita según el calado y la separación reservada.

La prueba usa una onda vertical analítica. Cuando haya desplazamiento horizontal, el proveedor debe resolver la altura en la posición mundial solicitada. No se implementa aquí Gerstner ni se modifica el shader. La prueba comprueba pausa, dos orígenes, muelle fijo, pendiente de río, reposo, 8 y 180 m. Con los GLB de abajo, 60 actualizaciones por mapa dieron medias de 0,36 ms para 50 cascos y 4,61 ms para 400 en modo headless. Incluyen cinco consultas por casco y escritura de poses. El coste dependerá del proveedor.

## Comparación con c0a1646

Godot 4.5.1 Forward+, Vulkan llvmpipe, 1024 × 576, MSAA 2×. Misma cámara por lugar. Las primitivas y llamadas son del fotograma completo, incluidos pases de sombras. El recuento exportado suma ambos niveles. La medida por software no predice FPS en una GPU dedicada.

| Lugar | Cascos | GLB MB | Triángulos exportados | Primitivas del fotograma | Llamadas |
|---|---:|---:|---:|---:|---:|
| Port Hercule, Mónaco | 54 → 50 | 5,42 → 3,49 | 111354 → 119222 | 391426 → 371714 | 78 → 60 |
| Msida, Malta | 400 → 400 | 25,63 → 3,92 | 396951 → 498795 | 881403 → 499393 | 244 → 110 |

La mezcla de tamaños y las holguras alteran la ocupación. Malta llega al tope de 400. Arriba se muestra la base y abajo la rama en cada imagen.

![Port Hercule](buques/monaco.jpg)
![Msida](buques/malta.jpg)

Datos © [colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright), extractos de Geofabrik de [Mónaco](https://download.geofabrik.de/europe/monaco.html) y [Malta](https://download.geofabrik.de/europe/malta.html). Se usaron vías de costa, muelles, agua y amarres, sin relaciones, edificios, elevación ni ortofoto. El relieve quedó plano por falta de DEM. Las capturas contrastan marinas. El ensayo de carga en `tests/test_vessels.py` inyecta detecciones para comprobar la exportación de un mercante y el descarte de solapes y tierra.

### Reproducción

Descarga ambos PBF de Geofabrik. Instala `osmium` para preparar las cachés de prueba en directorios nuevos. La extracción se verificó contra las cuatro entradas de caché de las capturas. Los datos actuales de OSM pueden cambiar.

```sh
export PYTHONPATH=.
python examples/vessel_cache.py monaco-latest.osm.pbf /tmp/mc 43.734 7.4234
python examples/vessel_cache.py malta-latest.osm.pbf /tmp/mt 35.89643 14.4986
for place in monaco malta; do
    if [ "$place" = monaco ]; then set -- 43.734 7.4234 --cache-dir /tmp/mc
    else set -- 35.89643 14.4986 --cache-dir /tmp/mt
    fi
    python -m mapgen generate "$@" --radius 185 --offline --resolution 1 --visual ultra --no-download-textures --texture-size 128 --no-buildings --no-roads --no-trees -o "/tmp/$place.glb"
done
python examples/vessels.py /tmp/samples
godot --path docs/godot --headless -s res://tests/vessel_motion.gd -- /tmp/monaco.glb /tmp/malta.glb
godot --path docs/godot --rendering-method forward_plus --resolution 1024x576 -s res://tests/vessel_capture.gd -- /tmp/monaco.glb /tmp/malta.glb /tmp/samples/*.glb
```

Para la base, ejecuta el mismo bucle de generación desde el checkout de c0a1646 y usa el script de captura de esta rama. Las imágenes quedan junto a los GLB.

### Integración opcional con Gerstner

Probada en otro árbol de trabajo con [#45, revisión 1accaee](https://github.com/jlfernandezo/map-generator/blob/1accaee75a8b25496c2ad3f5d1891d6046b741e6/docs/gerstner.md). La rama de buques no contiene el shader ni el código de ese PR. Si están presentes `water_waves.gd`, `water_clock.gd` y las UV2 del agua, `VesselWater` indexa los triángulos por baldosa. En cada consulta toma el material de superficie, los tres vértices mundiales, sus máscaras UV2, la cámara y `Clock.seconds`. Usa `Waves.sample_triangle` para obtener la altura física y normal de la faceta desplazada bajo XZ fijo. Prueba primero la última cara y después las contiguas en un margen de 1 m. Al descargar el tramo se retira su índice. Un proveedor explícito del grupo `mapgen_water` tiene prioridad.

Con la misma caché y ambos cambios juntos, Godot 4.5.1 Forward+ encontró 250 de 250 sondas en Mónaco y 2000 de 2000 en Malta. La actualización media de poses en 48 iteraciones con caché caliente y reloj fijo costó 1,75 y 9,88 ms respectivamente en esta máquina. El coste en la marina más densa es importante. La prueba excluye renderizado y construcción del índice. Se actualiza cada cuadro hasta 45 m del casco, cada cuatro cuadros hasta 120 m y cada ocho más lejos, con espera limitada por un umbral de 0,14 s. El coste real cambia con el dispositivo, la cámara y los cambios de faceta.

En el control junto a un muelle fijo se verificaron las diez sondas, la pausa, la separación de la cota física y la visual y el contacto con el agua en el centro de ambos cascos. Las excursiones observadas en doce cuadros fueron 4,8 cm para la lancha de 7,5 m y 10,6 cm para el portacontenedores de 150,17 m. La lancha está más cerca del borde atenuado. Los valores dependen de la fase y el tiempo de cuadro.

![Control junto al muelle con Gerstner](buques/muelle.jpg)
![Msida con el adaptador Gerstner](buques/malta-olas.jpg)

Para repetir, combina los dos cambios en un árbol temporal, vuelve a generar ambos mapas con el bucle anterior y ejecuta lo siguiente.

```sh
PYTHONPATH=. python examples/vessel_quay.py /tmp/quay.glb
godot --path docs/godot --rendering-method forward_plus --resolution 960x540 -s res://tests/vessel_gerstner.gd -- /tmp/quay.glb /tmp/monaco.glb /tmp/malta.glb
```
