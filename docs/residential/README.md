# Departamentos de altura media y alta

**[Validación automática sin anotar edificios](validation.md)** · Algoritmo, datos reservados y límites de confianza.

**[Comparaciones actuales de los conjuntos, fuentes y reproducción](sites.md)** · [Visor local](comparison.html)

Las escenas completas incluyen accesos, terreno y vecinos. La sección de comparaciones de esta página conserva las pruebas aisladas de la revisión `84b353c`. La nueva variante con barandas y muestras de color tiene un presupuesto de 4.500 triángulos por cuerpo de galerías. La variante básica mantiene 1.200.

Se usa el recorrido de **Generar modelo** y `mapgen generate`. La planta sigue los anillos de OSM, incluidas las concavidades, las partes cartografiadas y los patios. El módulo solo actúa sobre vivienda colectiva identificada por uso. Quedan fuera casas, oficinas y edificios genéricos sin uso conocido. Con `--no-facade-details` se omite el módulo.

## Reglas reutilizables

1. Una altura con número de niveles permite repartir los vanos por planta si resulta un paso de 2 a 6 m. Si falta la altura se conserva la estimación de Map Generator. El color existente sigue usando materiales, fotos disponibles y contexto local. Se respetan los medianeros antes de generar corredores.
2. Se admiten las variantes de fachada del motor, incluidas las elegidas según antigüedad y proporción de ventanas en fotos. Sin orientación explícita se priorizan tramos largos y frentes cortos que miran a la calle próxima. Esta elección es una estimación. `balcony=no` inhibe la geometría salvo corrección local explícita. Los balcones individuales siguen su recorrido original.
3. Para aportar evidencia, ver [reglas para tres conjuntos](../../examples/residential.json). Las claves se aplican a identificadores OSM mediante `--rules`. No se descargan ni distribuyen fotos con los ejemplos. Las observaciones de fachada se introducen manualmente. Los azimuts corresponden a las normales exteriores en grados horarios desde el norte.

| Etiqueta local | Interpretación |
|---|---|
| `mapgen:facade=loggias` | Retranquea el plano de los vanos, cierra jambas, piso y cielo. |
| `mapgen:balconies=continuous` | Losa con antepecho corrido y retornos laterales. |
| `mapgen:gallery_faces=90,270` | Tramos hacia el este y oeste, tolerancia ±22,5°. Usar `court` para actuar solo en patios. |
| `mapgen:blind_faces=0` | Testero norte ciego dentro del tratamiento de galerías. |
| `mapgen:gallery_depth` | Profundidad en metros entre 0,3 y 2,5. Sin dato se estiman 1,25 en logia y 0,85 en balcón. |
| `mapgen:bay_width` y `mapgen:partition_colours` | Módulo de vanos en metros y paleta separada por comas. La secuencia de color es procedural. |
| `mapgen:residential_setbacks=4:1,6:2` | Sobre cuatro pisos, retirar un metro y sobre seis, dos metros desde la planta original. Hasta cuatro cortes crecientes, solo en cuerpos planos con niveles y sin partes propias, hitos ni perfiles volumétricos. Se descarta la serie completa si se parte el polígono o cambia el número de patios. |

En `stats.building_details` se distinguen tramos orientados por reglas (`gallery_oriented`) y estimados (`gallery_estimated`), además de filas por tramo (`gallery_rows`, `loggia_rows`). La orientación indicada no certifica la medida de profundidad. Las proyecciones se comprueban contra las huellas vecinas. En tramos curvos, estrechos o que exceden presupuesto se conserva la pared texturada.

## Comparaciones históricas de fachadas aisladas

A la izquierda, base `4f2475f` sin reglas. A la derecha, módulo con observaciones. Cada imagen es un **render aproximado** sobre la misma vía OSM, con cámara ortográfica, luz, centro y resolución 900 × 540 constantes en cada par. Se aisló un edificio cada vez, con terreno plano de prueba. El entorno, el equipo de azotea y las texturas de ventanas son sintéticos. Las vistas comparan el efecto conjunto de reglas y motor. No son una validación métrica contra fotografías calibradas.

### Providencia · Torres de Tajamar

[Huella OSM 25107317 v7](https://www.openstreetmap.org/way/25107317/history/7) y [foto de las torres C y D](https://commons.wikimedia.org/wiki/File:Torres_de_Tajamar_-_Torres_C_y_D.jpg). La vía, de unos 35 × 16 m, figura como Torre D con 15 niveles. [Otra identificación fotográfica](https://commons.wikimedia.org/wiki/File:Torres_de_Tajamar_20171120_fRF02.jpg) atribuye diez a D y quince a B. Se conserva la vía y sus 15 niveles sin resolver la letra. Altura estimada 48,6 m. Las bandas horizontales visibles en el conjunto motivan el antepecho continuo en las caras largas. No se pudo verificar cuánto sobresale ni el cierre de cada balcón.

![Tajamar, base y propuesta](chile.jpg)

### Berlín · Corbusierhaus

[Huella OSM 8080757 v23](https://www.openstreetmap.org/way/8080757/history/23), [asociación del edificio](https://www.corbusierhaus-berlin.org/english/history.html) y [foto de fachada](https://www.wanderfeeling.de/wanderungen-in-berlin/parks-und-gaerten/gruene-runde-um-das-olympiastadion-wohnmaschine-loriot-und-denkzeichen). Se conserva la altura etiquetada de 52,94 m y los cuerpos sobresalientes. La asociación indica 17 plantas y 53 m, frente a 19 niveles OSM. El ejemplo usa 17. Las franjas y divisiones de color se aproximan con módulos de 4,1 m. Faltan los pilotes y la distribución exacta de corredores.

![Berlín, base y propuesta](berlin.jpg)

### Marsella · Cité Radieuse

[Huella OSM 5051212 v26](https://www.openstreetmap.org/way/5051212/history/26), [ficha DOCOMOMO](https://www.docomomo.fr/sites/default/files/2018-10/unite-habitation-marseille.pdf) y [foto de fachada](https://madeinmarseille.net/actualite/142281-suzanne-101-ans-le-corbusier-cest-le-paradis-sur-terre/). La etiqueta genérica y los 56 m daban una torre de vidrio. Se aporta el uso residencial, módulo documentado de 3,66 m, testero norte ciego y logias este, oeste y sur. Se distribuyen 18 niveles hasta la terraza como aproximación. Se omiten las dobles alturas, las calles interiores, los pilotes y las esculturas de cubierta.

![Marsella, base y propuesta](marseille.jpg)

Geometría © [colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Las imágenes publicadas aquí proceden del generador y Blender. Solo se enlazan las referencias externas.

## Reproducción

Para reproducir estas pruebas históricas, trabajar en una copia del commit `84b353c` con el commit base disponible y usar una carpeta nueva. El script descarga cada vía pública una vez y reutiliza el JSON en ambas ejecuciones. Inyecta la respuesta local en el transporte de Overpass y ejecuta el CLI con mapas, fotos y servicios auxiliares desconectados. Una nueva descarga puede reflejar ediciones posteriores de OSM.

```bash
git worktree add --detach /tmp/resbase 4f2475f6feef82054fc2ff6cf559b3e6af99fe47
PYTHONPATH=/tmp/resbase python examples/residential_compare.py /tmp/resrun before
PYTHONPATH=. python examples/residential_compare.py /tmp/resrun after
blender -b -t 3 -P examples/residential_render.py -- /tmp/resrun
python -m pytest -q tests/test_residential.py tests/test_architecture.py tests/test_tipos_fachada.py tests/test_volumes.py tests/test_muros_continuos.py tests/test_realismo.py::test_scene_facade_details_can_be_switched_off
```

Para generar una zona completa con red y reglas locales se puede usar `mapgen generate -33.430073 -70.62296825 -r 150 --rules examples/residential.json -o output/tajamar.glb`.

## Presupuesto y Godot

La malla de detalle reutiliza `BuildingTrim` sin colisión, con límite conservador de 1.200 triángulos de galerías por cuerpo. `tiles.far_version` retiene `Buildings` (fondo de la logia, jambas y cierres) y omite `Details` (antepechos, divisiones y losas intermedias). Se contabilizan los índices de cada GLB, incluidos terreno y accesorios, y las superficies tras importación en Godot 4.7.2.

| Caso | Triángulos totales antes → después | Materiales GLB | Primitivas GLB | Superficies Godot | Triángulos finales Buildings / Details |
|---|---:|---:|---:|---:|---:|
| Providencia | 17.965 → 18.205 | 16 → 16 | 16 → 15 | 15 → 14 | 449 / 336 |
| Berlín | 8.529 → 8.413 | 16 → 16 | 14 → 14 | 13 → 13 | 2.008 / 844 |
| Marsella | 8.401 → 8.961 | 16 → 16 | 14 → 18 | 13 → 17 | 2.389 / 932 |

Las superficies sirven como indicador de coste. Las llamadas de dibujo efectivas dependen del renderizador, sombras y visibilidad. En Marsella cambian también los accesorios de cubierta y los grupos de desgaste. No se midieron FPS ni llamadas GPU dentro de SMS2 o Merval.

Para comprobar el flujo del editor, copiar los seis GLB y los archivos `.glb.import` generados junto a ellos a la raíz de un proyecto Godot vacío, copiar allí [residential_verify.gd](../../examples/residential_verify.gd) y ejecutar desde esa raíz en Bash.

```bash
godot --headless --editor --import
godot --headless -s residential_verify.gd -- *.glb
```

Se importaron e instanciaron los seis recursos. Una prueba distinta de lectura directa en tiempo de ejecución mediante `GLTFDocument.append_from_file` terminó con señal 11 en el entorno headless al iniciar el primer archivo. Al ejecutar la lectura diferida con un proyecto inicializado, los seis archivos cargaron correctamente. Para repetir esa prueba desde la raíz del proyecto, copiar [residential_runtime.gd](../../examples/residential_runtime.gd) y usar `godot --headless -s residential_runtime.gd -- /tmp/resrun/*.glb`.
