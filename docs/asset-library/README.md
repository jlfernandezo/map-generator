# Biblioteca CC0 de MapGen

Usa `--visual high --instancing` o `--visual ultra --instancing` en `generate` o `corridor`. En la web activa también **Instancias GPU**. Instala el [complemento de Godot](../godot/addons/mapgen) para leer las instancias y aplicar el cambio de nivel. Los GLB se incluyen en el paquete y funcionan sin red. Para conservar el mobiliario por código, usa `"asset_library": false` en las reglas. Los archivos propios de `--models` tienen prioridad.

**Integración con SMS2 y Merval.** Regenera los tramos en una salida nueva con el origen y las reglas del proyecto. Conserva los archivos de importación y texturas compartidas. Al cargar un GLB en tiempo de ejecución registra `gpu_instancing.gd` antes de importar, como en [la prueba de sectores](../../examples/asset_sectors.gd). En el editor el complemento también aplica los rangos después de la conversión. Un lector que ignore estos rangos puede mostrar los dos niveles a la vez, incluso con geometría horneada. Las transformaciones de `furniture` ya están representadas en la escena. No vuelvas a añadir las copias al cargar el JSON.

## Selección y presupuesto

MapGen usa las ubicaciones de OSM y de sus reglas existentes. Las formas son genéricas. El manifiesto identifica los modelos de referencia y sus autores. La presencia de un modelo no confirma el diseño, color o acabado reales del objeto.

| Grupo | Cómo se elige | Sector máximo por eje | Cambio | Descarte |
|---|---|---:|---:|---:|
| Farola | Parque o estilo histórico de día, escalada a la altura del estilo. De noche se mantiene la luminaria con emisor | 26 m | 42 m | 260 m |
| Banco | Variante simple si OSM indica `backrest=no` | 18 m | 28 m | 165 m |
| Arbusto | Tres variantes según la semilla del generador en el tono medio. Se mantienen los tonos estacionales | 16 m | 24 m | 115 m |
| Papelera | En las ubicaciones de papeleras existentes | 16 m | 24 m | 120 m |
| Hidrante | Solo nodos `emergency=fire_hydrant` con `fire_hydrant:type=pillar`. Acabado envejecido si `condition=poor` | 16 m | 24 m | 120 m |
| Jardinera | Solo nodos `man_made=planter`. Variante larga desde 1,1 m de longitud declarada | 16 m | 24 m | 120 m |

Los bancos y papeleras se apoyan en el piso de un andén de superficie si cabe toda la base, a menos de 1,6 m del suelo y con hasta 12 cm de desnivel. Se respeta la capa de OSM. El contador `stats.platform_furniture` identifica las elevaciones aplicadas.

La geometría cercana y lejana comparte las mismas poses por sector, con límites coincidentes y una única distancia de cambio medida al centro. Solo el nivel cercano proyecta sombra. Las colisiones y las sombras de contacto se generan una vez. Con instancias, los sectores reutilizan los accesores y el complemento comparte la malla por tipo y nivel entre MultiMesh. Sin instancias el exportador hornea ambas geometrías. Los LOD lejanos de baldosas completas siguen excluyendo los objetos pequeños.

El máximo por generación es de **120.000 triángulos cercanos, 14.000 lejanos y 32 MiB estimados de texturas del catálogo**. Los dos primeros cuentan todas las copias antes del descarte. El cálculo de memoria reserva tres mapas RGBA8 de 512² y un albedo de 64² con mipmaps por modelo único. Es una estimación del catálogo, no un límite del motor. Ambos niveles residen en memoria. Cada tramo de corredor se genera por separado. El juego debe limitar también los tramos cargados. Si falla la validación de cualquier nivel o un grupo no cabe, queda su modelo procedural y se anota el motivo. Los modelos de usuario conservan el contrato anterior.

Consulta `stats.asset_budget` para los totales reservados y `stats.asset_library` para copias, sectores, distancias, SHA-256 de ambos niveles, autor, licencia y presencia de mapas PBR. El total `stats.triangles` incluye ambas geometrías aunque no se dibujen juntas.

## Procedencia y calidad

[Poly Haven publica sus recursos con CC0](https://polyhaven.com/license), que permite modificación, distribución y uso comercial. Créditos voluntarios de los derivados incluidos, separados de la licencia del código. Los enlaces y las dimensiones en metros están también en el [manifiesto v2](../../mapgen/assets/manifest.json).

| Modelo | Fuente y autor | Triángulos cercanos / lejanos |
|---|---|---:|
| Banco con respaldo y simple | [Modular Street Seating](https://polyhaven.com/a/modular_street_seating), Stuart Attenborrow | 1.344 / 156 y 956 / 84 |
| Farola ornamental | [Street Lamp 01](https://polyhaven.com/a/street_lamp_01), Josh Dean | 1.800 / 138 |
| Arbustos | [Shrub 01](https://polyhaven.com/a/shrub_01), [02](https://polyhaven.com/a/shrub_02) y [03](https://polyhaven.com/a/shrub_03), Rico Cilliers | 1.749 / 4, 1.300 / 4 y 1.100 / 4 |
| Papelera | [Metal Trash Can](https://polyhaven.com/a/metal_trash_can), GurJas Studios | 850 / 156 |
| Hidrante y variante envejecida | [Fire Hydrant](https://polyhaven.com/a/fire_hydrant), Gonçalo Felício | 1.250 / 152 cada uno |
| Jardineras | [Planter Box 01](https://polyhaven.com/a/planter_box_01) y [02](https://polyhaven.com/a/planter_box_02), James Ray Cock | 660 / 108 y 689 / 108 |

Se comprobaron los archivos glTF 1K con las sumas del proveedor. En Blender 4.3.2 se aislaron ejemplares y módulos, se simplificaron las mallas y se centró la base con Y arriba en glTF. El banco usa un atlas de madera y metal. Los canales de oclusión sin datos de los bancos y la papelera se dejaron en blanco neutro. Cada archivo tiene una malla estática sin animaciones, un material y UV. Cada par conserva límites y pivote. El nivel cercano incluye albedo, normal OpenGL y ORM. El lejano usa solo albedo. La validación revisa escala, textura, triángulos degenerados, metadatos y contenido. Revisa manualmente las licencias al incorporar nuevas fuentes.

Los modelos distantes usan volúmenes simples con la silueta del objeto. Para cada arbusto se proyectó su propio follaje sobre dos planos cruzados con transparencia. La lámina compara las parejas con altura normalizada. El cambio de sector es instantáneo y puede apreciarse en movimiento.

![Cada modelo cercano con su versión lejana debajo](lod/lineup.jpg)

## Medidas en Godot 4.5.1 Forward+

Comparación del primer catálogo del PR (`dcbd35e`) con esta revisión. Ambas escenas se generaron con el importador de [#46](https://github.com/jlfernandezo/map-generator/pull/46) en `a2ab369` y la parte de `mapgen/gltf.py` de [#48](https://github.com/jlfernandezo/map-generator/pull/48) en `5720747`, solo en un árbol de prueba. Se usó el mismo complemento para las dos. Los mapas completos conservaron normal, AO y rugosidad en los 135 sectores cercanos (13 + 44 + 50 + 28). En esta rama aislada los GLB fuente tienen PBR, pero el importador de la base solo transfiere el albedo al mapa. En Reading se observaron 0 de 44 sectores con los mapas adicionales sin esa integración.

| Lugar y cámara | Capturas | Primitivas visibles antes → ahora | Llamadas antes → ahora | Triángulos del catálogo por distancia, cerca / lejos |
|---|---|---:|---:|---:|
| Estación Central, Santiago, peatón | [antes](lod/central-old-near.jpg) · [ahora](lod/central-final-near.jpg) | 96700 → 85930 | 408 → 406 | 10520 / 1194 |
| Estación Central, Santiago, aérea | [antes](lod/central-old-far.jpg) · [ahora](lod/central-final-far.jpg) | 92816 → 74324 | 386 → 379 | 0 / 414 |
| Reading, peatón | [antes](lod/reading-old-near.jpg) · [ahora](lod/reading-final-near.jpg) | 154362 → 119964 | 407 → 402 | 4032 / 7908 |
| Reading, aérea | [antes](lod/reading-old-far.jpg) · [ahora](lod/reading-final-far.jpg) | 202477 → 137063 | 592 → 586 | 0 / 8376 |
| Plaza de Armas, Santiago, peatón | [antes](lod/CL-old-near.jpg) · [ahora](lod/CL-final-near.jpg) | 201747 → 120717 | 694 → 699 | 9764 / 7528 |
| Plaza de Armas, Santiago, aérea | [antes](lod/CL-old-far.jpg) · [ahora](lod/CL-final-far.jpg) | 205005 → 110797 | 697 → 690 | 0 / 8620 |
| Madrid, peatón | [antes](lod/ES-old-near.jpg) · [ahora](lod/ES-final-near.jpg) | 136743 → 100567 | 314 → 311 | 8938 / 4830 |
| Madrid, aérea | [antes](lod/ES-old-far.jpg) · [ahora](lod/ES-final-far.jpg) | 124749 → 74541 | 388 → 383 | 0 / 3840 |

El [CSV](lod/benchmarks.csv) incluye hashes de entrada, tamaños, mallas y memoria. Las primitivas visibles corresponden al viewport completo y las llamadas a todos los pases del fotograma. La última columna aplica los rangos al centro de cada sector antes del recorte angular. Ningún sector cercano quedó activo en las vistas aéreas. En Plaza de Armas el total almacenado creció de 218.776 a 243.936 triángulos con 64 → 79 objetos y ambos niveles. La vista aérea dibuja un 46 % menos de primitivas y la de peatón añade cinco llamadas. Las texturas del renderizador pasaron de 207,2 a 216,3 MiB y los búferes de 15,7 a 17,8 MiB. En Estación Central fueron 193,1 → 196,1 y 15,4 → 15,8 MiB. En Reading fueron 177,3 → 177,3 y 17,1 → 18,8 MiB. Vulkan llvmpipe por CPU, 800 × 450, cuatro fotogramas de estabilización. Queda por medir el tiempo de fotograma en una GPU física.

En Estación Central se conservaron cinco andenes de superficie y la cámara muestra el acceso. El recorte filtró las vías cubiertas y no se identificaron bancos sobre andén. Reading conserva doce andenes y 2.189 m de vía, con cinco bancos ajustados al andén a 1,41 m. Persisten los avisos previos de calidad de dos veredas tapadas en Plaza de Armas y de un edificio sobre vía y una calle tapada en Reading.

La comparación original con geometría procedural queda en [Chile antes](CL-before.jpg) y [después](CL-after.jpg), [España antes](ES-before.jpg) y [después](ES-after.jpg).

## Repetición

Datos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Guarda los XML de [central.osm](https://api.openstreetmap.org/api/0.6/map?bbox=-70.681,-33.454,-70.676,-33.449), [reading.osm](https://api.openstreetmap.org/api/0.6/map?bbox=-0.975,51.457,-0.969,51.461), [CL.osm](https://api.openstreetmap.org/api/0.6/map?bbox=-70.6519,-33.4386,-70.6492,-33.4364) y [ES.osm](https://api.openstreetmap.org/api/0.6/map?bbox=-3.6900,40.4140,-3.6870,40.4160) con esos nombres en `output/review`. Los datos vivos pueden cambiar. El ejemplo sustituye las consultas de red por esos extractos en la CLI `generate`, con semilla 1, radio 100 m, terreno plano y sin fotos. Usa una carpeta de proyecto Godot vacía con el complemento copiado a `addons/mapgen`.

```bash
python -m mapgen.asset_library
python examples/asset_review.py output/review --sites central reading CL ES --sectors standalone
godot --headless --path "$PROJECT" -s "$PWD/examples/asset_check.gd" -- "$PWD"/mapgen/assets/*.glb
for file in "$PWD"/output/review/*-standalone.glb; do
  godot --path "$PROJECT" --rendering-method forward_plus --resolution 800x450 \
    -s "$PWD/examples/asset_sectors.gd" -- "$file" || exit 1
done
```

Para repetir la integración, usa árboles desechables separados en `dcbd35e` y en la revisión actual. En cada uno ejecuta `git merge --no-commit --no-ff a2ab369` y `git diff c0a1646 5720747 -- mapgen/gltf.py | git apply --3way` con esos commits disponibles. Ejecuta el ejemplo de esta revisión por ruta absoluta con `PYTHONPATH=.:examples` desde cada árbol, usando `--sectors old` y `--sectors final` respectivamente. Cambia el patrón del bucle y define `REQUIRE_PROP_PBR=1` solo para validar los sectores de la integración final.

### Cambio de nivel con mallas horneadas

Al hornear las rotaciones, dos siluetas pueden terminar con centros distintos. El complemento usa la unión de las dos cajas para el recorte y establece el nivel lejano como `visibility_parent` del cercano. Así el nivel lejano decide el cambio incluso en el límite exacto, donde dos rangos independientes admitirían ambas mallas. Para mapas ya generados, actualiza el complemento y vuelve a importar el GLB en el editor. La carga directa usa la misma corrección al registrar la extensión.

La [prueba visual](../../examples/asset_threshold.gd) aísla cada pareja real con una capa de cámara y pinta el nivel cercano de rojo y el lejano de verde. Verifica los píxeles y el número de llamadas visibles al cruzar el umbral en ambos sentidos (10 cm, 1 mm y distancia exacta), además del descarte final. En Reading, 44 parejas y 352 muestras en Godot 4.5.1 Forward+ a 320 × 180. Con el complemento anterior hubo 31 muestras sin dibujo y 48 con doble dibujo dentro del rango. Tras la corrección hubo cero fallos tanto en carga directa como tras la importación del editor. Las ocho capturas de los cuatro mapas con instancias, los contadores de dibujo y la memoria coincidieron con los anteriores.

```bash
python examples/asset_review.py output/review --sites reading
godot --path "$PROJECT" --rendering-method forward_plus --resolution 320x180 \
  -s "$PWD/examples/asset_threshold.gd" -- "$PWD/output/review/reading-after.glb" 44
```

Para verificar la importación del editor, copia el GLB al proyecto con el complemento activo e importa la escena. Sustituye la ruta absoluta del GLB en la última orden por `res://reading-after.glb`. El argumento opcional 44 fija la cantidad esperada para el extracto de referencia.
