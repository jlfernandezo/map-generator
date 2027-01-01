# El terreno desde la cabina y a pie

**[Revisión posterior con paños métricos, mediciones actualizadas y vistas de Merval y Santiago](revision/README.md)**

En cada par, la izquierda reproduce el código de [#44](https://github.com/jlfernandezo/map-generator/blob/8b62802285bc1a4457cd28a30e82587586cc3946/docs/maritime/yards.md) y la derecha añade solo el cambio de suelos a esa misma revisión temporal. Se conserva así la carga portuaria. El PR de materiales parte de `main` en `c0a1646` y no incorpora #44. Perfil high, modo catalog y biblioteca externa desactivada para aislar el acabado procedural.

## Valparaíso

[Terminal de contenedores](https://www.openstreetmap.org/relation/14349711), cámara ferroviaria de #44 a 3,2 m, vista a pie y detalle. La superficie de terminal es de 132 947,95 m² con 69 883,88 m² útiles y 251 bahías ocupadas en la simulación. Se conservan los 8 700 triángulos de las cajas. El área y la función proceden del mapa. El hormigón sin etiqueta de superficie, juntas, suciedad, neumáticos y posición de las pilas son estimaciones.

![Cabina en el puerto](val0.jpg)
![A pie junto a la carga](val1.jpg)
![Detalle del hormigón](val2.jpg)

## Londres

[Entorno de Westminster](https://www.openstreetmap.org/#map=18/51.5035/-0.1245), cámara a la misma altura de cabina sobre la ciclovía, peatón y césped junto al cierre. Aquí el 52,6 % del suelo clasificado a la vista corresponde a pasto y el resto a pavimento. La cámara alta sirve para comparar escalas y no implica una vía férrea en la ciclovía.

![Ciclovía](lon0.jpg)
![Acera y asfalto](lon1.jpg)
![Detalle de césped](lon2.jpg)
![Detalle de pasto en el interior](lon3.jpg)
![Adoquines escalonados y bordes desgastados](lon4.jpg)

## Comparación con los materiales en caché

Londres high. Izquierda, síntesis local en la revisión con #44. Derecha, esta rama por sí sola con materiales descargados, en las mismas cámaras. La textura real de catálogo tiene procedencia y resolución conocidas. Es una muestra genérica de ese material y no una fotografía de ese punto.

![Vereda y asfalto, síntesis y catálogo](cc1.jpg)
![Pasto, síntesis y catálogo](cc3.jpg)

## Muestras del modo sin red

Albedos procedurales high sin luz ni escala común, generados por [samples.py](../../examples/terrain_review/samples.py). Arriba se ven asfalto, losa, vereda y adoquín. Abajo se ven pasto, roca, grava y tierra. La roca, grava y tierra de esta lámina son muestras sintéticas. No se atribuyen a un lugar de los dos recortes.

![Materiales sin iluminación](samples.jpg)

## Perfiles

Las filas corresponden a low, high y ultra. Se compara la losa junto a la demarcación y el interior del césped. El encuadre de cada lugar se mantiene fijo en las seis capturas.

![Detalle del patio según perfil](vallevels.jpg)
![Detalle del césped según perfil](lonlevels.jpg)

## Procedencia y método

Geometría © [colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright) y elevación [Mapzen Terrarium](https://registry.opendata.aws/terrain-tiles/). Los XML de la API pública se adaptaron a la consulta de caché incluyendo relaciones completas. Sin fotos ni teselas satelitales en estas pruebas. Si el usuario dispone de una referencia, `catalog` sigue utilizando la clasificación y las muestras de tono del generador. La estación y sequedad estimada modulan los verdes. El color y el desgaste no son observaciones del lugar.

Antes, el mapa por sector de 0,30 m/píxel en high llevaba una cuadrícula cada cuatro píxeles y se ampliaba hasta la cámara. Ahora los campos de variación de 29 y 4,7 m cruzan sectores, y el ruido de borde se limita a la transición. En el interior de áreas uniformes, los triángulos existentes usan UV en metros y modulación por vértice. Se conserva el mapa mezclado en los límites y en manchas pequeñas. El desgaste del patio sigue el rectángulo orientado del polígono. Se infiere hormigón solo para terminales de contenedores identificadas y sin otro material explícito. Los huecos y las regiones clasificadas con otra superficie quedan fuera. Las dimensiones de juntas y huellas son aproximadas. Las texturas de detalle siguen siendo periódicas y el borde mixto tiene menor definición.

Se respeta el orden de materiales locales, biblioteca y síntesis. Una ausencia en caché offline no desactiva las demás texturas. Se comprobaron descarga y repetición offline de albedo, normal y ORM a 1024 × 1024 de [Poly Haven, CC0](https://polyhaven.com/license) para `clean_asphalt`, `brushed_concrete`, `concrete_pavement_02`, `concrete_pavement`, `gravel_floor_02`, `aerial_ground_rock`, `dirt` y [ambientCG, CC0](https://docs.ambientcg.com/license/) para [Grass004](https://ambientcg.com/view?id=Grass004). La preparación del catálogo ajusta brillo y rugosidad. La resolución exportada depende del perfil y del máximo de textura. No se incluyen archivos de los catálogos.

## Coste

Godot 4.5.1 oficial, Forward+, Vulkan llvmpipe, 1200 × 800. La luz, sombras, FOV de 62° y cámaras están fijados en [render.gd](../../examples/terrain_review/render.gd). Cada columna compara antes → después. Las llamadas incluyen sombras para las vistas alta, a pie y detalle. Los triángulos son los del archivo completo. La estimación de VRAM de texturas suma imágenes embebidas por bufferView a RGBA8 con mipmaps (4/3), excluye geometría, sombras, compresión de GPU y copias internas. No es una medición de memoria física ni de FPS. Los seis grafos de navegación coinciden byte a byte con sus referencias.

| Ciudad / perfil | Triángulos | GLB MB | Texturas MiB | Draw calls por vista |
|---|---:|---:|---:|---:|
| val low | 732404 → 733830 | 43.03 → 43.90 | 274.3 → 272.3 | 324/282/843 → 360/312/883 |
| val high | 743546 → 744972 | 43.86 → 46.97 | 274.3 → 290.3 | 346/302/872 → 382/332/912 |
| val ultra | 751386 → 752812 | 44.47 → 50.90 | 274.3 → 362.3 | 346/302/872 → 382/332/912 |
| lon low | 153518 → 153811 | 14.74 → 14.61 | 177.3 → 174.3 | 1047/1170/634/612/168 → 1063/1186/650/628/172 |
| lon high | 153518 → 153811 | 14.74 → 15.43 | 177.3 → 189.3 | 1047/1170/634/612/168 → 1063/1186/650/628/172 |
| lon ultra | 153518 → 153811 | 14.74 → 18.32 | 177.3 → 249.3 | 1047/1170/634/612/168 → 1063/1186/650/628/172 |

En Londres high con materiales CC0 en caché sobre esta rama, el GLB ocupa 19,49 MB y las texturas suman unos 264 MiB sin comprimir. Se contabilizan 153 811 triángulos y 1063/1186/650/628/172 llamadas. Las dos configuraciones usan la misma cámara y 153 811 triángulos.

Las incidencias urbanas de las escenas high permanecen. En Valparaíso hay 5 errores y 77 avisos relacionados con calles, veredas u objetos, y en Londres hay dos avisos de calle o vereda tapada. Esta revisión no cambia los trazados.

### Pruebas de regresión

En la rama independiente se ejecutaron 54 pruebas seleccionadas de clasificación, pintura, mallas, caché, suelo y continuidad vial. En una copia temporal combinada con #46 (`a2ab369`) pasaron `test_pbr.py` y `test_ground_finish.py` (31 pruebas). El código deja la exportación de normales y ORM y la gestión de UV de otros elementos a esa revisión. Los renders principales no llevan #46.

```bash
python -m pytest -q tests/test_street_finish.py tests/test_ground_finish.py tests/test_suelo.py tests/test_street_continuity.py tests/test_mapgen.py \
  -k 'street_finish or ground_finish or suelo or street_continuity or tiled_ground or ground_class or ground_tiles or catalog_prefers or heightfield_matches or paint_rough or ground_material or terrain'
```

Las cámaras 0, 1 y 2 son cabina, peatón y detalle de transición o de losa. Londres añade 3 y 4 para el interior del césped y los adoquines. El fundido natural utiliza una franja visual transparente sin colisión, elevada 6 mm. El comparador comprueba que las posiciones e índices de las mallas fuera del terreno sean idénticos entre versiones, además del grafo. El número absoluto de triángulos del puerto de partida varía respecto de la captura histórica de #44. Se comparan dos generaciones sobre los mismos archivos de entrada.

## Repetición

Con las dependencias del proyecto activadas y Godot 4.5.1 en una sesión gráfica, preparar un directorio `xml` con los siguientes archivos de la API OSM. Los datos se actualizan con el tiempo.

| Archivo | Petición |
|---|---|
| portxml | [Mapa de Valparaíso](https://api.openstreetmap.org/api/0.6/map?bbox=-71.634,-33.0342,-71.622,-33.0238) |
| portxml-14349711.osm | [Relación portuaria](https://api.openstreetmap.org/api/0.6/relation/14349711/full) |
| london | [Mapa de Londres](https://api.openstreetmap.org/api/0.6/map?bbox=-0.127,51.502,-0.122,51.505) |
| london-28934.osm | [Relación de Londres](https://api.openstreetmap.org/api/0.6/relation/28934/full) |

Desde esta revisión, con directorio de resultados nuevo y acceso a Terrarium para preparar la caché, ejecutar

```bash
git fetch origin refs/pull/44/head
GODOT=godot bash examples/terrain_review/compare.sh xml resultados
python examples/terrain_review/measure.py resultados/before resultados/after
```

El guion crea copias desechables con `git archive` sin cambiar ramas. Para la comparación adicional de materiales del catálogo en Londres, usar una caché aparte en esta rama sin #44. La última comprobación de biblioteca se ejecuta offline.

```bash
export PYTHONPATH="$PWD:$PWD/examples"
python examples/terrain_review/prepare.py xml cache-cc0
python examples/terrain_review/library.py cache-cc0 --download
python examples/terrain_review/library.py cache-cc0
python -m mapgen generate 51.5035 -0.1245 -r 125 --visual high --ground catalog \
  --no-photos --no-ml-buildings --no-landmarks --no-clouds --no-haze \
  --offline --cache-dir cache-cc0 -o "$PWD/loncc0.glb"
godot --path examples/terrain_review --rendering-method forward_plus --audio-driver Dummy \
  --script render.gd -- "$PWD/loncc0.glb" lon
```
