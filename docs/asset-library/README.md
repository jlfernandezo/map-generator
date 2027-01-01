# Biblioteca de mobiliario y vegetación

En la CLI usa `--visual high` o `--visual ultra` con `generate` o `corridor`. En la web selecciona la misma calidad. Los GLB se incluyen en el paquete y funcionan sin red. Para comparar con los modelos por código, añade `"asset_library": false` al JSON de `--rules`.

1. Los archivos propios de `--models` tienen prioridad. Conservan el contrato de importación habitual.
2. MapGen selecciona por tipo dentro de las ubicaciones calculadas por el generador. Usa el banco y la papelera en los grupos existentes. La farola se ajusta a la altura del estilo peatonal o histórico asignado por `luminaires`. De noche se mantiene el modelo con emisor. Solo se sustituye la primera variante de arbusto con tono medio para conservar la variación y las estaciones.
3. Se comprueba el [manifiesto v1](../../mapgen/assets/manifest.json) antes de usar cada modelo. Ante un archivo ausente, inválido o fuera de presupuesto se mantiene el grupo procedural y se registra el motivo. Las demás tipologías y calidades conservan sus modelos habituales.

En el JSON de salida, `stats.asset_library` informa tipo, copias, SHA-256, triángulos por modelo, autor, origen y licencia. `generic` indica que la forma es ilustrativa. La posición puede proceder de OSM o de las reglas de distribución existentes. Ninguna de estas señales identifica el diseño real del objeto.

## Uso desde SMS2 y Merval

Genera los tramos desde MapGen con el mismo origen y reglas del proyecto. Al cambiar la biblioteca regenera los tramos en una salida nueva para evitar reutilizar resultados antiguos. Importa en Godot los GLB y sus archivos de importación y conserva las texturas compartidas si usas baldosas. Mantén los nombres de grupos y las transformaciones de `furniture` del JSON. Evita instanciar otra vez lo que ya está horneado en la malla.

Los bancos y papeleras son también equipamiento genérico de estación. Si el apoyo completo cabe en un andén de superficie, MapGen usa la cota del piso de `railway.platform_spots` y registra `stats.platform_furniture`. Se descartan capas distintas de cero, desniveles mayores de 1,6 m y variaciones de más de 12 cm bajo el objeto. No se añaden ubicaciones por el mero hecho de existir una estación. Para una escena de estación propia se pueden importar los GLB individuales a escala 1, en metros, con Y arriba y pivote inferior centrado. El banco mira hacia +Z en Godot. No se han modificado ni ejecutado los proyectos de juego.

## Procedencia y calidad

[Poly Haven publica estos recursos con CC0](https://polyhaven.com/license), que permite modificación, distribución y uso comercial. Créditos voluntarios y fuentes de los derivados incluidos, separados de la licencia del código.

| GLB | Fuente y autor | Adaptación desde glTF 1K | Triángulos | Tamaño en bytes |
|---|---|---|---:|---:|
| bench | [Modular Street Seating](https://polyhaven.com/a/modular_street_seating), Stuart Attenborrow | Módulo recto de 1,70 m, dos patas simples, respaldo ajustado, atlas de madera y metal | 1.344 | 332.960 |
| lamp_heritage | [Street Lamp 01](https://polyhaven.com/a/street_lamp_01), Josh Dean | De 30.610 triángulos a un poste ornamental opaco de día | 1.800 | 238.476 |
| shrub | [Shrub 01](https://polyhaven.com/a/shrub_01), Rico Cilliers | Una planta de la colección de 156.012 triángulos, escalada al plantar | 1.749 | 289.756 |
| waste_bin | [Metal Trash Can](https://polyhaven.com/a/metal_trash_can), GurJas Studios | Variante sin óxido ni tapa, con asas | 850 | 324.044 |

Se verificaron las descargas con las sumas de Poly Haven. Los derivados se prepararon en Blender 4.3.2, aplicando transformaciones, simplificación y centrado. El perfil v1 admite una malla estática sin animación ni esqueleto, un material y tres JPEG internos de 512² con albedo, normal OpenGL y ORM. El validador comprueba geometría, normales, UV sin triángulos degenerados, pivote, dimensiones, escala, licencia declarada e integridad. La licencia de nuevas fuentes se debe revisar antes de incluirlas. Godot 4.5.1 cargó los cuatro GLB independientes con normal, rugosidad y oclusión. En la base `c0a1646`, `load_glb` solo transporta la textura base al mapa. Los campos `normal_loaded` y `orm_loaded` informan si el importador las leyó. Las capturas muestran ese límite.

El máximo por modelo es 512 KiB y 2.000 triángulos. Se reservan hasta 120.000 triángulos de catálogo sumando todas las copias por generación en orden de procesamiento. Después se aplica el presupuesto general de copias de MapGen. El LOD declarado delega la simplificación al importador de Godot cuando está habilitada. No hay un segundo GLB de distancia ni se presupone que una carga en tiempo de ejecución produzca esos niveles.

## Comparativa reproducible

Escenas de 200 × 200 m con datos de [© OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright). Terreno plano, texturas de entorno generadas a 128 px, sin fotos, geometría horneada y vista fija por país. Antes se usó `c0a1646`. Después se usaron los modelos incluidos. Los recuentos son `stats.triangles` de MapGen y llamadas de dibujo del fotograma de Godot, con sombras.

| Zona | Copias CC0 | Triángulos antes → después | GLB MB antes → después | Llamadas antes → después |
|---|---:|---:|---:|---:|
| Santiago, Chile | 64 | 128.066 → 218.776 | 11,96 → 15,83 | 790 → 773 |
| Madrid, España | 39 | 122.091 → 171.717 | 11,57 → 14,07 | 421 → 412 |

Godot 4.5.1 Forward+, Vulkan llvmpipe en CPU a 800 × 450. Estos fotogramas no miden FPS en GPU ni garantizan una mejora de rendimiento. Los triángulos subieron un 71 % y un 41 % respectivamente. Usa calidad media si el presupuesto es ajustado y comprueba el tramo en el hardware de destino. Madrid no produjo avisos de calidad. Santiago mantuvo dos avisos de vereda tapada. Ninguna de las dos zonas contenía andenes generados. El apoyo ferroviario se probó con geometría sintética.

| Antes | Después |
|---|---|
| ![Santiago, banco y basurero procedurales](CL-before.jpg) | ![Santiago, banco y basurero CC0](CL-after.jpg) |
| ![Madrid, banco procedural](ES-before.jpg) | ![Madrid, banco CC0](ES-after.jpg) |

Desde la raíz del repositorio con MapGen instalado en modo editable, guarda los extractos XML locales [CL.osm](https://api.openstreetmap.org/api/0.6/map?bbox=-70.6519,-33.4386,-70.6492,-33.4364) y [ES.osm](https://api.openstreetmap.org/api/0.6/map?bbox=-3.6900,40.4140,-3.6870,40.4160) en `output/review`. La API sirve datos vivos que pueden cambiar. El ejemplo sustituye las consultas OSM por esos extractos y ejecuta la CLI dos veces por zona con la regla apagada y encendida.

```sh
python -m mapgen.asset_library
python -m pytest -q tests/test_asset_library.py
python examples/asset_review.py output/review
mkdir -p output/review/godot
printf 'config_version=5\n' > output/review/godot/project.godot
godot --path output/review/godot --headless -s "$PWD/examples/asset_check.gd" -- "$PWD"/mapgen/assets/*.glb
godot --path output/review/godot --rendering-method forward_plus --resolution 800x450 --audio-driver Dummy -s "$PWD/examples/asset_review.gd" -- "$PWD"/output/review/*.glb
```
