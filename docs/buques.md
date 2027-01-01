# Buques civiles y flotación en Godot 4.5.1

[Importar posiciones civiles observadas y comparar Helsinki](ais.md)

Usa `mapgen generate` con agua nivelada y `--visual high` o `--visual ultra`. Activa el complemento Mapgen y vuelve a importar los GLB previos. En la carga en ejecución registra `gpu_instancing.gd` antes de leer el archivo, como en [la prueba de captura](godot/tests/vessel_capture.gd). El complemento agrega `VesselMotion` a los mapas con buques. Las escenas sin proveedor de olas conservan la altura y pendiente locales. Con `--flat` o `--no-level-water` el generador original omite el cálculo de cuerpos de agua y los barcos.

## Qué representan los modelos

El generador conserva dimensiones, orientación y colores de las detecciones por imagen cuando están disponibles. La clasificación visual es aproximada. En amarres cartografiados usa primero las etiquetas explícitas de servicio, carga y [categoría portuaria](https://wiki.openstreetmap.org/wiki/Key:seamark:harbour:category). Puede heredar un uso inequívoco de la dársena que contiene el amarre. Respeta las restricciones conocidas de manga, eslora y calado, y reserva un 10 % bajo la quilla si hay profundidad indicada. Comprueba el rectángulo completo contra costa, muelles, otros cascos y límite del mapa. En un canal estrecho conserva la barcaza y reconoce amarres de casas flotantes. Sin datos de puerto, amarre o detección no genera tráfico aleatorio.

Los modelos son interpretaciones procedimentales propias. Los tamaños nominales proceden del [catálogo Damen](https://medialibrary.damen.com/m/716b9459b2fa3e81/original/Portfolio-booklet.pdf), la ficha [Gran Turismo 41](https://www.beneteau.com/en-us/gran-turismo-2018-2024/gran-turismo-41) y un [granelero Handysize de Namura](https://vesselforsale.net/vessel/499145-34-382-dwt-bulk-carrier-2016-japan). Solo se usan proporciones y medidas, sin redistribuir planos o fotografías de los fabricantes. Francobordos, detalles y calados sin especificación son estimaciones visuales. Sin el fichero opcional no hay posiciones AIS. No hay batimetría continua ni identificación de una embarcación individual. Las ubicaciones de ejemplo solo intervienen en las pruebas.

| Tipo | Eslora × manga × calado (m) | Triángulos cerca / lejos | Rasgo visible |
|---|---:|---:|---|
| Bote abierto¹ | 7.2 × 2.08 × 0.43 | 3286 / 156 | Espejo con fueraborda, bancadas y regala |
| Cerquero¹ | 15.8 × 5.1 × 1.9 | 9620 / 202 | Pluma lateral, polea y red estibada |
| Arrastrero [STr 2607](https://www.damen.com/vessels/fishing-vessels/shrimp-trawlers/shrimp-trawler-2607) | 26.45 × 7 × 3.45 | 9826 / 304 | Pórtico, tambor y flotadores de red |
| Remolcador [ASD-E 2813](https://media.damen.com/image/upload/v1646317195/catalogue/tugs/electic-tugs/asd-e-2813/product-sheet-asd-tug-2813-electric.pdf) | 27.59 × 12.93 × 5.8 | 8994 / 288 | Proa llena, doble chimenea y dos maquinillas |
| Remolcador [Stan 1606](https://media.damen.com/image/upload/v1655734257/catalogue/tugs/stan-tugs/stan-tug-1606/product-sheet-stan-tug-1606.pdf) | 16.76 × 5.94 × 2.25 | 7666 / 240 | Una chimenea y torno a popa |
| Investigación [FRV 3609](https://www.damen.com/vessels/research-and-science-vessels/research-vessels/fishery-research-vessel-3609) | 36 × 9 × 3.6 | 11474 / 256 | Laboratorio, bastidor de popa y muestreador |
| Prácticos [Stan 1505](https://media.damen.com/image/upload/v1658472304/services/dms/DMS-folder.pdf#page=36) | 15.4 × 5 × 1.3 | 4204 / 210 | Cintón de goma y puente central |
| Lancha de pasajeros¹ | 10.8 × 3.46 × 0.78 | 4182 / 308 | Toldo y bancos transversales |
| Ferri [2306](https://www.damen.com/vessels/ferries/city-ferries/ferry-2306-electric) | 23.2 × 5.6 × 1 | 5474 / 248 | Salón acristalado y timonera elevada |
| Velero¹ | 10 × 3.2 × 0.5 | 3080 / 160 | Jarcia, crucetas y vela aferrada |
| Gran Turismo 41 | 12.67 × 3.87 × 0.94 | 2946 / 194 | Cubierta de baño y parabrisas tendido |
| Yate de dos niveles¹ | 16.9 × 4.8 × 1.31 | 3818 / 256 | Escalera, arco y segundo puesto de gobierno |
| Carga general [CF 3850](https://www.damen.com/vessels/cargo/multi-purpose-cargo-vessels/combi-freighter-3850) | 89.8 × 12.5 × 5 | 9088 / 314 | Escotillas bajas y dos plumas |
| Granelero Handysize | 179.96 × 30 × 9.82 | 14512 / 534 | Cinco bodegas y cuatro grúas en el tono 0 |
| Cisterna Ta 8000 | 140.85 × 16.7 × 4.2 | 13528 / 774 | Colectores, pasarela y registros |
| Portacontenedores CFe 900 | 150.17 × 21.8 × 7.2 | 11658 / 384 | Calles, estiba por bahías y refuerzos |

¹ Dimensiones de diseño aproximadas. [Subpesca, Portales](https://www.subpesca.cl/fipa/613/articles-89007_informe_final.pdf#page=83) documenta botes de 6 a 8,3 m. Para equipos de cerco se consultó el [estudio de la flota artesanal](https://www.subpesca.cl/fipa/613/articles-90324_archivo_01.pdf#page=11). El [Muelle Prat](https://www.puertovalparaiso.cl/muelle-prat) orienta el uso de las lanchas turísticas, y el [Swift Trawler 54](https://www.beneteau.com/swift-trawler/swift-trawler-54) la disposición del puente superior. El velero mantiene el calado simplificado de MapGen. Ninguna de estas referencias sitúa un barco en el mapa.

En amarres de uso pesquero general el generador elige entre tres esloras compatibles. Un puesto de categoría específica conserva su modelo. Valores como `research_vessel`, `pilot_boat`, `purse_seiner` y `water_taxi` son indicaciones opcionales de entrada, sin presuponer cobertura ni normalización en OSM. Un muelle para pesca deportiva no implica amarres.

Galería de 241d256 en el orden de la tabla, de izquierda a derecha. Los mercantes se muestran con esloras de comparación de 180 m para el granelero y el cisterna y de 260 m para el portacontenedores. La tabla mide las referencias nominales, tono 0. La pintura de los amarres usa mapas procedimentales de color, normales y rugosidad.

![Flota civil en Godot](buques/flota.jpg)

A la izquierda se ve ccb6245 y a la derecha 241d256 con idéntica cámara y luz por fila.

![Remolcador, arrastrero, granelero y velero](buques/detalles.jpg)

El presupuesto probado de las referencias es inferior a 17500 triángulos cerca y 850 lejos. Las detecciones de otra escala y carga pueden variar. El cambio de nivel ocurre a seis esloras, con mínimo de 65 m. El descarte ocurre a veinte esloras, con mínimo de 700 m. En juego los modelos repetidos comparten MultiMesh en celdas de 80 m. Una superficie por amarre de catálogo, hasta dos por detección con contenedores. Ambos niveles usan el mismo movimiento. El muelle, la carga terrestre y las cajas de colisión opcionales quedan estáticos. Otros lectores GLB deben ocultar los nodos con `mapgen_range_begin` si no aplican distancias de dibujo.

### Desgaste y aparejos de trabajo

El color de los vértices marca roces a media altura junto a las defensas y escurrimientos bajo las guías de cabos en pesqueros, remolcadores, buques de investigación y mercantes. La [IMCA](https://www.imca-int.com/resources/safety/safety-flashes/0721-vessel-hull-damage-due-to-quayside-contact/) documenta el contacto del costado con el muelle. La distribución y la intensidad del desgaste son interpretaciones artísticas. El arrastrero lleva dos cables del tambor al pórtico con roldanas y retorno, el cerquero dos ramales hacia la red y obenques. Se tomaron como referencias funcionales la [maquinaria de arrastre de FAO](https://www.fao.org/4/ad961e/ad961e00.pdf#page=6) y la [maniobra del cerquero](https://www.fao.org/fishery/vesseltype/710/en).

Comparación en seco de 241d256 (izquierda) con la revisión de aparejos (derecha). Mismos encuadres y luz por fila en Forward+, 1024 × 576. Cada modelo aislado dio 10 llamadas de dibujo en ambas versiones. Las primitivas del cuadro incluyen sombras.

| Modelo | Triángulos cerca | Triángulos lejos | Primitivas del cuadro |
|---|---:|---:|---:|
| Remolcador | 8994 → 8994 | 288 | 44970 → 44970 |
| Arrastrero | 9642 → 9826 | 304 | 48210 → 49130 |
| Cerquero | 9580 → 9620 | 202 | 47900 → 48100 |

![Remolcador, arrastrero y cerquero antes y después](buques/aparejos.jpg)

## Contrato de agua

Un único nodo en el grupo `mapgen_water` ofrece este método en GDScript.

```gdscript
func sample_water(world_xz: Vector2, physical_y: float, profile: String, shore_m: float) -> Vector4:
    return Vector4(0, 1, 0, physical_y)
```

La respuesta combina normal mundial unitaria XYZ y altura física absoluta en W, en metros. El proveedor comparte su reloj pausable y fase con la superficie, y aplica la atenuación según el perfil (por ejemplo `WaterPort`) y la distancia del centro del casco a la orilla. Se le consulta en coordenadas mundiales estables entre tramos. La cota física excluye el desplazamiento de dibujo de 0,12 m. El pivote ya lo incorpora una vez. Las cinco sondas parten de la pose de reposo, en el centro y a ±35 % de eslora y manga. El suavizado exponencial depende de la eslora. El ángulo se limita según el calado y la separación reservada.

La prueba usa una onda vertical analítica. Cuando haya desplazamiento horizontal, el proveedor debe resolver la altura en la posición mundial solicitada. No se implementa aquí Gerstner ni se modifica el shader. La prueba comprueba pausa, dos orígenes, muelle fijo, pendiente de río, reposo, 8 y 180 m. Con los GLB de abajo, 60 actualizaciones por mapa dieron medias de 0,60 ms para 50 cascos y 5,75 ms para 400 en modo headless. Incluyen cinco consultas por casco y escritura de poses. El coste dependerá del proveedor.

## Comparación con c0a1646

Godot 4.5.1 Forward+, Vulkan llvmpipe, 1024 × 576, MSAA 2×. Misma cámara por lugar. Las primitivas y llamadas son del fotograma completo, incluidos pases de sombras. El recuento exportado suma ambos niveles. La medida por software no predice FPS en una GPU dedicada.

| Lugar | Cascos | GLB MB | Triángulos exportados | Primitivas del fotograma | Llamadas |
|---|---:|---:|---:|---:|---:|
| Port Hercule, Mónaco | 54 → 50 → 50 | 5,42 → 3,49 → 4,54 | 111354 → 119222 → 167542 | 388186 → 368714 → 410642 | 73 → 55 → 55 |
| Msida, Malta | 400 → 400 → 400 | 25,63 → 3,92 → 4,97 | 396951 → 498795 → 1125699 | 857403 → 475393 → 699521 | 239 → 105 → 107 |

Orden en cada fila y de arriba abajo en las imágenes — main c0a1646, ccb6245 y esta revisión. Se excluyeron los proxies invisibles de colisión y oclusión igual que en el cargador del juego. Esto corrige las capturas y los contadores anteriores. En Mónaco la geometría adicional en primer plano eleva las primitivas sobre main. La estadística de triángulos incluye repeticiones por instancia. Las copias se agrupan en el archivo. Malta llega al tope de 400.

![Port Hercule](buques/monaco.jpg)
![Msida](buques/malta.jpg)

Datos © [colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright), extractos de Geofabrik de [Mónaco](https://download.geofabrik.de/europe/monaco.html) y [Malta](https://download.geofabrik.de/europe/malta.html). Se usaron vías de costa, muelles, agua y amarres, sin relaciones, edificios, elevación ni ortofoto. El relieve quedó plano por falta de DEM. Las capturas contrastan marinas. El ensayo de carga en `tests/test_vessels.py` inyecta detecciones para comprobar la exportación de un mercante y el descarte de solapes y tierra.

### Caleta Portales, Chile

La extracción de [OSM France, Valparaíso](https://download.openstreetmap.fr/extracts/south-america/chile/valparaiso-latest.osm.pbf) muestra los muelles en −33,0298, −71,5912. En las vías consultadas no hay amarres con calado utilizable. Resultado sin editar en ambas versiones, 0 barcos y 21 llamadas. Tampoco se obtuvo una profundidad de amarre verificable en las muestras de Malta y Mónaco.

Para comprobar la selección de tamaño se hizo una **prueba sintética** en una copia independiente de la caché. Se añadieron `mooring=fishing` y `maxlength=8.3` a las vías 685150077 y 685150078 del extracto de geometría. Mismos parámetros y cámara. Arriba, ccb6245 descarta los arrastreros demasiado largos. Abajo, la revisión coloca 48 botes de 7,2 m, con 36 llamadas y 534265 primitivas en total. Es un ensayo de capacidad, sin ocupación observada ni edición de OSM.

![Ensayo sintético en Portales](buques/portales.jpg)

### Recorrido de prueba con puerto y oleaje

En un árbol temporal se combinaron #49, el puerto de #44 (d7dc1f8) y el agua de #45 (1accaee), resolviendo solapamientos en CLI y escena. **La combinación requiere una corrección adicional en el corredor.** En el corte de dos tramos, `corridor._reanchor_uv` intentaba restar las cuatro columnas de UV del agua a dos de posición (84322 × 4 frente a 84322 × 2). En la prueba se comparó solo `uv[:, :2]` y se sumó el desplazamiento solo a esas columnas en una copia. La máscara UV2 se conservó intacta. Ambos GLB contienen TEXCOORD_1. Ese ajuste se probó solo en el árbol de integración y queda pendiente para #45. No se modificó el shader.

Se recortó `docs/ejemplos/metro_valparaiso.geojson` entre las longitudes −71,594 y −71,5895 (394,51 m), con diez vías del extracto OSM de costa, muelles, puerto y ferrocarril. Se usó `mapgen corridor --path segmento.geojson --corridor-width 470 --chunk-along 220 --terrain-step 6 --chunk-size 512 --lejania 0 --edificios-lejanos 0 --visual ultra --ground catalog --resolution 4 --texture-size 128 --no-download-textures --offline --cache-dir cache --no-buildings --no-trees --no-urban-details --no-clouds --no-haze -o prueba`, luego `mapgen recorrido prueba --vistas 10`. Los rieles dentro de los dos tramos abarcan 1294 m, con 124 vistas calculadas. Sin DEM ni ortofoto, el terreno plano y las vistas son de diagnóstico.

Godot 4.5.1 Forward+ cargó ambos tramos completos con `mapgen_streamer.gd` y `mapgen_ride.gd`. Arriba, vista hacia delante al 20 % de la vía. Abajo, recortes laterales hacia el muelle desde el 50 % y el 80 % de la vía con campo vertical de 15°. La columna izquierda conserva los datos de OSM, sin barcos inferidos. La derecha repite el control de dos amarres simulados, con 47 botes en este corredor. No se usó AIS. Se registraron 653 actualizaciones de casco con cinco sondas cada una en 24 cuadros, sin recurrir a altura plana por consulta fallida. El desplazamiento vertical absoluto máximo registrado fue 0,523 m. El muelle mantuvo su transformación y el reloj de olas avanzó 0 s en tres cuadros en pausa. La prueba por muestras no certifica toda la trayectoria ni el calado real.

![Recorrido de Portales, OSM a la izquierda y control simulado a la derecha](buques/recorrido.jpg)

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

Probada en otro árbol de trabajo con [#45, revisión 1accaee](https://github.com/jlfernandezo/map-generator/blob/1accaee75a8b25496c2ad3f5d1891d6046b741e6/docs/gerstner.md). La rama de buques no contiene el shader ni el código de ese PR. Si están presentes `water_waves.gd`, `water_clock.gd` y las UV2 del agua, `VesselWater` indexa los triángulos por baldosa. En cada consulta toma el material de superficie, los tres vértices mundiales, sus máscaras UV2, la cámara y `Clock.seconds`. Usa `Waves.sample` para desplazar cada vértice. Reutiliza posiciones solo en la misma superficie, material, transformación, cámara e instante. Repite la intersección baricéntrica de `Waves.sample_triangle` bajo XZ fijo por sonda, sin compartir alturas finales. Prueba primero la última cara y después las contiguas en un margen de 1 m. Al descargar el tramo se retira su índice. Un proveedor explícito del grupo `mapgen_water` tiene prioridad.

Dentro de 45 m del casco se miden cinco puntos en cada cuadro. Más lejos se intercalan mediciones a 6 cuadros hasta 120 m y a 12 después, con horizonte máximo de 0,2 s. Se interpola la pendiente y el desplazamiento del agua entre instantes del reloj de olas. La amortiguación continúa cada cuadro. La cámara descarta cascos fuera del frustum con margen para la proa y el mástil. Al volver se consultan las cinco sondas actuales antes de exponer el casco. La pausa congela tanto la fase como la pose. Una sonda sin faceta conserva el nivel físico local y se cuenta como fallo. Un proveedor independiente sigue recibiendo todas las consultas.

### Mediciones con 400 cascos

Un mismo GLB de Msida regenerado con esta geometría y el agua de #45 para los tres modos. Godot 4.5.1 Forward+, Vulkan llvmpipe, 960 × 540, 24 cuadros de calentamiento y 120 medidos por cámara fija. Reloj simulado a 60 Hz. El cronómetro cubre CPU de flotación y escritura de poses. No incluye creación del índice ni renderizado. El modo exacto fuerza 2000 sondas en cada cuadro y registra la referencia. Las llamadas de dibujo coincidieron en los tres modos.

| Cámara | En margen | Exacto p50 / p95 ms | ccb6245 p50 / p95 ms | Revisión p50 / p95 ms | Sondas por cuadro antes → ahora | µs por sonda antes → ahora | Llamadas |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 191 | 45,19 / 50,44 | 10,41 / 11,70 | 4,29 / 5,35 | 433 → 153 | 23,44 → 31,29 | 81 |
| Pantalán | 117 | 43,59 / 44,75 | 9,23 / 10,37 | 3,20 / 4,44 | 374 → 119 | 23,50 → 26,88 | 59 |
| Aérea | 387 | 43,52 / 46,90 | 6,43 / 7,14 | 5,75 / 7,00 | 250 → 164 | 23,48 → 34,80 | 136 |
| De espaldas | 0 | 43,14 / 47,92 | 8,75 / 9,24 | 0,25 / 0,41 | 358 → 0 | 24,33 → — | 0 |

El coste amortizado por sonda incluye visibilidad, interpolación y transformaciones incluso en cuadros sin muestreo. Sube por consulta mientras baja el coste total. Los 9,88 ms de la primera prueba de ccb6245 eran una media a reloj fijo. La tabla usa la misma secuencia temporal por versión y puede variar con la carga de CPU.

| Máximo frente a exacto | ccb6245 altura / ángulo | Revisión altura / ángulo |
|---|---:|---:|
| Original | 53,43 mm / 0,593° | 4,57 mm / 0,084° |
| Pantalán | 53,39 mm / 0,660° | 4,57 mm / 0,075° |
| Aérea | 59,28 mm / 0,660° | 4,60 mm / 0,113° |

En las tres vistas con barcos el error cercano fue cero a la precisión del registro. En las cuatro no hubo fallos de faceta en la revisión. El verificador no encontró centros de casco a más de un calado por encima o a 0,70 m o más bajo la superficie. Este control no cubre cada vértice con cualquier oleaje. La contención de la planta se comprueba en Python contra agua, entrantes y muelles. La prueba de río comprueba la pendiente al perder las cinco sondas. Las maniobras de cámara y pausa se ensayan aparte. El editor reimportó la escena mixta y la marina y se cargaron como PackedScene con 2 y 400 pivotes, respectivamente.

En el control junto a un muelle fijo se verificaron las diez sondas, la pausa, la separación de la cota física y la visual y el contacto con el agua en el centro de ambos cascos. Las excursiones observadas en doce cuadros fueron 4,75 cm para la lancha de 7,5 m y 10,6 cm para el portacontenedores de 150,17 m. La lancha está más cerca del borde atenuado. Los valores dependen de la fase y el tiempo de cuadro.

![Control junto al muelle con Gerstner](buques/muelle.jpg)
![Msida con el adaptador Gerstner](buques/malta-olas.jpg)

Para repetir, combina los dos cambios en un árbol temporal, vuelve a generar ambos mapas con el bucle anterior y ejecuta lo siguiente.

```sh
PYTHONPATH=. python examples/vessel_quay.py /tmp/quay.glb
godot --path docs/godot --rendering-method forward_plus --resolution 960x540 -s res://tests/vessel_gerstner.gd -- /tmp/quay.glb /tmp/monaco.glb /tmp/malta.glb
```


Para medir sobre un GLB idéntico, copia `vessel_bench.gd` también al árbol de ccb6245 combinado con #45. Ejecuta los modos `exact` y `baseline` allí. Ejecuta `optimized` en esta revisión con #45. Usa la misma ruta de referencia para los tres.

```sh
godot --path docs/godot --rendering-method forward_plus --resolution 960x540 -s res://tests/vessel_bench.gd -- /tmp/malta.glb "$modo" /tmp/ref.bin
```

Para la reimportación, activa el complemento Mapgen, copia los GLB de control como `berth.glb` y `marina.glb` en el proyecto temporal y ejecuta lo siguiente.

```sh
godot --path docs/godot --editor --headless --import
godot --path docs/godot --rendering-method forward_plus -s res://tests/vessel_import.gd -- res://berth.glb res://marina.glb
```
